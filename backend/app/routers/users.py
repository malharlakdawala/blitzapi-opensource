"""Admin-only user management. Every route here requires require_admin — plus the blanket
get_current_user gate main.py applies to this router, so require_admin is really just the extra
role check on top of "is logged in"."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import db
from ..auth import hash_password, require_admin

router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(require_admin)])


class NewUser(BaseModel):
    username: str
    password: str
    role: str = "member"


class PasswordReset(BaseModel):
    password: str


class RoleChange(BaseModel):
    role: str


def _user_out(u: dict) -> dict:
    return {"id": u["id"], "username": u["username"], "role": u["role"], "active": u["active"]}


def _guard_last_admin(user_id: int) -> None:
    """Refuse an action that would leave the deployment with no active admin.

    Bootstrap creates exactly ONE admin, so single-admin is the default state, and both "Demote"
    and "Deactivate" sit next to each other in the admin panel pointed at your own row. Removing
    that last admin is unrecoverable through the app: /api/users and /api/settings both require
    admin, so the moment it succeeds nobody can undo it without hand-editing the SQLite file.
    """
    actives = [u for u in db.user_list() if u["role"] == "admin" and u["active"]]
    if len(actives) == 1 and actives[0]["id"] == user_id:
        raise HTTPException(
            status_code=409,
            detail="This is the only active admin — promote another user to admin first, "
                   "otherwise no one could manage users or settings.",
        )


@router.get("")
async def list_users() -> dict:
    return {"users": db.user_list()}


@router.post("")
async def create_user(body: NewUser) -> dict:
    if body.role not in ("admin", "member"):
        raise HTTPException(status_code=400, detail="role must be 'admin' or 'member'")
    if not body.username.strip() or not body.password:
        raise HTTPException(status_code=400, detail="username and password are required")
    if db.user_get_by_username(body.username.strip()):
        raise HTTPException(status_code=409, detail="username already exists")
    user = db.user_create(body.username.strip(), hash_password(body.password), role=body.role)
    return _user_out(user)


@router.post("/{user_id}/deactivate")
async def deactivate(user_id: int) -> dict:
    _guard_last_admin(user_id)
    if not db.user_set_active(user_id, False):
        raise HTTPException(status_code=404, detail="user not found")
    return {"id": user_id, "active": False}


@router.post("/{user_id}/activate")
async def activate(user_id: int) -> dict:
    if not db.user_set_active(user_id, True):
        raise HTTPException(status_code=404, detail="user not found")
    return {"id": user_id, "active": True}


@router.post("/{user_id}/reset-password")
async def reset_password(user_id: int, body: PasswordReset) -> dict:
    if not body.password:
        raise HTTPException(status_code=400, detail="password is required")
    if not db.user_set_password_hash(user_id, hash_password(body.password)):
        raise HTTPException(status_code=404, detail="user not found")
    return {"id": user_id, "password_reset": True}


@router.post("/{user_id}/role")
async def set_role(user_id: int, body: RoleChange) -> dict:
    if body.role not in ("admin", "member"):
        raise HTTPException(status_code=400, detail="role must be 'admin' or 'member'")
    if body.role != "admin":
        _guard_last_admin(user_id)
    if not db.user_set_role(user_id, body.role):
        raise HTTPException(status_code=404, detail="user not found")
    return {"id": user_id, "role": body.role}
