"""Per-client DNC (do-not-contact) blocklist + used-lead memory.

File-based (mirrors Brent's proven design, no DB migration risk):
  data/clients.json                     -> [{"name": ...}]
  data/clients/<slug>.dnc.json          -> {"emails": [...], "domains": [...]}
  data/clients/<slug>.used.jsonl        -> one {"url","email","campaign","date"} per line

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
_CLIENTS_FILE = _BASE / "clients.json"
_CLIENTS_DIR = _BASE / "clients"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60] or "default"


def _ensure() -> None:
    _CLIENTS_DIR.mkdir(parents=True, exist_ok=True)
    if not _CLIENTS_FILE.exists():
        _CLIENTS_FILE.write_text("[]", encoding="utf-8")


def list_clients() -> list[dict]:
    _ensure()
    return json.loads(_CLIENTS_FILE.read_text(encoding="utf-8"))


def create_client(name: str) -> dict:
    _ensure()
    clients = list_clients()
    if not any(c["name"] == name for c in clients):
        clients.append({"name": name})
        _CLIENTS_FILE.write_text(json.dumps(clients, indent=2), encoding="utf-8")
    return {"name": name}


def delete_client(name: str) -> dict:
    """Remove a client from the list and delete its DNC file (used-lead memory lives in the DB)."""
    _ensure()
    clients = [c for c in list_clients() if c.get("name") != name]
    _CLIENTS_FILE.write_text(json.dumps(clients, indent=2), encoding="utf-8")
    p = _dnc_path(name)
    if p.exists():
        p.unlink()
    return {"deleted": name, "clients": clients}


def rename_client(old: str, new: str) -> dict:
    """Rename a client (and move its DNC file). Used-lead memory keyed by the old name is left as-is."""
    _ensure()
    new = (new or "").strip()
    if not new:
        return {"error": "New name is required."}
    clients = list_clients()
    if any(c.get("name") == new for c in clients if c.get("name") != old):
        return {"error": f'A client named "{new}" already exists.'}
    found = False
    for c in clients:
        if c.get("name") == old:
            c["name"] = new
            found = True
            break
    if not found:
        return {"error": "Client not found."}
    _CLIENTS_FILE.write_text(json.dumps(clients, indent=2), encoding="utf-8")
    oldp, newp = _dnc_path(old), _dnc_path(new)
    if oldp.exists() and _slug(old) != _slug(new):
        newp.parent.mkdir(parents=True, exist_ok=True)
        oldp.replace(newp)
    return {"renamed": new, "clients": clients}


def get_blocklist_conn(name: str) -> dict:
    """The client's connected block-list source: {sheet, tab} (blank if none)."""
    for c in list_clients():
        if c.get("name") == name:
            return {"sheet": c.get("blocklist_sheet", ""), "tab": c.get("blocklist_tab", "")}
    return {"sheet": "", "tab": ""}


def set_blocklist_conn(name: str, sheet: str, tab: str) -> dict:
    """Store (or clear, if tab is blank) the client's block-list sheet+tab connection."""
    _ensure()
    clients = list_clients()
    for c in clients:
        if c.get("name") == name:
            c["blocklist_sheet"] = (sheet or "").strip()
            c["blocklist_tab"] = (tab or "").strip()
            break
    else:
        clients.append({"name": name, "blocklist_sheet": (sheet or "").strip(), "blocklist_tab": (tab or "").strip()})
    _CLIENTS_FILE.write_text(json.dumps(clients, indent=2), encoding="utf-8")
    return get_blocklist_conn(name)


# ---------------------------------------------------------------- DNC
def _dnc_path(client: str) -> Path:
    return _CLIENTS_DIR / f"{_slug(client)}.dnc.json"


def get_dnc(client: str) -> dict:
    p = _dnc_path(client)
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        return {"emails": d.get("emails", []), "domains": d.get("domains", [])}
    return {"emails": [], "domains": []}


def add_dnc(client: str, entries: list[str]) -> dict:
    """Classify each token: contains '@' -> email, else -> domain."""
    _ensure()
    dnc = get_dnc(client)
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
    _dnc_path(client).write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def clear_dnc(client: str) -> dict:
    p = _dnc_path(client)
    if p.exists():
        p.unlink()
    return {"emails": [], "domains": []}


class DncFilter:
    """Fast in-memory checker built once per run."""

    def __init__(self, client: str, blocklists: list[str] | None = None):
        self.emails: set[str] = set()
        self.domains: set[str] = set()
        for c in ([client] + list(blocklists or [])):
            if not c:
                continue
            d = get_dnc(c)
            self.emails |= {e.lower() for e in d["emails"]}
            self.domains |= set(d["domains"])

    def blocks_domain(self, domain: str) -> bool:
        return normalize_domain(domain) in self.domains if domain else False

    def blocks_email(self, email: str) -> bool:
        return (email or "").lower() in self.emails


# ---------------------------------------------------------------- used-lead memory
def _used_path(client: str) -> Path:
    return _CLIENTS_DIR / f"{_slug(client)}.used.jsonl"


def load_used(client: str) -> dict[str, dict]:
    from . import db
    return db.used_load(client) if client else {}


def record_used(client: str, rows: list[dict], campaign: str, date: str) -> int:
    """Persist newly-used leads (those without an existing used_in) to the DB."""
    from . import db
    return db.used_record(client, rows, campaign, date) if client else 0
