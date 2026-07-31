"""No-op verifier used when no email-verification provider is configured.

Every address comes back unverified/not-sendable rather than the old behavior of
firing a real MillionVerifier HTTP request with a blank api key.
"""
from __future__ import annotations

from .base import EmailVerifier


class NoopVerifier(EmailVerifier):
    async def verify(self, email: str) -> dict:
        email = (email or "").strip()
        return {"email": email, "result": "unknown", "quality": "", "sendable_mv": False}

    async def verify_many(self, emails: list[str]) -> dict[str, dict]:
        uniq = list(dict.fromkeys(e.strip() for e in emails if e and e.strip()))
        return {e: {"email": e, "result": "unknown", "quality": "", "sendable_mv": False} for e in uniq}
