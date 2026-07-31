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
