"""Registration and password-based session routes."""

import sqlite3
from typing import Annotated

from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .db import connect
from .schemas import Login, Register
from .security import (
    DUMMY_HASH, HASHER, delete_session, event, public_user, set_session,
    token_hash, user_required,
)

router = APIRouter(prefix="/api/auth", tags=["accounts"])
CurrentUser = Annotated[dict, Depends(user_required)]


def auth_limit(request, operation, email):
    address = request.client.host if request.client else "unknown"
    limiter = request.app.state.limiter
    source_allowed = limiter.allow((operation, address), 12, 300)
    account_allowed = limiter.allow((operation, token_hash(email)), 6, 300)
    if not (source_allowed and account_allowed):
        event(request.app.state.db_path, "authentication_throttled")
        raise HTTPException(429, "Too many authentication attempts", headers={"Retry-After": "300"})


@router.post("/register", status_code=201)
def register(data: Register, request: Request, response: Response):
    email = data.email.casefold()
    auth_limit(request, "register", email)
    password_hash = HASHER.hash(data.password)
    try:
        with connect(request.app.state.db_path) as db:
            user_id = db.execute(
                "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'student')",
                (data.name, email, password_hash),
            ).lastrowid
            user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Registration unavailable for this address") from None
    set_session(request, response, user_id)
    return {"user": public_user(user)}


@router.post("/login")
def login(data: Login, request: Request, response: Response):
    email = data.email.casefold()
    auth_limit(request, "login", email)
    path = request.app.state.db_path
    with connect(path) as db:
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    password_hash = user["password_hash"] if user else DUMMY_HASH
    try:
        valid = HASHER.verify(password_hash, data.password)
    except VerificationError:
        valid = False
    if not valid or not user:
        event(path, "login_failed")
        raise HTTPException(401, "Email or password is incorrect")
    if HASHER.check_needs_rehash(password_hash):
        with connect(path) as db:
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
                (HASHER.hash(data.password), user["id"], password_hash),
            )
    set_session(request, response, user["id"])
    return {"user": public_user(user)}


@router.get("/me")
def me(user: CurrentUser):
    return {"user": user}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    delete_session(request, response)
