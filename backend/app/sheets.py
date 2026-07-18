"""Output writer — Google Sheets (canonical tabs/header) with a local-CSV fallback.

Rules ported from n8n memory:
  - Canonical header seeded on tab create (never rely on Google's 26-col default).
  - Access by header NAME, never column letter.
  - Tabs: Raw_Leads, ICP_Passed_With_Email, ICP_Passed_Without_Email, ICP_Failed_With_Email,
    ICP_Failed_Without_Email, Manual_Review, Recovery_Not_Sendable, Run_Status.
  - Run_Status counts must reconcile to the actual written tabs.

If the Google service-account JSON isn't present/valid, we transparently fall back to writing
per-tab CSVs under data/runs/<run_id>/ so the pipeline is fully testable without creds.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Optional

from .config import get_settings
from .models import COUNTRIES

# ISO-2 -> display name, so Location reads "United Kingdom", never "GB" (Brent: Location is the
# mail-merge variable they actually use).
_CODE2NAME = {code.upper(): name for code, name in COUNTRIES}


def _copy_ready_location(lead: dict) -> str:
    """Person city -> company HQ city -> full country name (Brent 2026-06-05 / Tim 2026-06-23)."""
    city = (lead.get("city") or "").strip()
    if city:
        return city
    hq = (lead.get("hq_city") or "").strip()
    if hq:
        return hq
    cc = (lead.get("country") or lead.get("hq_country") or "").strip()
    return _CODE2NAME.get(cc.upper(), cc)

CANONICAL_HEADER = [
    "Outreach Week", "Contacted", "Status ICP Check", "ICP Check", "ICP Prompt",
    "First Name", "First Name Lowercase", "Gender", "Last Name", "Formal Last Name (DE)",
    "Original Title", "Title", "Title Lowercase", "Title Lowercase Plural",
    "Original CN", "Company Name", "Website", "# of Employees",
    "Original Industry", "Industry", "Target Industry", "Force-Fit Industry",
    "Person City", "Person Country", "Location", "Company HQ City", "Company HQ Country",
    "Email", "Sendable", "Email Source", "Blitz Email Status",
    "Person Linkedin Url", "Company Linkedin Url", "Company Description", "Company Keywords",
    "B2B/B2C", "Physical Stores", "ESP", "Blocklist", "Phone Number", "Department",
    "Icebreaker Temp", "Icebreaker", "Social Proof",
    "Domain Match", "Name Match", "Verification Provider", "Verification Status",
    "Verification Quality Score", "Title Match",
    "Colleague 1 First Name", "Colleague 1 Last Name", "Colleague 1 Title", "Colleague 1 Email",
    "Colleague 2 First Name", "Colleague 2 Last Name", "Colleague 2 Title", "Colleague 2 Email",
    "Colleague 3 First Name", "Colleague 3 Last Name", "Colleague 3 Title", "Colleague 3 Email",
    "Colleague 4 First Name", "Colleague 4 Last Name", "Colleague 4 Title", "Colleague 4 Email",
]

TABS = [
    "ICP_Passed_With_Email", "ICP_Passed_Without_Email", "ICP_Failed_With_Email",
    "ICP_Failed_Without_Email", "Manual_Review", "Recovery_Not_Sendable", "Raw_Leads", "Run_Status",
]


def _formal_de(lead: dict) -> str:
    """German formal address (Herr/Frau + last name) by gender — filled for every lead (matches the
    old n8n `salutation_last_name_de`), bare last name when gender is unknown."""
    ln = lead.get("last_name") or ""
    if not ln:
        return ""
    g = (lead.get("gender") or "").lower()
    return f"Herr {ln}" if g == "male" else (f"Frau {ln}" if g == "female" else ln)


def lead_to_row(lead: dict) -> dict:
    """Map an internal lead dict to the canonical header names (missing -> '')."""
    row = {h: "" for h in CANONICAL_HEADER}
    m = {
        "Status ICP Check": lead.get("icp_status"),
        "ICP Check": lead.get("icp_check"),
        "First Name": lead.get("first_name"),
        "First Name Lowercase": (lead.get("first_name") or "").lower(),
        "Gender": lead.get("gender"),
        "Last Name": lead.get("last_name"),
        "Original Title": lead.get("title"),
        "Title": lead.get("title_clean") or lead.get("title"),
        "Title Lowercase": (lead.get("title_clean") or lead.get("title") or "").lower(),
        "Title Lowercase Plural": lead.get("title_plural"),
        "Original CN": lead.get("company"),
        "Company Name": lead.get("company_clean") or lead.get("company"),
        "Website": lead.get("website"),
        "# of Employees": lead.get("employees"),
        "Original Industry": lead.get("industry"),
        "Industry": lead.get("industry_clean") or lead.get("industry"),
        "Target Industry": lead.get("target_industry"),
        "Force-Fit Industry": lead.get("force_fit_industry"),
        "Physical Stores": lead.get("physical_stores"),
        "Icebreaker": lead.get("icebreaker"),
        "Icebreaker Temp": lead.get("icebreaker"),
        "Formal Last Name (DE)": _formal_de(lead),
        "Company HQ City": lead.get("hq_city"),
        "Company HQ Country": lead.get("hq_country"),
        "Company Description": lead.get("description"),
        "Company Keywords": lead.get("company_keywords"),
        "Person City": lead.get("city"),
        "Person Country": lead.get("country"),
        "Location": _copy_ready_location(lead),
        "Email": lead.get("email"),
        "Sendable": lead.get("sendable"),
        "Email Source": lead.get("email_source"),
        "Blitz Email Status": lead.get("blitz_email_status"),
        "Person Linkedin Url": lead.get("linkedin_url"),
        "Company Linkedin Url": lead.get("company_linkedin_url"),
        "B2B/B2C": lead.get("b2b_b2c"),
        "Domain Match": lead.get("domain_match"),
        "Name Match": lead.get("name_match"),
        "Verification Provider": lead.get("verification_provider"),
        "Verification Status": lead.get("verification_status"),
        "Verification Quality Score": lead.get("verification_quality"),
        "Title Match": lead.get("title_match"),
        "Social Proof": lead.get("social_proof"),
        "Department": lead.get("job_function"),
    }
    for i in range(1, 5):
        col = lead.get(f"colleague_{i}") or {}
        m[f"Colleague {i} First Name"] = col.get("first_name", "")
        m[f"Colleague {i} Last Name"] = col.get("last_name", "")
        m[f"Colleague {i} Title"] = col.get("title", "")
        m[f"Colleague {i} Email"] = col.get("email", "")
    for k, v in m.items():
        if v is not None:
            row[k] = v
    return row


class LocalXlsxOutput:
    """Local fallback — ONE .xlsx workbook with a worksheet per tab (mirrors the Sheets output).

    Used when the Google service account isn't configured. `write_tab` APPENDS (creating the tab
    with its header on first use) so the pull engine can deliver progressively, chunk by chunk;
    an existing workbook is reopened on init so an interrupted run resumes into the same file."""

    def __init__(self, run_id: str, base: Optional[Path] = None):
        from openpyxl import Workbook, load_workbook
        self.dir = (base or Path("data/runs")) / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / f"ICP_{run_id}.xlsx"
        if self.path.exists():                 # resume — reopen and append into the same book
            self.wb = load_workbook(self.path)
        else:
            self.wb = Workbook()
            self.wb.remove(self.wb.active)      # drop the default empty sheet

    def _sheet(self, name: str, header: list[str]):
        title = name[:31]
        if title in self.wb.sheetnames:
            return self.wb[title]
        ws = self.wb.create_sheet(title=title)
        ws.append(header)
        ws.freeze_panes = "A2"
        return ws

    def write_tab(self, tab: str, rows: list[dict]) -> None:
        ws = self._sheet(tab, CANONICAL_HEADER)   # created-with-header once, appended thereafter
        for r in rows:
            ws.append([r.get(h, "") for h in CANONICAL_HEADER])
        self.wb.save(self.path)

    def write_run_status(self, summary: dict) -> None:
        if "Run_Status" in self.wb.sheetnames:    # rewrite (not append) so counts reflect the final state
            self.wb.remove(self.wb["Run_Status"])
        ws = self._sheet("Run_Status", ["Key", "Value"])
        for k, v in summary.items():
            ws.append([k, json.dumps(v) if isinstance(v, (dict, list)) else str(v)])
        self.wb.save(self.path)

    @property
    def location(self) -> str:
        return str(self.path.resolve())


class GoogleSheetsOutput:
    """Writes to a Google Sheet via a service account (gspread)."""

    def __init__(self, run_id: str, spreadsheet_id: str = "", title: str = ""):
        import gspread  # local import so CSV path needs no google deps
        from google.oauth2.service_account import Credentials

        scopes = ["https://www.googleapis.com/auth/spreadsheets",
                  "https://www.googleapis.com/auth/drive"]
        info = _google_creds_info()          # supports a file path OR inline JSON (Doppler-friendly)
        creds = Credentials.from_service_account_info(info, scopes=scopes)
        self.gc = gspread.authorize(creds)
        if spreadsheet_id:
            self.sh = self.gc.open_by_key(spreadsheet_id)
            self._reset_run_tabs()      # one shared sheet, reused — wipe the previous run so it's clean
        else:
            # A service account has NO Drive storage, so gc.create() fails with a quota error. Require a
            # user-owned sheet shared with the SA instead (set GOOGLE_SHEET_ID).
            raise RuntimeError(
                "GOOGLE_SHEET_ID is not set. A Google service account can't create sheets — create a "
                "sheet in your own Drive, share it (Editor) with the service-account email, and set "
                "GOOGLE_SHEET_ID to that sheet's id.")
        self.url = self.sh.url

    def _reset_run_tabs(self) -> None:
        """Clear the standard run tabs so a reused sheet shows only the latest run's results."""
        for name in TABS:
            try:
                self.sh.worksheet(name).clear()
            except Exception:  # noqa: BLE001 — tab may not exist yet
                pass

    def _tab(self, name: str, header: list[str]):
        try:
            ws = self.sh.worksheet(name)
        except Exception:  # noqa: BLE001
            ws = self.sh.add_worksheet(title=name, rows=1000, cols=max(26, len(header)))
        existing = ws.row_values(1)
        if existing != header:                       # header-seed (avoid 26-col default)
            ws.update([header], "A1")
            ws.freeze(rows=1)
        return ws

    def write_tab(self, tab: str, rows: list[dict]) -> None:
        ws = self._tab(tab, CANONICAL_HEADER)
        if rows:
            values = [[r.get(h, "") for h in CANONICAL_HEADER] for r in rows]
            ws.append_rows(values, value_input_option="RAW")

    def write_run_status(self, summary: dict) -> None:
        ws = self._tab("Run_Status", ["Key", "Value"])
        ws.clear()                                     # rewrite so a resumed run doesn't stack blocks
        ws.update([["Key", "Value"]], "A1")
        ws.append_rows([[k, json.dumps(v) if isinstance(v, (dict, list)) else str(v)]
                        for k, v in summary.items()], value_input_option="RAW")

    @property
    def location(self) -> str:
        return self.url


def _google_creds_info() -> Optional[dict]:
    """Resolve the service-account credential from either a FILE PATH or INLINE JSON.

    `GOOGLE_SERVICE_ACCOUNT_JSON` may be:
      - a path to a .json file (local dev), or
      - the raw JSON content itself (Doppler / env-var friendly — store the whole JSON as one secret).
    Returns a valid creds dict, or None if not configured / still the placeholder.
    """
    s = get_settings()
    val = (s.google_service_account_json or "").strip()
    if not val:
        return None
    data: Optional[dict] = None
    if val.startswith("{"):
        try:
            data = json.loads(val)
        except json.JSONDecodeError:
            return None
    else:
        p = Path(val)
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return None
    if data and data.get("private_key") and data["private_key"] != "PASTE_ME":
        return data
    return None


def make_output(run_id: str, spreadsheet_id: str = "", title: str = ""):
    """Google Sheets if a real service-account credential is configured, else local .xlsx fallback."""
    if _google_creds_info() is not None:
        return GoogleSheetsOutput(run_id, spreadsheet_id or get_settings().google_sheet_id, title)
    return LocalXlsxOutput(run_id)
