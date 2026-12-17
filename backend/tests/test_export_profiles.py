"""Phase 6: CRM-ready export presets (Instantly/Smartlead/HubSpot/Salesforce) — column mapping + the
`profile=` query param wired into /api/export/* (in-app tables) and /api/jobs/{id}/export.* (per-run
workbook)."""
from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db
from app.export_profiles import PROFILES, remap_rows
from app.main import app
from app.routers import jobs as jobs_router


def _csv_header(content: bytes) -> list[str]:
    text = content.decode("utf-8-sig")
    return next(csv.reader(io.StringIO(text)))


# ---- pure column-mapping unit tests ----------------------------------------------------------

def test_instantly_columns_exact():
    cols, rows = remap_rows([{"Email": "a@b.com", "First Name": "Ann"}], "instantly")
    assert cols == [
        "email", "first_name", "last_name", "company_name", "website", "phone", "title",
        "city", "country", "linkedin_url",
    ]
    assert rows[0]["email"] == "a@b.com"
    assert rows[0]["first_name"] == "Ann"


def test_smartlead_columns_exact():
    cols, _ = remap_rows([], "smartlead")
    assert cols == [
        "first_name", "last_name", "email", "company_name", "website", "location", "title",
        "phone_number", "linkedin_profile",
    ]


def test_hubspot_columns_exact():
    cols, _ = remap_rows([], "hubspot")
    assert cols == [
        "First Name", "Last Name", "Email", "Company Name", "Job Title", "Phone Number",
        "Website URL", "City", "Country/Region", "LinkedIn",
    ]


def test_salesforce_columns_exact():
    cols, rows = remap_rows(
        [{"Email": "a@b.com", "Company Name": "Acme", "Last Name": "Lee"}], "salesforce"
    )
    assert cols == [
        "First Name", "Last Name", "Company", "Email", "Phone", "Title", "Website",
        "City", "Country",
    ]
    assert rows[0]["Company"] == "Acme"
    assert rows[0]["Last Name"] == "Lee"


def test_remap_falls_back_to_snake_case_source_keys():
    """Rows from in-app tables (Companies/Staff/Waterfall/People preview) use Blitz's raw snake_case
    field names, not the canonical-header names — both must resolve to the same target column."""
    cols, rows = remap_rows([{"first_name": "Sam", "company": "Acme", "email": "s@acme.com"}], "instantly")
    row = rows[0]
    assert row["first_name"] == "Sam"
    assert row["company_name"] == "Acme"
    assert row["email"] == "s@acme.com"


def test_unknown_profile_raises_keyerror():
    with pytest.raises(KeyError):
        remap_rows([], "not-a-real-profile")


def test_profiles_registry_has_exactly_four():
    assert set(PROFILES.keys()) == {"instantly", "smartlead", "hubspot", "salesforce"}


# ---- HTTP-level tests: /api/export/csv and /api/export/xlsx (in-app tables) --------------------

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
        c.post("/api/auth/bootstrap", json={"username": "root", "password": "hunter2pass"})
        yield c


@pytest.mark.parametrize("profile,expected_cols", [
    ("instantly", list(PROFILES["instantly"].keys())),
    ("smartlead", list(PROFILES["smartlead"].keys())),
    ("hubspot", list(PROFILES["hubspot"].keys())),
])
def test_export_csv_profile_header(client, profile, expected_cols):
    body = {"rows": [{"First Name": "Ann", "Email": "ann@x.com", "Company Name": "Acme"}], "tab": "staff"}
    r = client.post(f"/api/export/csv?profile={profile}", json=body)
    assert r.status_code == 200, r.text
    assert _csv_header(r.content) == expected_cols


@pytest.mark.parametrize("profile,expected_cols", [
    ("instantly", list(PROFILES["instantly"].keys())),
    ("smartlead", list(PROFILES["smartlead"].keys())),
    ("hubspot", list(PROFILES["hubspot"].keys())),
])
def test_export_xlsx_profile_header(client, profile, expected_cols, tmp_path):
    body = {"rows": [{"First Name": "Ann", "Email": "ann@x.com", "Company Name": "Acme"}], "tab": "staff"}
    r = client.post(f"/api/export/xlsx?profile={profile}", json=body)
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    assert header == expected_cols


def test_export_csv_no_profile_keeps_existing_behavior(client):
    body = {"rows": [{"a": "1", "b": "2"}], "tab": "staff"}
    r = client.post("/api/export/csv", json=body)
    assert r.status_code == 200, r.text
    assert _csv_header(r.content) == ["a", "b"]


def test_export_csv_unknown_profile_400(client):
    r = client.post("/api/export/csv?profile=bogus", json={"rows": [{"a": "1"}]})
    assert r.status_code == 400


# ---- HTTP-level tests: /api/jobs/{id}/export.csv and .xlsx (per-run workbook) ------------------

@pytest.fixture
def jobs_client(tmp_db, tmp_path, monkeypatch):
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


@pytest.mark.parametrize("profile,expected_cols", [
    ("instantly", list(PROFILES["instantly"].keys())),
    ("smartlead", list(PROFILES["smartlead"].keys())),
    ("hubspot", list(PROFILES["hubspot"].keys())),
])
def test_run_export_csv_profile_header(jobs_client, tmp_path, profile, expected_cols):
    _write_leads(tmp_path, "jobA", [
        {"_tab": "Sendable", "First Name": "Ann", "Email": "ann@x.com", "Company Name": "Acme"},
    ])
    r = jobs_client.get(f"/api/jobs/jobA/export.csv?profile={profile}")
    assert r.status_code == 200, r.text
    assert _csv_header(r.content) == expected_cols


@pytest.mark.parametrize("profile,expected_cols", [
    ("instantly", list(PROFILES["instantly"].keys())),
    ("smartlead", list(PROFILES["smartlead"].keys())),
    ("hubspot", list(PROFILES["hubspot"].keys())),
])
def test_run_export_xlsx_profile_header(jobs_client, tmp_path, profile, expected_cols):
    _write_leads(tmp_path, "jobB", [
        {"_tab": "Sendable", "First Name": "Ann", "Email": "ann@x.com", "Company Name": "Acme"},
    ])
    r = jobs_client.get(f"/api/jobs/jobB/export.xlsx?profile={profile}")
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    assert header == expected_cols


def test_run_export_csv_no_profile_keeps_tab_column(jobs_client, tmp_path):
    from app.sheets import CANONICAL_HEADER
    _write_leads(tmp_path, "jobC", [{"_tab": "Sendable", "First Name": "Ann"}])
    r = jobs_client.get("/api/jobs/jobC/export.csv")
    assert r.status_code == 200, r.text
    assert _csv_header(r.content) == ["_tab", *CANONICAL_HEADER]


def test_run_export_unknown_profile_400(jobs_client, tmp_path):
    _write_leads(tmp_path, "jobD", [{"_tab": "Sendable", "First Name": "Ann"}])
    r = jobs_client.get("/api/jobs/jobD/export.csv?profile=bogus")
    assert r.status_code == 400
    r2 = jobs_client.get("/api/jobs/jobD/export.xlsx?profile=bogus")
    assert r2.status_code == 400
