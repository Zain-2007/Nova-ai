"""Explicit knowledge review, versioning, rollback, and operational metrics."""

import json
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .accounts import CurrentUser
from .db import audit, connect, load_records, put_knowledge
from .schemas import Proposal, Rollback
from .security import event, protected_request

router = APIRouter(prefix="/api/admin", tags=["administration"])
GAP_STATUSES = ("unsupported", "clarification")
EMAIL = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+")
TOKEN = re.compile(r"(?i)\b(?:bearer\s+|api[_ -]?key\s*[=:]\s*)[^\s,;]+")
METRIC_COUNTS = {
    "users": "SELECT count(*) FROM users",
    "conversations": "SELECT count(*) FROM conversations",
    "messages": "SELECT count(*) FROM messages",
    "knowledge": "SELECT count(*) FROM knowledge_records",
    "feedback": "SELECT count(*) FROM feedback",
    "gaps": "SELECT count(*) FROM messages WHERE status IN ('unsupported', 'clarification')",
    "security_events": "SELECT count(*) FROM security_events",
}


def admin_only(user: CurrentUser, request: Request):
    if user["role"] != "admin":
        event(request.app.state.db_path, "admin_access_denied", user["id"])
        raise HTTPException(403, "Administrator access required")
    return user


Admin = Annotated[dict, Depends(admin_only)]


def redact(text):
    return TOKEN.sub("[credential redacted]", EMAIL.sub("[email redacted]", text or ""))


def decoded_rows(rows, field):
    return [{**dict(row), field: json.loads(row[field])} for row in rows]


def reindex(state):
    state.index_revision += 1
    state.index_stale = True
    with connect(state.db_path) as db:
        records = load_records(db)
    try:
        state.agent.reindex(records)
    except Exception:
        event(state.db_path, "reindex_failed")
        raise HTTPException(503, "Knowledge index refresh failed. Retry from the administration console.") from None
    state.index_stale = False
    return len(records)


@router.get("/overview")
def overview(request: Request, admin: Admin):
    with connect(request.app.state.db_path) as db:
        counts = {label: db.execute(statement).fetchone()[0] for label, statement in METRIC_COUNTS.items()}
        usage = db.execute(
            """SELECT date(created_at) AS date, model, count(*) AS requests,
            round(avg(elapsed_ms), 1) AS avg_ms FROM ai_usage WHERE created_at >= datetime('now', '-30 day')
            GROUP BY date, model ORDER BY date, model"""
        ).fetchall()
        events = db.execute(
            "SELECT id, kind, user_id, created_at FROM security_events ORDER BY id DESC LIMIT 100"
        ).fetchall()
        activity = db.execute(
            "SELECT id, action, target, created_at FROM administrative_activity ORDER BY id DESC LIMIT 100"
        ).fetchall()
        gaps = db.execute(
            """SELECT m.id AS message_id, m.status, m.created_at,
            (SELECT q.content FROM messages q WHERE q.conversation_id = m.conversation_id
              AND q.id < m.id AND q.role = 'user' ORDER BY q.id DESC LIMIT 1) AS question
            FROM messages m WHERE m.status IN (?, ?) ORDER BY m.id DESC LIMIT 100""",
            GAP_STATUSES,
        ).fetchall()
        feedback = db.execute(
            "SELECT message_id, rating, comment, updated_at FROM feedback ORDER BY updated_at DESC LIMIT 100"
        ).fetchall()
        evaluations = db.execute(
            "SELECT name, metrics, created_at FROM model_evaluations ORDER BY created_at DESC"
        ).fetchall()
        proposals = db.execute(
            "SELECT id, kind, payload, status, created_at, reviewed_at FROM proposals ORDER BY id DESC LIMIT 100"
        ).fetchall()
    return {
        "counts": counts,
        "usage": [dict(row) for row in usage],
        "events": [dict(row) for row in events],
        "activity": [dict(row) for row in activity],
        "gaps": [{**dict(row), "question": redact(row["question"])} for row in gaps],
        "feedback": [{**dict(row), "comment": redact(row["comment"])} for row in feedback],
        "evaluations": decoded_rows(evaluations, "metrics"),
        "proposals": decoded_rows(proposals, "payload"),
        "knowledge_index_stale": request.app.state.index_stale,
    }


