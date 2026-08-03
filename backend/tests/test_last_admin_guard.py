"""The deployment must always keep at least one active admin.

Regression guard: /api/users/{id}/role and /{id}/deactivate had no such check. Bootstrap creates
exactly one admin, so clicking "Demote" or "Deactivate" on your own row in the admin panel left
zero admins — and since /api/users and /api/settings both require admin, that state cannot be
undone from inside the app.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db
from app.main import app


@pytest.fixture
def tmp_db(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path.as_posix()}/t.db", connect_args={"check_same_thread": False})
    db._engine = eng
    db._Session = sessionmaker(bind=eng, expire_on_commit=False)
    db.Base.metadata.create_all(eng)
    yield
    db._engine = None
    db._Session = None


@pytest.fixture
def admin(tmp_db):
    with TestClient(app) as c:
        r = c.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
        yield c, r.json()["id"]


def _admin_count() -> int:
    return len([u for u in db.user_list() if u["role"] == "admin" and u["active"]])


def test_sole_admin_cannot_demote_self(admin):
    c, uid = admin
    r = c.post(f"/api/users/{uid}/role", json={"role": "member"})
    assert r.status_code == 409, r.text
    assert "only active admin" in r.json()["detail"]
    assert _admin_count() == 1


def test_sole_admin_cannot_deactivate_self(admin):
    c, uid = admin
    r = c.post(f"/api/users/{uid}/deactivate")
    assert r.status_code == 409, r.text
    assert _admin_count() == 1


def test_demotion_allowed_once_a_second_admin_exists(admin):
    c, uid = admin
    c.post("/api/users", json={"username": "admin2", "password": "hunter2pass", "role": "admin"})
    assert _admin_count() == 2

    assert c.post(f"/api/users/{uid}/role", json={"role": "member"}).status_code == 200
    assert _admin_count() == 1


def test_the_new_last_admin_is_then_protected(admin):
    """After the first admin steps down, the remaining one inherits the protection.

    The demoted admin's own session is a member from that point on, so admin2 has to be the one
    making the call — that role flip is exactly why losing the last admin is unrecoverable.
    """
    c, uid = admin
    second = c.post("/api/users", json={"username": "admin2", "password": "hunter2pass", "role": "admin"}).json()
    assert c.post(f"/api/users/{uid}/role", json={"role": "member"}).status_code == 200

    c.cookies.clear()
    assert c.post("/api/auth/login", json={"username": "admin2", "password": "hunter2pass"}).status_code == 200

    assert c.post(f"/api/users/{second['id']}/deactivate").status_code == 409
    assert _admin_count() == 1


def test_a_member_can_still_be_deactivated(admin):
    c, _ = admin
    m = c.post("/api/users", json={"username": "m1", "password": "hunter2pass", "role": "member"}).json()
    assert c.post(f"/api/users/{m['id']}/deactivate").status_code == 200


def test_promoting_is_never_blocked(admin):
    c, uid = admin
    assert c.post(f"/api/users/{uid}/role", json={"role": "admin"}).status_code == 200
    assert _admin_count() == 1
