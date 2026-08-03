"""A BlitzError escaping a route must become its real status + message, never an opaque 500.

Regression guard: before the app-level handler in main.py, only lookups.py and account.py caught
BlitzError. Every other Blitz-backed route (search, count, companies, estimate, staff, waterfall)
turned a missing/invalid BLITZ_API_KEY — the most likely first-run mistake — into
"500: Internal Server Error", which told the user nothing about the key.
"""
from __future__ import annotations

import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db
from app.auth import hash_password
from app.config import get_settings
from app.main import app

UNAUTHORIZED = {"success": False,
                "message": "Missing API key, please provide a valid API key in the 'x-api-key' header"}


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
    # raise_server_exceptions=False so an unhandled error surfaces as the 500 a real browser would
    # see, instead of being re-raised into the test — otherwise this test can't tell the two apart.
    with TestClient(app, raise_server_exceptions=False) as c:
        db.user_create("root", hash_password("hunter2pass"), role="admin")
        c.post("/api/auth/login", json={"username": "root", "password": "hunter2pass"})
        yield c


FILTERS = {"person": {"titles": ["CEO"]}, "company": {"employee_ranges": ["11-50"]}}

# (label, method, path, json body) — every route that reaches Blitz without its own try/except.
ROUTES = [
    ("count", "POST", "/api/count", FILTERS),
    ("count_companies", "POST", "/api/count/companies", FILTERS),
    ("search", "POST", "/api/search", FILTERS),
    ("search_companies", "POST", "/api/search/companies", FILTERS),
    ("estimate_title_match", "POST", "/api/estimate/title-match", FILTERS),
    ("estimate_tenure", "POST", "/api/estimate/tenure", FILTERS),
]


@pytest.mark.parametrize("label,method,path,body", ROUTES, ids=[r[0] for r in ROUTES])
@respx.mock
def test_blitz_401_surfaces_as_401_not_500(client, label, method, path, body):
    base = get_settings().blitz_base_url.rstrip("/")
    respx.post(url__startswith=base).mock(return_value=Response(401, json=UNAUTHORIZED))

    r = client.request(method, path, json=body)

    assert r.status_code == 401, f"{label} returned {r.status_code}, body={r.text[:200]}"
    detail = r.json()["detail"]
    # The nested Blitz message must survive — the frontend's cleanErr() unwraps it to tell the
    # user their key is missing rather than showing a bare status code.
    assert "Missing API key" in detail


@respx.mock
def test_blitz_500_surfaces_as_502(client):
    """An upstream 5xx is exhausted by the retry loop, then reported as a gateway error."""
    base = get_settings().blitz_base_url.rstrip("/")
    respx.post(url__startswith=base).mock(return_value=Response(503, text="upstream down"))

    r = client.post("/api/count", json=FILTERS)

    assert r.status_code == 502, r.text
    assert "503" in r.json()["detail"]
