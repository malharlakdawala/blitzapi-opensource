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

from .enrich import normalize_domain

BLOCKLIST_SHEET_ID = "1BGSGkJiJzFsx9yOsn_rxKBjO73mkI2LRvcWZQjckdoU"
_SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly",
           "https://www.googleapis.com/auth/drive.readonly"]


def _open_sheet():
    """Return the gspread Spreadsheet, or None if creds aren't configured."""
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        from .sheets import _google_creds_info
        info = _google_creds_info()
        if info is None:
            return None
        creds = Credentials.from_service_account_info(info, scopes=_SCOPES)
        return gspread.authorize(creds).open_by_key(BLOCKLIST_SHEET_ID)
    except Exception:  # noqa: BLE001 — fail open
        return None


def list_tabs() -> list[str]:
    """Client tab titles in the blocklist sheet (for the UI picker). [] if no creds."""
    sh = _open_sheet()
    if sh is None:
        return []
    try:
        return [ws.title for ws in sh.worksheets()]
    except Exception:  # noqa: BLE001
        return []


def _row_domain(row: list[str]) -> str:
    """Authoritative blocked domain from a row: col C (index 2), else the domain of col A."""
    col_c = row[2].strip() if len(row) > 2 else ""
    if col_c:
        return normalize_domain(col_c)
    col_a = row[0].strip() if row else ""
    if "@" in col_a:
        col_a = col_a.split("@", 1)[1]
    return normalize_domain(col_a)


def load_blocked_domains(tabs: list[str]) -> set[str]:
    """Exact blocked domains across the selected client tabs (email-level rows ignored)."""
    sh = _open_sheet()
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

    def __init__(self, tabs: list[str] | None):
        self.domains: set[str] = load_blocked_domains(tabs or [])

    def blocks_domain(self, domain: str) -> bool:
        d = normalize_domain(domain or "")
        return bool(d) and d in self.domains          # EXACT match, no subdomain chasing

    @property
    def size(self) -> int:
        return len(self.domains)
