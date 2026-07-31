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

from .config import get_effective_settings
from .enrich import company_slug, is_free_mail, is_non_company_domain, root_label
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

# Brent's MasterSheet column set (Sales_Boutique_CSV_Lead_Template.xlsx) + the extra analytical
# columns from the n8n reference (Person City/Country, HQ, Website Traffic Tier, Force-Fit, Sendable,
# Email Source, Company Description/Keywords, match/quality-alert + debug columns).
CANONICAL_HEADER = [
    "Outreach Week", "Contacted", "Enriching Status APIs", "Enriching Status ChatGPT",
    "Enriching Status Hunter", "Status ICP Check",
    "First Name", "First Name Lowercase", "Gender", "Last Name", "Formal Last Name",
    "Original Title", "Title", "Title Lowercase", "Title Lowercase Plural",
    "Original CN", "Company Name", "Website",
    "Person City", "Person Country", "Location", "Company HQ City", "Company HQ Country",
    "Original Industry", "Industry", "# of Employees", "Website Traffic Tier",
    "Target Industry", "Force-Fit Industry", "Industry Sub-Category",
    "Email", "Sendable", "Email Confidence", "Verification Status", "Verification Quality", "Email Source",
    "Person Linkedin Url", "Company Linkedin Url",
    "Company Description", "Company Keywords",
    "Blocklist", "Company RTRO", "Sustainability RTRO", "News RTRO",
    "Physical Stores", "B2B/B2C", "ESP", "ICP Check", "ICP Prompt",
    "Icebreaker Temp", "Icebreaker", "Social Proof", "Phone Number", "Time in Role", "Department",
    "Colleague 1 First Name", "Colleague 1 Last Name", "Colleague 1 Title", "Colleague 1 Email",
    "Colleague 2 First Name", "Colleague 2 Last Name", "Colleague 2 Title", "Colleague 2 Email",
    "Colleague 3 First Name", "Colleague 3 Last Name", "Colleague 3 Title", "Colleague 3 Email",
    "Colleague 4 First Name", "Colleague 4 Last Name", "Colleague 4 Title", "Colleague 4 Email",
    "Used In",
    "_tab_route", "_website_source", "_icp_overall_pass", "Blitz Email Status",
    "Name-Email Match", "Company-Domain Match", "Company-Name Match",
    "Quality Alert", "Quality Alert Count",
]

TABS = [
    "ICP_Passed_With_Email", "ICP_Passed_Without_Email", "ICP_Failed_With_Email",
    "ICP_Failed_Without_Email", "Manual_Review", "Recovery_Not_Sendable", "Raw_Leads", "Run_Status",
]


def _gs_retry(fn, *args, **kwargs):
    """Retry a gspread/Google-Sheets API call on transient errors (429 rate-limit, 5xx). Google
    Sheets throttles + occasionally 503s on big runs; without this, one blip kills the whole pull.
    Each write is a single API call, so a retry can't double-write (a failed call wrote nothing)."""
    import time as _t
    last = None
    tries = 9
    for attempt in range(tries):
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001 — gspread.exceptions.APIError and friends
            last = e
            code = getattr(getattr(e, "response", None), "status_code", None)
            is_api_error = "APIError" in type(e).__name__
            transient = code in (429, 500, 502, 503, 504) or (is_api_error and code is None)
            if not transient or attempt == tries - 1:
                raise
            _t.sleep(min(1.5 * (2 ** attempt), 30))     # 1.5,3,6,12,24,30,30,30 -> ~2min ride-out
    raise last  # pragma: no cover


def _clean_url(u) -> str:
    """Decode percent-encoded LinkedIn vanity slugs (accents/emoji) to readable form for the sheet,
    e.g. 'lina-schr%c3%b6der' -> 'lina-schröder'. Two passes clear the rare double-encode (%2525…).
    The encoded form still works when clicked; this is readability + neutralizes the double-encode."""
    import urllib.parse
    u = (u or "").strip()
    if "%" not in u:
        return u
    try:
        for _ in range(2):
            dec = urllib.parse.unquote(u)
            if dec == u:
                break
            u = dec
    except Exception:  # noqa: BLE001
        pass
    return u


def _formal_de(lead: dict) -> str:
    """German formal address (Herr/Frau + last name) by gender — filled for every lead (matches the
    old n8n `salutation_last_name_de`), bare last name when gender is unknown."""
    ln = lead.get("last_name") or ""
    if not ln:
        return ""
    g = (lead.get("gender") or "").lower()
    return f"Herr {ln}" if g == "male" else (f"Frau {ln}" if g == "female" else ln)


