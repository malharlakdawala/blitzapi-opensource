"""Auth system: bootstrap, login/logout, session cookie gate, admin-only routes."""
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
def client(tmp_db):
    with TestClient(app) as c:
        yield c


def test_bootstrap_creates_first_admin(client):
    r = client.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["username"] == "root"
    assert body["role"] == "admin"
    assert "session_token" in r.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "root"


def test_bootstrap_refuses_when_users_exist(client):
    first = client.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
    assert first.status_code == 200

    client.cookies.clear()
    second = client.post("/api/auth/bootstrap", json={"username": "someone-else", "password": "whatever123"})
    assert second.status_code == 409


def test_login_success(client):
    client.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
    client.cookies.clear()

    r = client.post("/api/auth/login", json={"username": "root", "password": "hunter2pass"})
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "root"
    assert "session_token" in r.cookies


def test_login_wrong_password(client):
    client.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
    client.cookies.clear()

    r = client.post("/api/auth/login", json={"username": "root", "password": "not-the-password"})
    assert r.status_code == 401
    assert "session_token" not in r.cookies


def test_logout_invalidates_session(client):
    client.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})

    assert client.get("/api/auth/me").status_code == 200

    out = client.post("/api/auth/logout")
    assert out.status_code == 200

    after = client.get("/api/auth/me")
    assert after.status_code == 401


def test_unauthenticated_api_request_returns_401(client):
    r = client.get("/api/presets")
    assert r.status_code == 401


def test_non_admin_hitting_admin_route_returns_403(client):
    client.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})

    made = client.post(
        "/api/users", json={"username": "member1", "password": "memberpass1", "role": "member"}
    )
    assert made.status_code == 200, made.text

    client.cookies.clear()
    member_login = client.post(
        "/api/auth/login", json={"username": "member1", "password": "memberpass1"}
    )
    assert member_login.status_code == 200

    r = client.get("/api/users")
    assert r.status_code == 403
