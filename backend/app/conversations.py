"""Owner-scoped conversation, verified-answer streaming and feedback routes."""

import json

import anyio
from fastapi import APIRouter, HTTPException, Query, Request
from starlette.responses import StreamingResponse

from .accounts import CurrentUser
from .db import connect
from .schemas import Chat, ConversationCreate, Feedback
from .security import event, protected_request

router = APIRouter(prefix="/api", tags=["conversations"])


class DisconnectAwareStream(StreamingResponse):
    """Cancel a pending stream even when the ASGI server has not sent a body yet."""

    async def __call__(self, scope, receive, send):
        async with anyio.create_task_group() as tasks:
            async def write():
                try:
                    await self.stream_response(send)
                except OSError:
                    pass
                finally:
                    tasks.cancel_scope.cancel()

            tasks.start_soon(write)
            await self.listen_for_disconnect(receive)
            tasks.cancel_scope.cancel()
        if self.background:
            await self.background()


def owned_conversation(db, conversation_id, user_id):
    row = db.execute(
        "SELECT * FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Conversation not found")
    return row


def conversation_view(row):
    return {key: row[key] for key in ("id", "title", "created_at", "updated_at")}


def message_view(row):
    message = dict(row)
    message["citations"] = json.loads(message["citations"])
    message["tools"] = json.loads(message["tools"])
    return message


@router.get("/conversations")
def list_conversations(
    request: Request, user: CurrentUser, q: str = Query(default="", max_length=100),
    offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=100),
):
    with connect(request.app.state.db_path) as db:
        rows = db.execute(
            """SELECT * FROM conversations WHERE user_id = ? AND instr(lower(title), lower(?)) > 0
            ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?""",
            (user["id"], q, limit, offset),
        ).fetchall()
    return {"conversations": [conversation_view(row) for row in rows]}


@router.post("/conversations", status_code=201)
def create_conversation(request: Request, user: CurrentUser, data: ConversationCreate | None = None):
    with connect(request.app.state.db_path) as db:
        conversation_id = db.execute(
            "INSERT INTO conversations (user_id, title) VALUES (?, ?)",
            (user["id"], data.title if data else "New chat"),
        ).lastrowid
        row = owned_conversation(db, conversation_id, user["id"])
    return {"conversation": conversation_view(row)}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, request: Request, user: CurrentUser):
    with connect(request.app.state.db_path) as db:
        row = owned_conversation(db, conversation_id, user["id"])
        rows = db.execute(
            """SELECT m.*, f.rating AS feedback_rating FROM messages m
            LEFT JOIN feedback f ON f.message_id=m.id AND f.user_id=?
            WHERE m.conversation_id=? ORDER BY m.id""",
            (user["id"], conversation_id),
        ).fetchall()
    return {"conversation": conversation_view(row), "messages": [message_view(item) for item in rows]}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: int, request: Request, user: CurrentUser):
    with connect(request.app.state.db_path) as db:
        changed = db.execute(
            "DELETE FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user["id"])
        ).rowcount
    if not changed:
        raise HTTPException(404, "Conversation not found")


def save_turn(path, conversation, user_id, data, result, blocked):
    conversation_id = conversation["id"]
    with connect(path) as db:
        # Holding the revision protects edits and concurrent sends from committing
        # answers produced with an older history.
        title = conversation["title"]
        if title == "New chat" and not blocked:
            title = " ".join(data.message.split())[:72]
        changed = db.execute(
            """UPDATE conversations SET revision = revision + 1, title = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ? AND revision = ?""",
            (title, conversation_id, user_id, conversation["revision"]),
        ).rowcount
        if not changed:
            return None
        if data.replace_message_id:
            db.execute(
                "DELETE FROM messages WHERE conversation_id = ? AND id >= ?",
                (conversation_id, data.replace_message_id),
            )
        db.execute(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'user', ?)",
            (conversation_id, "[Protected request]" if blocked else data.message),
        )
        message_id = db.execute(
            """INSERT INTO messages (conversation_id, role, content, citations, tools, status, model, elapsed_ms)
            VALUES (?, 'assistant', ?, ?, ?, ?, ?, ?)""",
            (
                conversation_id, result["answer"], json.dumps(result["citations"], ensure_ascii=False),
                json.dumps(result["tools"], ensure_ascii=False), result["status"],
                result["model"], int(result["elapsed_ms"]),
            ),
        ).lastrowid
        db.execute(
            "INSERT INTO ai_usage (message_id, model, status, elapsed_ms) VALUES (?, ?, ?, ?)",
            (message_id, result["model"], result["status"], int(result["elapsed_ms"])),
        )
        db.executemany(
            "INSERT INTO agent_tool_executions (message_id, tool, detail) VALUES (?, ?, ?)",
            [
                (message_id, tool.get("name", "tool"), json.dumps(tool, ensure_ascii=False))
                for tool in result["tools"]
            ],
        )
        return message_view(db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone())


