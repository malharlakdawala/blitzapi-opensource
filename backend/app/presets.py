"""Saved ICP presets — reusable filter sets (file-based)."""
from __future__ import annotations

import json
from pathlib import Path

from .models import SearchFilter

_FILE = Path("data") / "presets.json"


def _load() -> dict:
    if _FILE.exists():
        return json.loads(_FILE.read_text(encoding="utf-8"))
    return {}


def _save(data: dict) -> None:
    _FILE.parent.mkdir(parents=True, exist_ok=True)
    _FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def list_presets() -> list[str]:
    return sorted(_load().keys())


def get_preset(name: str) -> SearchFilter | None:
    data = _load().get(name)
    return SearchFilter(**data) if data else None


def save_preset(name: str, filters: SearchFilter) -> None:
    data = _load()
    data[name] = filters.model_dump()
    _save(data)


def delete_preset(name: str) -> bool:
    data = _load()
    if name in data:
        del data[name]
        _save(data)
        return True
    return False
