"""Client blocklist — read from the shared Sales Boutique blocklist Google Sheet.

Verified against the live sheet "Global Blocklist Per Client" (2026-07), ONE TAB PER CLIENT:
  - A=Domain (raw, often a bounced email)   B=Source
  - C=Clean Domain   D=incl. http   E=incl. https   F=incl. https://www.   G=incl. http://www.
  - H=Block Level  ('domain' -> block the domain | 'email' -> block just that address)
  - Domain block: a lead is dropped when its (company/email) domain EXACTLY equals a blocked domain
    normalized from ANY of cols A/C-G (Brent: match across C-G, any format). No subdomain chasing.
  - Email rows (col H='email') contribute their address (col A) to a per-run email set, enforced
    AFTER enrichment (we only learn a lead's email then). Reuses the DNC email path.
  - Fail-OPEN: if the sheet/credentials are unavailable, block nothing (never kill a run).

Requires the Google service account (share the blocklist sheet with its client_email).
"""
from __future__ import annotations

import re

from .enrich import normalize_domain

BLOCKLIST_SHEET_ID = "1BGSGkJiJzFsx9yOsn_rxKBjO73mkI2LRvcWZQjckdoU"
_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly",
           "https://www.googleapis.com/auth/drive.readonly"]


def extract_sheet_id(link_or_id: str) -> str:
    """Accept a full Google Sheets URL or a bare id; return the id. Blank -> the global sheet."""
    s = (link_or_id or "").strip()
    if not s:
        return BLOCKLIST_SHEET_ID
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", s)
    return m.group(1) if m else s


def _open_sheet(sheet_id: str | None = None):
    """Return the gspread Spreadsheet (given id or the global blocklist sheet), or None if no creds."""
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        from .sheets import _google_creds_info
        info = _google_creds_info()
        if info is None:
            return None
        creds = Credentials.from_service_account_info(info, scopes=_SCOPES)
        return gspread.authorize(creds).open_by_key(sheet_id or BLOCKLIST_SHEET_ID)
    except Exception:  # noqa: BLE001 — fail open
        return None


def list_tabs(sheet_id: str | None = None) -> list[str]:
    """Client tab titles in the blocklist sheet (for the UI picker). [] if no creds."""
    sh = _open_sheet(sheet_id)
    if sh is None:
        return []
    try:
        return [ws.title for ws in sh.worksheets()]
    except Exception:  # noqa: BLE001
        return []


def preview_tab(tab: str, sheet_id: str | None = None) -> dict:
    """Validate a (sheet, tab) connection: return {ok, count, sample, error} for the UI 'Connect'
    button — a green tick + a first-few-domains preview so a user can confirm it's the right tab."""
    sh = _open_sheet(sheet_id)
    if sh is None:
        return {"ok": False, "count": 0, "sample": [], "error": "Google service account not configured."}
    try:
        sh.worksheet(tab)
    except Exception:  # noqa: BLE001
        avail = [ws.title for ws in sh.worksheets()] if sh else []
        return {"ok": False, "count": 0, "emails": 0, "sample": [],
                "error": f'Tab "{tab}" not found. Tabs in this sheet: {", ".join(avail[:20]) or "(none)"}'}
    bl = load_blocklist([tab], sheet_id)
    return {"ok": True, "count": len(bl["domains"]), "emails": len(bl["emails"]),
            "sample": bl["ordered"][:5], "error": ""}


# Real sheet layout (verified against "Global Blocklist Per Client", 2026-07):
#   A(0) Domain (raw, often a bounced email)   B(1) Source
#   C(2) Clean Domain   D(3) incl. http   E(4) incl. https   F(5) incl. https://www.   G(6) incl. http://www.
#   H(7) Block Level  ('domain' -> block the whole domain | 'email' -> block just that address)
_DOMAIN_COLS = (2, 3, 4, 5, 6)   # C–G: clean domain + 4 URL-shell variants (Brent: match across C–G)
_LEVEL_COL = 7                    # H
_A = 0


