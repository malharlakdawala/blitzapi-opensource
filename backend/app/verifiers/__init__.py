"""Email-verifier registry.

`get_verifier(name)` resolves a provider by name (`EMAIL_VERIFIER_PROVIDER` /
`settings.email_verifier_provider`). This is the real fix for "MillionVerifier should
be genuinely optional": with no provider configured, callers get a `NoopVerifier`
instead of `MillionVerifier` firing a live HTTP request with a blank api key.
"""
from __future__ import annotations

from typing import Optional

from ..config import get_effective_settings
from .base import EmailVerifier
from .millionverifier import MillionVerifier
from .noop import NoopVerifier

_REGISTRY: dict[str, type[EmailVerifier]] = {
    "millionverifier": MillionVerifier,
    "none": NoopVerifier,
}


def get_verifier(name: Optional[str] = None) -> EmailVerifier:
    s = get_effective_settings()
    resolved = (name or s.email_verifier_provider or "").strip().lower()
    if not resolved:
        resolved = "millionverifier" if s.mv_api_key else "none"
    cls = _REGISTRY.get(resolved, NoopVerifier)
    return cls()


__all__ = ["EmailVerifier", "MillionVerifier", "NoopVerifier", "get_verifier"]
