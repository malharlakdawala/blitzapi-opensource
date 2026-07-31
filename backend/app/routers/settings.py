"""Admin-only runtime settings (Phase 4). DB-backed fallback for the fields env vars can also set —
env vars always win when non-blank, so a Docker deploy with real secrets in env is never shadowed by
an empty DB row (see config.get_effective_settings)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import db
from ..auth import require_admin
from ..config import OVERRIDABLE_SETTINGS, get_settings

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_admin)])


class SettingsIn(BaseModel):
    blitz_api_key: str = ""
    email_verifier_provider: str = ""
    mv_api_key: str = ""
    google_sheet_id: str = ""
    google_service_account_json: str = ""


@router.get("")
async def read_settings() -> dict:
    """One entry per overridable field: the current DB value (blank if unset) and whether an env var
    is currently overriding it (in which case the DB value has no effect until the env var is unset)."""
    env = get_settings()
    db_values = db.setting_get_all()
    return {
        key: {"value": db_values.get(key, ""), "env_override": bool(getattr(env, key, ""))}
        for key in OVERRIDABLE_SETTINGS
    }


@router.post("")
async def write_settings(body: SettingsIn) -> dict:
    db.settings_set_many({k: v for k, v in body.model_dump().items() if k in OVERRIDABLE_SETTINGS})
    return await read_settings()
