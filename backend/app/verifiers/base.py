"""Pluggable email-verification provider interface.

Every provider returns the same shape: {"email","result","quality","sendable_mv"}.
`result` is a lowercase verdict string (e.g. "ok", "invalid", "unknown", "retry");
`sendable_mv` is True only when the provider considers the address send-safe.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class EmailVerifier(ABC):
    @abstractmethod
    async def verify(self, email: str) -> dict:
        ...

    @abstractmethod
    async def verify_many(self, emails: list[str]) -> dict[str, dict]:
        ...

    async def aclose(self) -> None:
        """Release any provider-held resources (HTTP client, pool). Default: nothing to release.

        The run pipeline closes its verifier in a `finally` (jobs.py), so this MUST exist on every
        provider. It used to live only on MillionVerifier, which made the no-verifier path — the
        documented default when MV_API_KEY is unset — blow up with AttributeError at the end of
        enrichment and lose the whole run. Defining it here also means a third-party provider that
        implements just the two abstract methods, as CONTRIBUTING.md describes, works unmodified.
        """
        return None
