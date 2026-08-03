"""BLITZ_REVEAL_EMAILS=false must veto email reveal even when a run asks for it.

Regression guard: the setting existed in config.py but was read nowhere, so the credit-saving
switch that .env.example advertises ("turn off to save credits during testing") silently did
nothing — RunConfig.reveal_emails defaults to True, so every run still paid for reveals.
"""
from __future__ import annotations

import inspect

from app import jobs
from app.config import Settings


def test_reveal_is_gated_on_the_env_setting():
    """The reveal branch must consult the settings flag, not just cfg.reveal_emails."""
    src = inspect.getsource(jobs)
    marker = "if cfg.reveal_emails and get_settings().blitz_reveal_emails"
    assert marker in src, "email reveal must be gated on BLITZ_REVEAL_EMAILS as well as the run config"


def test_setting_parses_false_from_env(monkeypatch):
    monkeypatch.setenv("BLITZ_REVEAL_EMAILS", "false")
    assert Settings(_env_file=None).blitz_reveal_emails is False


def test_setting_defaults_true(monkeypatch):
    monkeypatch.delenv("BLITZ_REVEAL_EMAILS", raising=False)
    assert Settings(_env_file=None).blitz_reveal_emails is True
