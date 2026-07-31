"""Application settings, loaded from environment / .env."""
from __future__ import annotations

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _strip_inline_comment(v: str) -> str:
    """pydantic-settings leaks trailing '# ...' inline comments into blank .env values; clean them."""
    v = v.strip()
    if v.startswith("#"):
        return ""
    # cut a ' #' inline comment (real API keys never contain a space)
    if " #" in v:
        v = v.split(" #", 1)[0].strip()
    return v


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Blitz
    blitz_api_key: str = ""
    blitz_base_url: str = "https://api.blitz-api.ai/v2"
    blitz_reveal_emails: bool = True

    # MillionVerifier (optional — email verification degrades to unknown/not-sendable without it)
    mv_api_key: str = ""
    mv_base_url: str = "https://api.millionverifier.com/api/v3/"
    # Verifier provider registry key ("millionverifier" | "none"). Blank defers to
    # "millionverifier" if MV_API_KEY is set, else "none" — see app/verifiers/__init__.py.
    email_verifier_provider: str = ""

    # Google Sheets (optional — degrades to a local .xlsx export without it)
    google_service_account_json: str = "./google_service_account.json"
    google_sheet_id: str = ""

    # App
    app_api_key: str = ""
    allowed_origins: str = "http://localhost:5173"
    database_url: str = "sqlite:///./data/icp.sqlite3"
    # Emergency kill-switch: set DISABLE_AUTO_RESUME=true to make the server boot WITHOUT relaunching
    # any interrupted run. Use it to break a crash loop where a poison run OOMs on resume, restarts,
    # and OOMs again forever. Boot clean, then resume/cancel the run manually from the Pulls tab.
    disable_auto_resume: bool = False

    # Run tuning
    blitz_page_size: int = 50
    chunk_oversample: int = 3
    chunk_max_leads: int = 150
    max_chunks: int = 200
    http_batch_size: int = 5

    @model_validator(mode="after")
    def _clean_strings(self):
        for name, val in self.__dict__.items():
            if isinstance(val, str):
                object.__setattr__(self, name, _strip_inline_comment(val))
        return self

    @property
    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Fields the Settings screen (Phase 4, admin-only) can fall back to a DB value for. Env vars always
# win when non-blank — a Docker deploy with real secrets in env is never shadowed by an empty DB row.
OVERRIDABLE_SETTINGS = (
    "blitz_api_key",
    "email_verifier_provider",
    "mv_api_key",
    "google_sheet_id",
    "google_service_account_json",
)


def get_effective_settings() -> Settings:
    """`get_settings()` overlaid with admin-configured DB values for `OVERRIDABLE_SETTINGS`. Not
    cached — a POST to /api/settings must take effect on the very next request."""
    from . import db  # local import: db.py imports get_settings, so this avoids a circular import

    base = get_settings()
    db_values = db.setting_get_all()
    data = None
    for key in OVERRIDABLE_SETTINGS:
        if not getattr(base, key, "") and db_values.get(key):
            if data is None:
                data = base.model_dump()
            data[key] = db_values[key]
    return base if data is None else Settings.model_construct(**data)
