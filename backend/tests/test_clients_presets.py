"""DNC blocklist (file), presets + used-lead memory (DB)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import clients, db, presets
from app.models import SearchFilter, PersonFilter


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
def tmp_clients(tmp_path, monkeypatch):
    monkeypatch.setattr(clients, "_BASE", tmp_path)
    monkeypatch.setattr(clients, "_CLIENTS_FILE", tmp_path / "clients.json")
    monkeypatch.setattr(clients, "_CLIENTS_DIR", tmp_path / "clients")
    return tmp_path


def test_dnc_classifies_email_vs_domain(tmp_clients):
    clients.add_dnc("acme", ["bad@x.com, blocked.com", "www.evil.io"])
    dnc = clients.get_dnc("acme")
    assert "bad@x.com" in dnc["emails"]
    assert "blocked.com" in dnc["domains"] and "evil.io" in dnc["domains"]


def test_dnc_filter_blocks(tmp_clients):
    clients.add_dnc("acme", ["blocked.com", "no@acme.com"])
    f = clients.DncFilter("acme")
    assert f.blocks_domain("https://www.blocked.com/x") is True
    assert f.blocks_domain("ok.com") is False


def test_used_lead_memory_roundtrip(tmp_db):
    rows = [{"linkedin_url": "https://linkedin.com/in/jane", "email": "j@acme.com"}]
    assert clients.record_used("acme", rows, "july", "2026-07-17") == 1
    used = clients.load_used("acme")
    assert "https://linkedin.com/in/jane" in used
    assert used["https://linkedin.com/in/jane"]["campaign"] == "july"


def test_preset_save_load_delete(tmp_db):
    f = SearchFilter(person=PersonFilter(titles=["CFO"], countries=["NL"]))
    presets.save_preset("nl-cfo", f)
    assert "nl-cfo" in presets.list_presets()
    loaded = presets.get_preset("nl-cfo")
    assert loaded.person.titles == ["CFO"]
    assert presets.delete_preset("nl-cfo") is True
    assert presets.get_preset("nl-cfo") is None
