"""MillionVerifier client.

GET https://api.millionverifier.com/api/v3/?email=<e>&api=<key>&timeout=15
Verdicts: ok | catch_all | invalid | unknown | disposable.
Rules (from n8n memory):
  - Batch (concurrency ~5); fail-CLOSED — a transport/HTTP error becomes result='retry', NEVER 'ok'.
  - Only result == 'ok' is send-safe (combined with Domain Match downstream).
"""
from __future__ import annotations

import asyncio
from typing import Optional

import httpx

from ..config import get_effective_settings
from .base import EmailVerifier

_SEND_SAFE = "ok"


class MillionVerifier(EmailVerifier):
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None,
                 concurrency: int = 5):
        s = get_effective_settings()
        self.api_key = api_key or s.mv_api_key
        self.base_url = (base_url or s.mv_base_url).rstrip("/") + "/"
        self._sem = asyncio.Semaphore(concurrency)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(20.0))

    async def aclose(self):
        await self._client.aclose()

    async def verify(self, email: str) -> dict:
        """Return {'email','result','quality','sendable_mv'}; fail-closed to result='retry'."""
        email = (email or "").strip()
        if not email:
            return {"email": email, "result": "invalid", "quality": "", "sendable_mv": False}
        params = {"email": email, "api": self.api_key, "timeout": 15}
        try:
            async with self._sem:
                r = await self._client.get(self.base_url, params=params)
            r.raise_for_status()
            data = r.json()
            result = str(data.get("result") or "unknown").lower()
            quality = str(data.get("quality") or "")
            return {
                "email": email,
                "result": result,
                "quality": quality,
                "sendable_mv": result == _SEND_SAFE,
            }
        except (httpx.HTTPError, httpx.TransportError, ValueError):
            # fail CLOSED — never let an error masquerade as verified
            return {"email": email, "result": "retry", "quality": "", "sendable_mv": False}

    async def verify_many(self, emails: list[str]) -> dict[str, dict]:
        """Per-email results keyed by email (deduped). Concurrency bounded by the semaphore."""
        uniq = list(dict.fromkeys(e.strip() for e in emails if e and e.strip()))
        results = await asyncio.gather(*(self.verify(e) for e in uniq))
        return {res["email"]: res for res in results}