def _email_audit_cols(lead: dict) -> dict:
    """The n8n-style granular match columns + quality alert + a plain-English confidence tier,
    derived from the lead's email. 'Email Confidence' lets a reviewer tell a Blitz-FOUND address
    (high) from a pattern-GUESSED one (lower) at a glance — they otherwise look identical."""
    email = (lead.get("email") or "").strip()
    guessed = lead.get("email_source") == "synthesized_pattern"
    if "@" not in email:
        return {"Name-Email Match": "NO_EMAIL", "Company-Domain Match": "NO_EMAIL",
                "Company-Name Match": "NO_EMAIL", "Email Confidence": "",
                "Quality Alert": "", "Quality Alert Count": 0}
    edom = email.split("@", 1)[1].lower()
    name_status = "OK" if lead.get("name_match") == "yes" else "MISMATCH"
    if is_free_mail(email):
        return {"Name-Email Match": name_status, "Company-Domain Match": "NO_DATA",
                "Company-Name Match": "NO_DATA", "Email Confidence": "Low — personal domain",
                "Quality Alert": "Free/personal email domain", "Quality Alert Count": 1}
    site = lead.get("website") or lead.get("company_website") or ""
    edom_junk = is_non_company_domain(edom)
    site_junk = is_non_company_domain(site)
    eroot = root_label(edom)
    webroot = root_label(site) if (site and not site_junk) else ""   # a junk website can't corroborate
    compslug = company_slug(lead.get("company_clean") or lead.get("company") or "")
    # A junk email domain is never a real company-domain match, even if the (junk) website equals it.
    dom_ok = (not edom_junk) and bool(webroot and eroot and (webroot == eroot or webroot in eroot or eroot in webroot))
    name_ok = (not edom_junk) and bool(compslug and eroot and (compslug == eroot or compslug in eroot or eroot in compslug))
    alerts = []
    if lead.get("duplicate_email"):
        alerts.append("Duplicate email — same address on another lead (likely a duplicate profile)")
    # Junk domain: email OR website is a social / link-in-bio / shortener page, not a real company
    # site (Brent: chris@linkedin.com). Flagged even if it slipped past the routing guard.
    if edom_junk or site_junk:
        alerts.append("Non-company domain (social / link-in-bio / shortener) — not a real company site")
    # Three-way check: the email must line up with the website OR the company name; if it matches
    # NEITHER, flag it (Brent: company name, website domain and email domain should reasonably agree).
    if not dom_ok and not name_ok:
        alerts.append(f'Email domain "{edom}" does not match website or company name')
    # A GUESSED address whose domain isn't the company's is the exact case Brent flagged (a guess
    # landing on a shared catch-all like uk.com that verifies "ok" but isn't really the company).
    if edom_junk:
        confidence = "Low — non-company domain"
    elif guessed and not dom_ok:
        alerts.append("Guessed email on a domain that isn't the company's — verify before use")
        confidence = "Low — guessed, domain mismatch"
    elif guessed:
        confidence = "Medium — guessed (pattern), domain matches"
    else:
        confidence = "High — found by Blitz"
    return {
        "Name-Email Match": name_status,
        "Company-Domain Match": "OK" if dom_ok else "MISMATCH",
        "Company-Name Match": "OK" if name_ok else "MISMATCH",
        "Email Confidence": confidence,
        "Quality Alert": "; ".join(alerts),
        "Quality Alert Count": len(alerts),
    }