def _row_domains(row: list[str]) -> set[str]:
    """Every domain a row yields — normalized from col A's email-domain and cols C–G, so it matches no
    matter which format a source used."""
    out: set[str] = set()
    a = row[_A].strip() if len(row) > _A else ""
    if a:
        out.add(normalize_domain(a.split("@", 1)[1] if "@" in a else a))
    for idx in _DOMAIN_COLS:
        if len(row) > idx and row[idx].strip():
            out.add(normalize_domain(row[idx]))
    return {d for d in out if d and "." in d}


def _row_primary_domain(row: list[str]) -> str:
    """The single most human-recognizable domain for a row — the Clean Domain (col C) if present,
    else col A's domain. Used only for the ordered preview so it matches the sheet's top rows."""
    c = row[_DOMAIN_COLS[0]].strip() if len(row) > _DOMAIN_COLS[0] else ""   # col C = Clean Domain
    if c:
        d = normalize_domain(c)
        if d and "." in d:
            return d
    a = row[_A].strip() if len(row) > _A else ""
    if a:
        d = normalize_domain(a.split("@", 1)[1] if "@" in a else a)
        if d and "." in d:
            return d
    return ""


def load_blocklist(tabs: list[str], sheet_id: str | None = None) -> dict:
    """One pass over the selected tabs -> {'domains': set, 'emails': set, 'ordered': list}. Rows with
    Block Level (col H) == 'email' contribute the specific address (col A) to `emails` (enforced
    post-enrichment); all other rows contribute their domain(s) from cols C–G. `ordered` holds the first
    domain-level entries in SHEET ROW ORDER (deduped) so a preview matches the top of the tab. Reads
    each tab once."""
    sh = _open_sheet(sheet_id)
    domains: set[str] = set()
    emails: set[str] = set()
    ordered: list[str] = []                           # domain-level rows, in sheet order, deduped
    _ordered_seen: set[str] = set()
    if sh is None or not tabs:
        return {"domains": domains, "emails": emails, "ordered": ordered}
    for tab in tabs:
        try:
            rows = sh.worksheet(tab).get_all_values()
        except Exception:  # noqa: BLE001
            continue
        for row in rows[1:]:                          # skip header
            level = row[_LEVEL_COL].strip().lower() if len(row) > _LEVEL_COL else ""
            if level == "email":
                a = row[_A].strip().lower() if len(row) > _A else ""
                if "@" in a:
                    emails.add(a)
            else:                                     # 'domain' or blank -> domain-level
                domains |= _row_domains(row)
                if len(ordered) < 12:                 # only need enough for a small preview
                    p = _row_primary_domain(row)
                    if p and p not in _ordered_seen:
                        _ordered_seen.add(p); ordered.append(p)
    return {"domains": domains, "emails": emails, "ordered": ordered}


def load_blocked_domains(tabs: list[str], sheet_id: str | None = None) -> set[str]:
    """Exact blocked domains across the selected client tabs (email-level rows excluded)."""
    return load_blocklist(tabs, sheet_id)["domains"]


def load_blocked_emails(tabs: list[str], sheet_id: str | None = None) -> set[str]:
    """Email-level (col H = 'email') addresses across the selected tabs — blocked post-enrichment."""
    return load_blocklist(tabs, sheet_id)["emails"]


class BlocklistFilter:
    """Exact-domain blocklist built from selected client tab(s)."""

    def __init__(self, tabs: list[str] | None, sheet_id: str | None = None):
        self.domains: set[str] = load_blocked_domains(tabs or [], sheet_id)

    def blocks_domain(self, domain: str) -> bool:
        d = normalize_domain(domain or "")
        return bool(d) and d in self.domains          # EXACT match, no subdomain chasing

    @property
    def size(self) -> int:
        return len(self.domains)
