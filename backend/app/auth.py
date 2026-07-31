"""Password hashing + session-cookie auth. DB-backed sessions (not JWT) so logout actually revokes
access immediately instead of waiting out a token's expiry."""
from __future__ import annotations

import secrets
import time

import bcrypt
from fastapi import Depends, HTTPException, Request

from . import db

SESSION_COOKIE = "session_token"
SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 days


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_session(user_id: int) -> str:
    token = secrets.token_hex(32)
    db.session_create(token, user_id, time.time() + SESSION_TTL_SECONDS)
    return token


async def get_current_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="not authenticated")
    sess = db.session_get(token)
    if not sess or sess["expires_at"] < time.time():
        raise HTTPException(status_code=401, detail="session expired or invalid")
    user = db.user_get(sess["user_id"])
    if not user or not user["active"]:
        raise HTTPException(status_code=401, detail="account disabled")
    return user


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="admin access required")
    return user
