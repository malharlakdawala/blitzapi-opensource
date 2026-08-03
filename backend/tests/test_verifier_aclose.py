"""Every verifier must be closeable — the run pipeline closes one in a `finally`.

Regression guard: aclose() existed only on MillionVerifier, so with no verifier configured
(MV_API_KEY unset — the documented default) a pull collected and enriched leads, then died with
`'NoopVerifier' object has no attribute 'aclose'` and delivered zero rows.
"""
from __future__ import annotations

import pytest

from app.verifiers import NoopVerifier, get_verifier
from app.verifiers.base import EmailVerifier


async def test_noop_verifier_is_closeable():
    v = NoopVerifier()
    await v.aclose()   # must not raise


async def test_get_verifier_none_is_closeable():
    await get_verifier("none").aclose()


async def test_a_minimal_third_party_provider_inherits_aclose():
    """CONTRIBUTING.md tells contributors to implement verify + verify_many. That alone must be
    enough to survive a run."""

    class MyProvider(EmailVerifier):
        async def verify(self, email: str) -> dict:
            return {"email": email, "result": "ok", "quality": "", "sendable_mv": True}

        async def verify_many(self, emails: list[str]) -> dict[str, dict]:
            return {e: await self.verify(e) for e in emails}

    await MyProvider().aclose()   # must not raise


def test_aclose_is_part_of_the_interface():
    assert hasattr(EmailVerifier, "aclose"), "aclose must be declared on the base interface"
