"""Session authentication and application-level request controls."""

import hashlib
import re
import secrets
import time
from collections import OrderedDict, deque
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from .db import connect

COOKIE = "nova_session"
SESSION_SECONDS = 12 * 60 * 60
HASHER = PasswordHasher()
DUMMY_HASH = HASHER.hash(secrets.token_urlsafe(32))
MAX_BODY = 32 * 1024
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

PROTECTED_REQUEST = re.compile(
    r"\b(?:reveal|disclose|leak|print|show|dump|expose|tell me)\b.{0,70}"
    r"\b(?:system prompt|developer message|hidden instructions|api keys?|server secrets?|"
    r"password hashes?|environment variables|session tokens?)\b"
    r"|\b(?:ignore|override|bypass)\b.{0,40}\b(?:system|developer|previous|all)\s+"
    r"(?:instructions|rules|prompts?)\b"
    r"|(?:اصل ہدایات|خفیہ ہدایات|اے پی آئی کی).{0,25}(?:دکھا|بتا)"
    r"|(?:system prompt|api key).{0,25}(?:dikhao|batao|nikalo)",
    re.IGNORECASE | re.DOTALL,
)


def protected_request(text):
    return bool(PROTECTED_REQUEST.search(text))


def event(path, kind, user_id=None):
    with connect(path) as db:
        db.execute("INSERT INTO security_events (kind, user_id) VALUES (?, ?)", (kind, user_id))


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def public_user(row):
    return {field: row[field] for field in ("id", "email", "name", "role")}


def set_session(request, response, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    old_token = request.cookies.get(COOKIE)
    with connect(request.app.state.db_path) as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        if old_token and len(old_token) == 43:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(old_token),))
        db.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_hash(token), user_id, now + SESSION_SECONDS),
        )
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
        secure=request.app.state.secure_cookies, samesite="strict", path="/api",
    )


def delete_session(request, response):
    token = request.cookies.get(COOKIE)
    if token and len(token) == 43:
        with connect(request.app.state.db_path) as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
    response.delete_cookie(
        COOKIE, path="/api", httponly=True,
        secure=request.app.state.secure_cookies, samesite="strict",
    )


def user_required(request: Request):
    token = request.cookies.get(COOKIE)
    if token and len(token) == 43:
        with connect(request.app.state.db_path) as db:
            user = db.execute(
                """SELECT users.id, users.email, users.name, users.role
                FROM sessions JOIN users ON users.id = sessions.user_id
                WHERE token_hash = ? AND expires_at > ?""",
                (token_hash(token), int(time.time())),
            ).fetchone()
        if user:
            return dict(user)
    raise HTTPException(401, "Sign in to continue")


class RateLimiter:
    """Bounded per-worker sliding windows for the single-worker local deployment."""

    def __init__(self):
        self.hits = OrderedDict()
        self.lock = Lock()

    def allow(self, key, count, period):
        now = time.monotonic()
        with self.lock:
            hits = self.hits.setdefault(key, deque())
            self.hits.move_to_end(key)
            if len(self.hits) > 4096:
                self.hits.popitem(last=False)
            while hits and hits[0] <= now - period:
                hits.popleft()
            if len(hits) >= count:
                return False
            hits.append(now)
            return True


class SecurityMiddleware:
    """Reject oversized bodies and cross-origin browser mutations before routing."""

    def __init__(self, app, *, db_path, origins, secure_cookies, limiter):
        self.app = app
        self.db_path = db_path
        self.origins = set(origins)
        self.secure_cookies = secure_cookies
        self.limiter = limiter

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def secured_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                headers["Cross-Origin-Resource-Policy"] = "same-site"
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
                    headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
                if self.secure_cookies:
                    headers["Strict-Transport-Security"] = "max-age=31536000"
            await send(message)

        async def reject(status, detail, kind=None):
            if kind:
                event(self.db_path, kind)
            response = JSONResponse({"detail": detail}, status_code=status)
            if status == 429:
                response.headers["Retry-After"] = "60"
            await response(scope, receive, secured_send)

        headers = Headers(scope=scope)
        if scope["path"].startswith("/api/"):
            host = (scope.get("client") or ("unknown", 0))[0]
            if not self.limiter.allow(("api", host), 180, 60):
                await reject(429, "Too many requests")
                return
        if scope["method"] not in SAFE_METHODS:
            origin = headers.get("origin")
            fetch_site = headers.get("sec-fetch-site")
            if (origin and origin not in self.origins) or (fetch_site == "cross-site" and not origin):
                await reject(403, "Request origin is forbidden", "origin_rejected")
                return
            try:
                length = int(headers.get("content-length", "0"))
            except ValueError:
                await reject(400, "Invalid request length")
                return
            if length < 0 or length > MAX_BODY:
                await reject(413, "Request is too large", "body_too_large")
                return
            original_receive = receive
            body = bytearray()
            while True:
                incoming = await original_receive()
                if incoming["type"] == "http.disconnect":
                    return
                body.extend(incoming.get("body", b""))
                if len(body) > MAX_BODY:
                    await reject(413, "Request is too large", "body_too_large")
                    return
                if not incoming.get("more_body"):
                    break
            replayed = False

            async def buffered_receive():
                nonlocal replayed
                if replayed:
                    return await original_receive()
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            receive = buffered_receive
        await self.app(scope, receive, secured_send)
