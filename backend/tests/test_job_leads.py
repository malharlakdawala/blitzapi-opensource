"""GET /api/jobs/{id}/leads (Phase 4): paginated read of a run's persisted leads.jsonl, for the
in-app results table in the Pulls tab."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db
from app.main import app
from app.routers import jobs as jobs_router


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
def client(tmp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_router, "JOBS_DIR", tmp_path)
    with TestClient(app) as c:
        c.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
        yield c


def _write_leads(tmp_path, job_id, rows):
    d = tmp_path / job_id
    d.mkdir(parents=True, exist_ok=True)
    with (d / "leads.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def test_leads_paginates(client, tmp_path):
    rows = [{"_tab": "Sendable", "First Name": f"P{i}"} for i in range(5)]
    _write_leads(tmp_path, "job123", rows)

    r = client.get("/api/jobs/job123/leads?offset=0&limit=2")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 5
    assert body["offset"] == 0
    assert [l["First Name"] for l in body["leads"]] == ["P0", "P1"]

    r2 = client.get("/api/jobs/job123/leads?offset=2&limit=2")
    assert [l["First Name"] for l in r2.json()["leads"]] == ["P2", "P3"]


def test_leads_missing_job_returns_404(client):
    r = client.get("/api/jobs/does-not-exist/leads")
    assert r.status_code == 404