@router.post("/proposals", status_code=201)
def propose(data: Proposal, request: Request, admin: Admin):
    payload = data.payload.model_dump_json()
    if protected_request(payload):
        event(request.app.state.db_path, "unsafe_proposal", admin["id"])
        raise HTTPException(422, "Proposal contains protected instructions")
    with connect(request.app.state.db_path) as db:
        proposal_id = db.execute(
            "INSERT INTO proposals (kind, payload, author_id) VALUES (?, ?, ?)",
            (data.kind, payload, admin["id"]),
        ).lastrowid
        audit(db, admin["id"], "proposal_created", proposal_id)
    return {"id": proposal_id, "status": "pending"}


def review(proposal_id, request, admin, approve):
    state = request.app.state
    decision = "approved" if approve else "rejected"
    with state.index_lock:
        with connect(state.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            proposal = db.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
            if not proposal:
                raise HTTPException(404, "Proposal not found")
            if proposal["status"] != "pending":
                raise HTTPException(409, "This proposal has already been reviewed")
            if approve:
                payload = json.loads(proposal["payload"])
                if proposal["kind"] == "knowledge":
                    put_knowledge(db, payload, admin["id"])
                else:
                    db.execute(
                        "INSERT INTO approved_training (proposal_id, question, answer) VALUES (?, ?, ?)",
                        (proposal_id, payload["question"], payload["answer"]),
                    )
            db.execute(
                """UPDATE proposals SET status = ?, reviewer_id = ?, reviewed_at = CURRENT_TIMESTAMP
                WHERE id = ?""",
                (decision, admin["id"], proposal_id),
            )
            audit(db, admin["id"], f"proposal_{decision}", proposal_id)
        if approve and proposal["kind"] == "knowledge":
            reindex(state)
    return {"id": proposal_id, "status": decision}


@router.post("/proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: int, request: Request, admin: Admin):
    return review(proposal_id, request, admin, approve=True)


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: int, request: Request, admin: Admin):
    return review(proposal_id, request, admin, approve=False)


@router.get("/knowledge/{knowledge_id}/versions")
def versions(
    knowledge_id: str, request: Request, admin: Admin,
    offset: int = Query(default=0, ge=0), limit: int = Query(default=25, ge=1, le=100),
):
    with connect(request.app.state.db_path) as db:
        rows = db.execute(
            """SELECT version, payload, created_at FROM knowledge_versions WHERE knowledge_id = ?
            ORDER BY version DESC LIMIT ? OFFSET ?""",
            (knowledge_id, limit, offset),
        ).fetchall()
    return {"versions": decoded_rows(rows, "payload")}


@router.post("/knowledge/{knowledge_id}/rollback")
def rollback(knowledge_id: str, data: Rollback, request: Request, admin: Admin):
    state = request.app.state
    with state.index_lock:
        with connect(state.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload FROM knowledge_versions WHERE knowledge_id = ? AND version = ?",
                (knowledge_id, data.version),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Knowledge version not found")
            put_knowledge(db, json.loads(row["payload"]), admin["id"])
            audit(db, admin["id"], "knowledge_rollback", f"{knowledge_id}@{data.version}")
        reindex(state)
    return {"id": knowledge_id, "restored_version": data.version}


@router.post("/reindex")
def rebuild_index(request: Request, admin: Admin):
    state = request.app.state
    with state.index_lock:
        total = reindex(state)
        with connect(state.db_path) as db:
            audit(db, admin["id"], "knowledge_reindex", total)
    return {"indexed_records": total}
