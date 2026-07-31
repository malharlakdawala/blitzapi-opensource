"""Login / bootstrap / session endpoints. Unlike every other router, this one is NOT gated behind
get_current_user in main.py — you obviously can't require a session to obtain one."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .. import db
from ..auth import SESSION_COOKIE, create_session, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str
    password: str


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, samesite="lax", secure=False, path="/",
    )


def _user_out(u: dict) -> dict:
    return {"id": u["id"], "username": u["username"], "role": u["role"], "active": u["active"]}


@router.get("/bootstrap-needed")
async def bootstrap_needed() -> dict:
    return {"needed": db.users_count() == 0}


@router.post("/bootstrap")
async def bootstrap(creds: Credentials, response: Response) -> dict:
    if db.users_count() > 0:
        raise HTTPException(status_code=409, detail="an account already exists")
    if not creds.username.strip() or not creds.password:
        raise HTTPException(status_code=400, detail="username and password are required")
    user = db.user_create(creds.username.strip(), hash_password(creds.password), role="admin")
    token = create_session(user["id"])
    _set_session_cookie(response, token)
    return _user_out(user)


@router.post("/login")
async def login(creds: Credentials, response: Response) -> dict:
    row = db.user_get_by_username(creds.username.strip())
    if not row or not row["active"] or not verify_password(creds.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="invalid username or password")
    token = create_session(row["id"])
    _set_session_cookie(response, token)
    return _user_out(row)


@router.post("/logout")
async def logout(request: Request, response: Response, user: dict = Depends(get_current_user)) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        db.session_delete(token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"logged_out": True}


@router.get("/me")
async def me(user: dict = Depends(get_current_user)) -> dict:
    return _user_out(user)
