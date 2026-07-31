"""Global DNC (do-not-contact) suppression list + used-lead memory.

File-based:
  data/suppression.json      -> {"emails": [...], "domains": [...]}

Enforcement (in the pull engine):
  - DNC DOMAIN: filtered during collection (before spending enrich credits).
  - DNC EMAIL:  filtered after email enrichment (email isn't known before then).
  - used-lead:  skip mode drops previously-used leads; tag mode keeps them with a `used_in` note.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .enrich import normalize_domain

_BASE = Path("data")
_SUPPRESSION_FILE = _BASE / "suppression.json"

# Single-tenant sentinel for db.UsedLead.client — the column stays (avoids a migration) but every
# deployment of this tool is one team, so there is no per-client value to store there anymore.
_USED_LEAD_KEY = "default"


def _ensure() -> None:
    _BASE.mkdir(parents=True, exist_ok=True)


def get_dnc() -> dict:
    if _SUPPRESSION_FILE.exists():
        d = json.loads(_SUPPRESSION_FILE.read_text(encoding="utf-8"))
        return {"emails": d.get("emails", []), "domains": d.get("domains", [])}
    return {"emails": [], "domains": []}


def add_dnc(entries: list[str]) -> dict:
    """Classify each token: contains '@' -> email, else -> domain."""
    _ensure()
    dnc = get_dnc()
    emails = set(e.lower() for e in dnc["emails"])
    domains = set(dnc["domains"])
    for raw in entries:
        for tok in re.split(r"[,\n;]+", raw or ""):
            tok = tok.strip()
            if not tok:
                continue
            if "@" in tok:
                emails.add(tok.lower())
            else:
                domains.add(normalize_domain(tok))
    out = {"emails": sorted(emails), "domains": sorted(d for d in domains if d)}
    _SUPPRESSION_FILE.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def clear_dnc() -> dict:
    if _SUPPRESSION_FILE.exists():
        _SUPPRESSION_FILE.unlink()
    return {"emails": [], "domains": []}


class DncFilter:
    """Fast in-memory checker built once per run."""

    def __init__(self):
        d = get_dnc()
        self.emails: set[str] = {e.lower() for e in d["emails"]}
        self.domains: set[str] = set(d["domains"])

    def blocks_domain(self, domain: str) -> bool:
        return normalize_domain(domain) in self.domains if domain else False

    def blocks_email(self, email: str) -> bool:
        return (email or "").lower() in self.emails


# ---------------------------------------------------------------- used-lead memory
def load_used() -> dict[str, dict]:
    from . import db
    return db.used_load(_USED_LEAD_KEY)


def record_used(rows: list[dict], campaign: str, date: str) -> int:
    """Persist newly-used leads (those without an existing used_in) to the DB."""
    from . import db
    return db.used_record(_USED_LEAD_KEY, rows, campaign, date)
