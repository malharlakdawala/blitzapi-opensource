"""Client blocklist — read from the shared Sales Boutique blocklist Google Sheet.

EXACT logic (Tim 2026-06-25, ported from n8n Sub-B "Apply Blocklist" v19):
  - Sheet `1BGSGkJiJzFsx9yOsn_rxKBjO73mkI2LRvcWZQjckdoU`, ONE TAB PER CLIENT.
  - Columns: A=raw value (usually a bounced email), B=source, C=Clean Domain (AUTHORITATIVE),
    D=http, E=https, F=http://www., G=Block Level ('domain' | 'email'; blank = domain).
  - At lead-list build: block a lead when its (company/email) domain **EXACTLY equals** a blocked
    Clean Domain (col C; fall back to the domain of col A). NO parent/subdomain chasing.
  - **IGNORE `level=email` rows** here — those are enforced downstream at Smartlead/GetSales.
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
        return {"ok": False, "count": 0, "sample": [],
                "error": f'Tab "{tab}" not found. Tabs in this sheet: {", ".join(avail[:20]) or "(none)"}'}
    doms = sorted(load_blocked_domains([tab], sheet_id))
    return {"ok": True, "count": len(doms), "sample": doms[:5], "error": ""}


def _row_domain(row: list[str]) -> str:
    """Authoritative blocked domain from a row: col C (index 2), else the domain of col A."""
    col_c = row[2].strip() if len(row) > 2 else ""
    if col_c:
        return normalize_domain(col_c)
    col_a = row[0].strip() if row else ""
    if "@" in col_a:
        col_a = col_a.split("@", 1)[1]
    return normalize_domain(col_a)


def load_blocked_domains(tabs: list[str], sheet_id: str | None = None) -> set[str]:
    """Exact blocked domains across the selected client tabs (email-level rows ignored)."""
    sh = _open_sheet(sheet_id)
    out: set[str] = set()
    if sh is None or not tabs:
        return out
    for tab in tabs:
        try:
            rows = sh.worksheet(tab).get_all_values()
        except Exception:  # noqa: BLE001
            continue
        for row in rows[1:]:                          # skip header
            level = row[6].strip().lower() if len(row) > 6 else ""
            if level == "email":                      # ignore email-level rows at prospecting
                continue
            dom = _row_domain(row)
            if dom and "." in dom:
                out.add(dom)
    return out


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
