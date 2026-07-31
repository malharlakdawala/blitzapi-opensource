"""Verifier registry: with no provider configured, get_verifier() must return a
NoopVerifier and never fire a live HTTP request (the bug MillionVerifier had when
MV_API_KEY was blank: it still called out with api="")."""
from __future__ import annotations

import httpx

from app.verifiers import get_verifier
from app.verifiers.millionverifier import MillionVerifier
from app.verifiers.noop import NoopVerifier


class _StubSettings:
    mv_api_key = ""
    mv_base_url = "https://api.millionverifier.com/api/v3/"
    email_verifier_provider = ""


def test_get_verifier_defaults_to_noop_when_mv_key_unset(monkeypatch):
    monkeypatch.setattr("app.verifiers.get_effective_settings", lambda: _StubSettings())
    assert isinstance(get_verifier(), NoopVerifier)
    # jobs.py calls get_verifier(settings.email_verifier_provider) -- an empty string,
    # not None -- must resolve the same way.
    assert isinstance(get_verifier(""), NoopVerifier)


def test_get_verifier_picks_millionverifier_when_key_set(monkeypatch):
    stub = _StubSettings()
    stub.mv_api_key = "test-key"
    monkeypatch.setattr("app.verifiers.get_effective_settings", lambda: stub)
    monkeypatch.setattr("app.verifiers.millionverifier.get_effective_settings", lambda: stub)
    verifier = get_verifier()
    assert isinstance(verifier, MillionVerifier)


async def test_noop_verifier_makes_no_outbound_http_request(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("NoopVerifier must never make an outbound HTTP request")

    monkeypatch.setattr(httpx.AsyncClient, "get", _boom)
    monkeypatch.setattr("app.verifiers.get_effective_settings", lambda: _StubSettings())

    verifier = get_verifier()
    result = await verifier.verify("someone@example.com")
    assert result == {
        "email": "someone@example.com",
        "result": "unknown",
        "quality": "",
        "sendable_mv": False,
    }

    many = await verifier.verify_many(["a@example.com", "b@example.com", ""])
    assert set(many) == {"a@example.com", "b@example.com"}
    assert all(v["sendable_mv"] is False and v["result"] == "unknown" for v in many.values())