def lead_to_row(lead: dict) -> dict:
    """Map an internal lead dict to the canonical header names (missing -> '')."""
    row = {h: "" for h in CANONICAL_HEADER}
    title = lead.get("title_clean") or lead.get("title") or ""
    m = {
        "Enriching Status APIs": "enriched" if (lead.get("email") or lead.get("description")) else "partial",
        "Enriching Status ChatGPT": "enriched" if (lead.get("gender") in ("male", "female")) else "fallback",
        "Status ICP Check": lead.get("icp_status"),
        "ICP Check": lead.get("icp_check"),
        "ICP Prompt": lead.get("icp_prompt"),
        "First Name": lead.get("first_name"),
        "First Name Lowercase": (lead.get("first_name") or "").lower(),
        "Gender": lead.get("gender"),
        "Last Name": lead.get("last_name"),
        "Formal Last Name": _formal_de(lead),
        "Original Title": lead.get("title"),
        "Title": title,
        "Title Lowercase": title.lower(),
        "Title Lowercase Plural": lead.get("title_plural"),
        "Original CN": lead.get("company"),
        "Company Name": lead.get("company_clean") or lead.get("company"),
        "Website": lead.get("website"),
        "Person City": lead.get("city"),
        "Person Country": lead.get("country"),
        "Location": _copy_ready_location(lead),
        "Company HQ City": lead.get("hq_city"),
        "Company HQ Country": lead.get("hq_country"),
        "Original Industry": lead.get("industry"),
        "Industry": lead.get("industry_clean") or lead.get("industry"),
        "# of Employees": lead.get("employees"),
        "Website Traffic Tier": lead.get("web_traffic_tier"),
        "Target Industry": lead.get("target_industry"),
        "Force-Fit Industry": lead.get("force_fit_industry"),
        "Industry Sub-Category": lead.get("industry_sub"),
        "Email": lead.get("email"),
        "Sendable": lead.get("sendable"),
        "Verification Status": lead.get("verification_status"),      # MV verdict: ok / catch_all / invalid / …
        "Verification Quality": lead.get("verification_quality"),    # good / risky / bad — WHY a lead isn't sendable
        "Email Source": lead.get("email_source"),
        "Person Linkedin Url": _clean_url(lead.get("linkedin_url")),
        "Company Linkedin Url": _clean_url(lead.get("company_linkedin_url")),
        "Company Description": lead.get("description"),
        "Company Keywords": lead.get("company_keywords"),
        "Physical Stores": lead.get("physical_stores"),
        "B2B/B2C": lead.get("b2b_b2c"),
        "ICP Prompt": lead.get("icp_prompt"),
        "Icebreaker": lead.get("icebreaker"),
        "Icebreaker Temp": lead.get("icebreaker"),
        "Social Proof": lead.get("social_proof"),
        "Phone Number": lead.get("phone"),
        "Time in Role": lead.get("time_in_role"),
        "Department": lead.get("job_function"),
        "Used In": lead.get("used_in"),                              # prior campaign(s) this lead was exported in

        "_tab_route": lead.get("_tab_route"),
        "_website_source": lead.get("website_source"),
        "_icp_overall_pass": "TRUE" if lead.get("_passed") else "FALSE",
        "Blitz Email Status": lead.get("blitz_email_status"),
    }
    m.update(_email_audit_cols(lead))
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

    def __init__(self, run_id: str, spreadsheet_id: str = "", title: str = "", resume: bool = False):
        import gspread  # local import so CSV path needs no google deps
        from google.oauth2.service_account import Credentials

        scopes = ["https://www.googleapis.com/auth/spreadsheets",
                  "https://www.googleapis.com/auth/drive"]
        info = _google_creds_info()          # supports a file path OR inline JSON (Doppler-friendly)
        creds = Credentials.from_service_account_info(info, scopes=scopes)
        self.gc = gspread.authorize(creds)
        if spreadsheet_id:
            self.sh = self.gc.open_by_key(spreadsheet_id)
            if not resume:              # fresh run wipes the previous run; a RESUME keeps rows already delivered
                self._reset_run_tabs()
                # Rename the sheet so downloads from Google Sheets aren't all called "ICP Prospector
                # Output" (Brent). A campaign name stands ON ITS OWN (no "ICP Prospector —" prefix); with
                # no campaign name we fall back to an identifiable default. No Drive quota needed to rename.
                new_title = title.strip() if title and title.strip() else f"ICP Prospector — {run_id}"
                try:
                    self.sh.update_title(new_title[:100])
                except Exception:  # noqa: BLE001 — non-fatal (permissions / API blip)
                    pass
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
                _gs_retry(self.sh.worksheet(name).clear)
            except Exception:  # noqa: BLE001 — tab may not exist yet
                pass

    def _tab(self, name: str, header: list[str]):
        from gspread.exceptions import WorksheetNotFound
        try:
            ws = _gs_retry(self.sh.worksheet, name)
        except WorksheetNotFound:
            # Only create when the tab genuinely doesn't exist. A transient API error on worksheet()
            # must NOT fall through to add_worksheet (that would 400 with "already exists" and kill the
            # run). If a create races (tab appeared meanwhile), recover by re-fetching it.
            try:
                ws = _gs_retry(self.sh.add_worksheet, title=name, rows=1000, cols=max(26, len(header)))
            except Exception:  # noqa: BLE001 — "already exists" / concurrent create -> fetch the existing tab
                ws = _gs_retry(self.sh.worksheet, name)
        existing = _gs_retry(ws.row_values, 1)
        if existing != header:                       # header-seed (avoid 26-col default)
            _gs_retry(ws.update, [header], "A1")
            _gs_retry(ws.freeze, rows=1)
        return ws

    def write_tab(self, tab: str, rows: list[dict]) -> None:
        ws = self._tab(tab, CANONICAL_HEADER)
        if rows:
            values = [[r.get(h, "") for h in CANONICAL_HEADER] for r in rows]
            _gs_retry(ws.append_rows, values, value_input_option="RAW")

    def write_run_status(self, summary: dict) -> None:
        ws = self._tab("Run_Status", ["Key", "Value"])
        _gs_retry(ws.clear)                            # rewrite so a resumed run doesn't stack blocks
        _gs_retry(ws.update, [["Key", "Value"]], "A1")
        _gs_retry(ws.append_rows, [[k, json.dumps(v) if isinstance(v, (dict, list)) else str(v)]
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
    s = get_effective_settings()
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


def make_output(run_id: str, spreadsheet_id: str = "", title: str = "", resume: bool = False):
    """Google Sheets if a real service-account credential is configured, else local .xlsx fallback."""
    if _google_creds_info() is not None:
        return GoogleSheetsOutput(run_id, spreadsheet_id or get_effective_settings().google_sheet_id, title, resume=resume)
    return LocalXlsxOutput(run_id)
