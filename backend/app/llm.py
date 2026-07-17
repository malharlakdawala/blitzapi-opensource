"""LLM client for ICP classification / normalization.

Default provider = Ollama Cloud (ollama.com) with qwen3.5:cloud. `think:false` is REQUIRED for
reasoning models (qwen returns empty content otherwise -> every lead would bucket as
`ollama_unavailable`). Provider is swappable to Anthropic (claude-haiku-4-5) via config.

The pipeline must NEVER hard-fail on the LLM: if it is unavailable or returns junk, the caller
falls back to deterministic ICP (exact-title + location) and routes uncertain leads to Manual_Review.
"""
from __future__ import annotations

import json
from typing import Any, Optional

import httpx

from .config import get_settings


class LLMUnavailable(Exception):
    pass


class LLMClient:
    def __init__(self):
        self.s = get_settings()

    async def chat_json(self, system: str, user: str, *, timeout: float = 60.0) -> dict[str, Any]:
        """Return parsed JSON from the model. Raises LLMUnavailable on any failure."""
        if not self.s.llm_enabled:
            raise LLMUnavailable("LLM disabled")
        try:
            if self.s.llm_provider == "anthropic":
                text = await self._anthropic(system, user, timeout)
            else:
                text = await self._ollama(system, user, timeout)
        except (httpx.HTTPError, httpx.TransportError) as e:
            raise LLMUnavailable(f"LLM transport error: {e}") from e
        return _extract_json(text)

    async def _ollama(self, system: str, user: str, timeout: float) -> str:
        url = f"{self.s.ollama_base_url.rstrip('/')}/api/chat"
        headers = {"Content-Type": "application/json"}
        if self.s.ollama_api_key:
            headers["Authorization"] = f"Bearer {self.s.ollama_api_key}"
        payload = {
            "model": self.s.ollama_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "think": self.s.ollama_think,          # False for reasoning models — critical
            "format": "json",
            "options": {"temperature": 0, "num_ctx": self.s.ollama_num_ctx},
        }
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        content = (data.get("message") or {}).get("content", "")
        if not content or not content.strip():
            raise LLMUnavailable("Empty LLM content (check think=false for reasoning models)")
        return content

    async def _anthropic(self, system: str, user: str, timeout: float) -> str:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.s.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.s.anthropic_model,
            "max_tokens": 2048,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        parts = data.get("content") or []
        text = "".join(p.get("text", "") for p in parts if p.get("type") == "text")
        if not text.strip():
            raise LLMUnavailable("Empty Anthropic content")
        return text


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # tolerate fences / stray prose around the JSON object or array
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start = text.find(open_c)
        end = text.rfind(close_c)
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start:end + 1])
                return parsed if isinstance(parsed, dict) else {"items": parsed}
            except json.JSONDecodeError:
                continue
    raise LLMUnavailable(f"LLM did not return JSON: {text[:200]}")
