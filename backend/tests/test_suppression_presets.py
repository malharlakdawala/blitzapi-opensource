"""Global DNC suppression list (file) + presets + used-lead memory (DB)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import db, presets, suppression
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
def tmp_suppression(tmp_path, monkeypatch):
    monkeypatch.setattr(suppression, "_BASE", tmp_path)
    monkeypatch.setattr(suppression, "_SUPPRESSION_FILE", tmp_path / "suppression.json")
    return tmp_path


def test_dnc_classifies_email_vs_domain(tmp_suppression):
    suppression.add_dnc(["bad@x.com, blocked.com", "www.evil.io"])
    dnc = suppression.get_dnc()
    assert "bad@x.com" in dnc["emails"]
    assert "blocked.com" in dnc["domains"] and "evil.io" in dnc["domains"]


def test_dnc_filter_blocks(tmp_suppression):
    suppression.add_dnc(["blocked.com", "no@acme.com"])
    f = suppression.DncFilter()
    assert f.blocks_domain("https://www.blocked.com/x") is True
    assert f.blocks_domain("ok.com") is False


def test_used_lead_memory_roundtrip(tmp_db):
    rows = [{"linkedin_url": "https://linkedin.com/in/jane", "email": "j@acme.com"}]
    assert suppression.record_used(rows, "july", "2026-07-17") == 1
    used = suppression.load_used()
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
