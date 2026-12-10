"""FastAPI entry point. Run with `python -m uvicorn backend.app.main:app`."""

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore, Lock

from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse

from . import accounts, administration, conversations
from .accounts import CurrentUser
from .db import DEFAULT_DB, ROOT, connect, initialize, load_records
from .security import RateLimiter, SecurityMiddleware

DEFAULT_ORIGINS = (
    "http://localhost:5173", "http://localhost:8000",
    "http://127.0.0.1:5173", "http://127.0.0.1:8000",
)


def env_list(name, defaults):
    text = os.getenv(name)
    return [item.strip() for item in text.split(",") if item.strip()] if text else list(defaults)


def create_app(
    db_path=None, *, origins=None, hosts=None, knowledge_csv=None,
    agent_factory=None, evaluation_path=None,
):
    load_dotenv(ROOT / ".env")
    db_path = Path(db_path or os.getenv("NOVA_DB_PATH") or DEFAULT_DB)
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    allowed_origins = origins if origins is not None else env_list("NOVA_ORIGINS", DEFAULT_ORIGINS)
    allowed_hosts = hosts if hosts is not None else env_list("NOVA_ALLOWED_HOSTS", ("localhost", "127.0.0.1"))
    secure_cookies = os.getenv("NOVA_SECURE_COOKIES", "false").lower() in {"1", "true", "yes"}
    limiter = RateLimiter()

    @asynccontextmanager
    async def lifespan(service):
        initialize(db_path, knowledge_csv, evaluation_path)
        with connect(db_path) as db:
            records = load_records(db)
        if agent_factory is None:
            from .agent import runtime_agent

            service.state.agent = runtime_agent(records)
        else:
            service.state.agent = agent_factory(records)
        yield

    app = FastAPI(
        title="Griphens Nova API",
        description="Authenticated AI chat and knowledge workflows for fictional Griphens University.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.db_path = db_path
    app.state.secure_cookies = secure_cookies
    app.state.limiter = limiter
    app.state.model_capacity = BoundedSemaphore(2)
    app.state.index_lock = Lock()
    app.state.index_stale = False
    app.state.index_revision = 0
    app.add_middleware(
        SecurityMiddleware, db_path=db_path, origins=allowed_origins, secure_cookies=secure_cookies,
        limiter=limiter,
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=allowed_origins, allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"], allow_headers=["Content-Type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.include_router(accounts.router)
    app.include_router(conversations.router)
    app.include_router(administration.router)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Pydantic's default input echo can include a password or private message.
        errors = [
            {"field": ".".join(str(part) for part in error["loc"]), "issue": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse({"detail": "Invalid request", "errors": errors}, status_code=422)

    @app.get("/api/health", tags=["system"])
    def health(request: Request):
        with connect(request.app.state.db_path) as db:
            db.execute("SELECT 1").fetchone()
        return {"status": "ok", "knowledge_index_stale": request.app.state.index_stale}

    @app.get("/api/models", tags=["system"])
    def model_status(request: Request, user: CurrentUser):
        return request.app.state.agent.status()

    @app.get("/api/knowledge", tags=["knowledge"])
    def knowledge(
        request: Request, user: CurrentUser, q: str = Query(default="", max_length=200),
        offset: int = Query(default=0, ge=0), limit: int = Query(default=24, ge=1, le=100),
    ):
        needle = q.strip()
        with connect(request.app.state.db_path) as db:
            params = (needle,) * 5
            total = db.execute(
                """SELECT count(*) FROM knowledge_records WHERE instr(lower(title), lower(?)) > 0
                OR instr(lower(keywords), lower(?)) > 0 OR instr(lower(category), lower(?)) > 0
                OR instr(lower(subcategory), lower(?)) > 0 OR instr(lower(id), lower(?)) > 0""",
                params,
            ).fetchone()[0]
            rows = db.execute(
                """SELECT * FROM knowledge_records WHERE instr(lower(title), lower(?)) > 0
                OR instr(lower(keywords), lower(?)) > 0 OR instr(lower(category), lower(?)) > 0
                OR instr(lower(subcategory), lower(?)) > 0 OR instr(lower(id), lower(?)) > 0
                ORDER BY category, title, id LIMIT ? OFFSET ?""",
                (*params, limit, offset),
            ).fetchall()
        return {
            "records": [{**dict(row), "values": json.loads(row["values"])} for row in rows],
            "total": total,
        }

    return app


app = create_app()
