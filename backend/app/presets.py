"""Saved ICP presets — persisted in the database (SQLite locally / Supabase Postgres in prod)."""
from __future__ import annotations

from . import db
from .models import SearchFilter


def list_presets() -> list[str]:
    return db.preset_list()


def get_preset(name: str) -> SearchFilter | None:
    data = db.preset_get(name)
    return SearchFilter(**data) if data else None


def save_preset(name: str, filters: SearchFilter) -> None:
    db.preset_save(name, filters.model_dump())


def delete_preset(name: str) -> bool:
    return db.preset_delete(name)
