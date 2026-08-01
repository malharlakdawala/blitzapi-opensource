"""Settings screen (Phase 4): admin-only /api/settings, DB-backed fallback with env-var precedence."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import Settings, get_effective_settings
from app.main import app


@pytest.fixture(autouse=True)
def blank_env(monkeypatch):
    """Pin the env layer to blanks so these tests don't depend on the developer's backend/.env.

    env_override is computed from the real environment, so following the README quick start
    (a real BLITZ_API_KEY in backend/.env) used to make test_admin_can_write_and_read_back_settings
    fail on a correct checkout. CI only stayed green because it has no .env file.
    """
    blank = Settings(_env_file=None, blitz_api_key="", email_verifier_provider="", mv_api_key="",
                     google_sheet_id="", google_service_account_json="")
    monkeypatch.setattr("app.routers.settings.get_settings", lambda: blank)
    return blank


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
def admin_client(tmp_db):
    with TestClient(app) as c:
        c.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
        yield c


@pytest.fixture
def member_client(tmp_db):
    with TestClient(app) as c:
        c.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
        c.post("/api/users", json={"username": "member1", "password": "memberpass1", "role": "member"})
        c.cookies.clear()
        c.post("/api/auth/login", json={"username": "member1", "password": "memberpass1"})
        yield c


def test_non_admin_cannot_read_settings(member_client):
    assert member_client.get("/api/settings").status_code == 403


def test_admin_can_write_and_read_back_settings(admin_client):
    r = admin_client.post("/api/settings", json={"blitz_api_key": "sk-live-123", "email_verifier_provider": "none"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["blitz_api_key"]["value"] == "sk-live-123"
    assert body["blitz_api_key"]["env_override"] is False

    again = admin_client.get("/api/settings").json()
    assert again["blitz_api_key"]["value"] == "sk-live-123"


def test_db_value_is_only_a_fallback_env_wins(tmp_db, monkeypatch):
    """env_override reports true, and get_effective_settings() prefers the env value, whenever the
    env var is non-blank — the DB value must never shadow a real deployment secret."""
    db.settings_set_many({"blitz_api_key": "db-value"})

    class _Stub:
        blitz_api_key = "env-value"
        email_verifier_provider = ""
        mv_api_key = ""
        google_sheet_id = ""
        google_service_account_json = ""

        def model_dump(self):
            return {k: getattr(self, k) for k in
                    ("blitz_api_key", "email_verifier_provider", "mv_api_key",
                     "google_sheet_id", "google_service_account_json")}

    monkeypatch.setattr("app.config.get_settings", lambda: _Stub())
    effective = get_effective_settings()
    assert effective.blitz_api_key == "env-value"


def test_db_value_used_when_env_blank(tmp_db, monkeypatch):
    db.settings_set_many({"blitz_api_key": "db-value"})

    class _Stub:
        blitz_api_key = ""
        email_verifier_provider = ""
        mv_api_key = ""
        google_sheet_id = ""
        google_service_account_json = ""

        def model_dump(self):
            return {k: getattr(self, k) for k in
                    ("blitz_api_key", "email_verifier_provider", "mv_api_key",
                     "google_sheet_id", "google_service_account_json")}

    monkeypatch.setattr("app.config.get_settings", lambda: _Stub())
    effective = get_effective_settings()
    assert effective.blitz_api_key == "db-value"