def ndjson(kind, **payload):
    return json.dumps({"type": kind, **payload}, ensure_ascii=False) + "\n"


def run_agent(state, message, history):
    # The worker holds the slot through completion even if the browser stops waiting.
    if not state.model_capacity.acquire(blocking=False):
        return None
    try:
        return state.agent.answer(message, history)
    finally:
        state.model_capacity.release()


def commit_current_turn(state, revision, conversation, user_id, data, result, blocked):
    if not state.index_lock.acquire(blocking=False):
        return None
    try:
        if state.index_stale or state.index_revision != revision:
            return None
        return save_turn(state.db_path, conversation, user_id, data, result, blocked)
    finally:
        state.index_lock.release()


@router.post(
    "/conversations/{conversation_id}/chat",
    response_class=DisconnectAwareStream,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
def chat(conversation_id: int, data: Chat, request: Request, user: CurrentUser):
    state = request.app.state
    path = state.db_path
    revision = state.index_revision
    if state.index_stale:
        raise HTTPException(503, "The knowledge index is being refreshed. Try again shortly.")
    if not state.limiter.allow(("chat", user["id"]), 30, 60):
        event(path, "chat_throttled", user["id"])
        raise HTTPException(429, "Too many chat requests", headers={"Retry-After": "60"})
    with connect(path) as db:
        db.execute("BEGIN")
        conversation = dict(owned_conversation(db, conversation_id, user["id"]))
        if data.replace_message_id and not db.execute(
            "SELECT 1 FROM messages WHERE conversation_id = ? AND id = ? AND role = 'user'",
            (conversation_id, data.replace_message_id),
        ).fetchone():
            raise HTTPException(404, "Editable message not found")
        rows = db.execute(
            """SELECT role, content FROM messages
            WHERE conversation_id = ? AND id < coalesce(?, 9223372036854775807)
            ORDER BY id DESC LIMIT 12""",
            (conversation_id, data.replace_message_id),
        ).fetchall()
    history = [dict(row) for row in reversed(rows)]

    async def generate():
        blocked = protected_request(data.message)
        if blocked:
            event(path, "protected_request", user["id"])
            result = {
                "answer": "I can help with university questions and approved tools. Please ask about one of those topics.",
                "citations": [], "status": "blocked", "model": "security policy", "elapsed_ms": 0, "tools": [],
            }
        else:
            try:
                result = await anyio.to_thread.run_sync(
                    run_agent, state, data.message, history, abandon_on_cancel=True,
                )
            except Exception:
                event(path, "generation_failed", user["id"])
                yield ndjson("error", detail="Answer generation is temporarily unavailable")
                return
            if result is None:
                yield ndjson("error", detail="Both model workers are busy. Try again shortly.")
                return
        try:
            answer = result["answer"]
            if not isinstance(answer, str):
                raise TypeError("Answer must be text")
            if result["status"] == "blocked" and not blocked:
                event(path, "protected_request", user["id"])
            for start in range(0, len(answer), 96):
                yield ndjson("delta", text=answer[start:start + 96])
                await anyio.lowlevel.checkpoint()
            saved = await anyio.to_thread.run_sync(
                commit_current_turn, state, revision, conversation, user["id"], data, result,
                blocked or result["status"] == "blocked",
            )
        except (TypeError, ValueError, KeyError):
            event(path, "invalid_generation", user["id"])
            yield ndjson("error", detail="Answer verification failed")
            return
        if not saved:
            yield ndjson("error", detail="The conversation or knowledge changed. Reload and try again.")
            return
        yield ndjson("done", message=saved)

    return DisconnectAwareStream(
        generate(), media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no"},
    )


@router.post("/messages/{message_id}/feedback")
def submit_feedback(message_id: int, data: Feedback, request: Request, user: CurrentUser):
    with connect(request.app.state.db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        message = db.execute(
            """SELECT 1 FROM messages m JOIN conversations c ON c.id = m.conversation_id
            WHERE m.id = ? AND c.user_id = ? AND m.role = 'assistant'""",
            (message_id, user["id"]),
        ).fetchone()
        if not message:
            raise HTTPException(404, "Assistant message not found")
        db.execute(
            """INSERT INTO feedback (user_id, message_id, rating, comment) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, message_id) DO UPDATE SET
                rating=excluded.rating, comment=excluded.comment, updated_at=CURRENT_TIMESTAMP""",
            (user["id"], message_id, data.rating, data.comment),
        )
    return {"rating": data.rating}
