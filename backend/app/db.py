"""SQLite lifecycle and transaction helpers."""

import csv
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
DEFAULT_DB = DATA / "nova.sqlite3"
KNOWLEDGE_FIELDS = (
    "id", "category", "subcategory", "title", "content", "keywords",
    "values", "conditions", "source", "effective_date", "synthetic",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
    name TEXT PRIMARY KEY
);
INSERT OR IGNORE INTO roles VALUES ('student'), ('admin');
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL REFERENCES roles(name),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS conversations_owner ON conversations(user_id, updated_at);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations TEXT NOT NULL DEFAULT '[]',
    tools TEXT NOT NULL DEFAULT '[]',
    status TEXT,
    model TEXT,
    elapsed_ms INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS messages_conversation ON messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS knowledge_records (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    keywords TEXT NOT NULL,
    "values" TEXT NOT NULL CHECK (json_valid("values") AND json_type("values") = 'object'),
    conditions TEXT NOT NULL,
    source TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    synthetic INTEGER NOT NULL CHECK (synthetic = 1)
);
CREATE INDEX IF NOT EXISTS knowledge_category ON knowledge_records(category, subcategory);
CREATE TABLE IF NOT EXISTS feedback (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK (rating IN (-1, 1)),
    comment TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(user_id, message_id)
);
CREATE TABLE IF NOT EXISTS security_events (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS security_recent ON security_events(created_at);
CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY,
    message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL,
    elapsed_ms INTEGER NOT NULL CHECK (elapsed_ms >= 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS model_evaluations (
    name TEXT PRIMARY KEY,
    metrics TEXT NOT NULL CHECK (json_valid(metrics)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS agent_tool_executions (
    id INTEGER PRIMARY KEY,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    tool TEXT NOT NULL,
    detail TEXT NOT NULL CHECK (json_valid(detail)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS administrative_activity (
    id INTEGER PRIMARY KEY,
    admin_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('knowledge', 'training')),
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    author_id INTEGER NOT NULL REFERENCES users(id),
    reviewer_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS knowledge_versions (
    knowledge_id TEXT NOT NULL REFERENCES knowledge_records(id),
    version INTEGER NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    admin_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(knowledge_id, version)
);
CREATE TABLE IF NOT EXISTS approved_training (
    proposal_id INTEGER PRIMARY KEY REFERENCES proposals(id),
    question TEXT NOT NULL,
    answer TEXT NOT NULL
);
"""

KNOWLEDGE_UPSERT = """
INSERT INTO knowledge_records
 (id,category,subcategory,title,content,keywords,"values",conditions,source,effective_date,synthetic)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET
 category=excluded.category, subcategory=excluded.subcategory, title=excluded.title,
 content=excluded.content, keywords=excluded.keywords, "values"=excluded."values",
 conditions=excluded.conditions, source=excluded.source, effective_date=excluded.effective_date,
 synthetic=excluded.synthetic
"""


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def put_knowledge(db, record, admin_id=None):
    values = record["values"]
    if isinstance(values, str):
        values = json.loads(values)
    payload = {**record, "values": values, "synthetic": 1}
    row = {**payload, "values": json.dumps(values, ensure_ascii=False)}
    db.execute(KNOWLEDGE_UPSERT, tuple(row[field] for field in KNOWLEDGE_FIELDS))
    db.execute(
        """INSERT INTO knowledge_versions (knowledge_id, version, payload, admin_id)
        SELECT ?, coalesce(max(version), 0) + 1, ?, ? FROM knowledge_versions
        WHERE knowledge_id = ?""",
        (record["id"], json.dumps(payload, ensure_ascii=False), admin_id, record["id"]),
    )


def load_records(db):
    return [dict(row) for row in db.execute("SELECT * FROM knowledge_records ORDER BY id")]


def initialize(path=DEFAULT_DB, knowledge_csv=None, evaluation_path=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    knowledge_csv = DATA / "knowledge.csv" if knowledge_csv is None else Path(knowledge_csv)
    evaluation_path = DATA / "evaluation_results.json" if evaluation_path is None else Path(evaluation_path)
    with connect(path) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM knowledge_records LIMIT 1").fetchone():
            with knowledge_csv.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    if str(row["synthetic"]).lower() not in {"1", "true", "yes", "synthetic"}:
                        raise ValueError(f"Seed record {row['id']} must be designated synthetic")
                    put_knowledge(db, row)
        if evaluation_path.is_file():
            metrics = json.loads(evaluation_path.read_text(encoding="utf-8-sig"))
            db.execute(
                """INSERT INTO model_evaluations (name, metrics) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET metrics=excluded.metrics""",
                ("Frozen test evaluation", json.dumps(metrics, ensure_ascii=False)),
            )


def audit(db, admin_id, action, target):
    db.execute(
        "INSERT INTO administrative_activity (admin_id, action, target) VALUES (?, ?, ?)",
        (admin_id, action, str(target)),
    )
