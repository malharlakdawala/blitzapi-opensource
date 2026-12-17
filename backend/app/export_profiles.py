"""CRM-ready export column-mapping presets (Instantly / Smartlead / HubSpot / Salesforce-style CSV imports).

Rows reaching these mappers come from two different naming conventions depending on the call site:
canonical-header names ("First Name", "Company Name", ...) from the per-run workbook / job leads
(`sheets.CANONICAL_HEADER`), or the raw Blitz-field names ("first_name", "company", ...) from the
in-app Companies/Staff/Waterfall/People-preview tables. Each target column lists its source keys in
priority order so one profile works against rows from either convention.
"""
from __future__ import annotations

PROFILES: dict[str, dict[str, list[str]]] = {
    "instantly": {
        "email": ["Email", "email"],
        "first_name": ["First Name", "first_name"],
        "last_name": ["Last Name", "last_name"],
        "company_name": ["Company Name", "company_clean", "company"],
        "website": ["Website", "website", "company_domain"],
        "phone": ["Phone Number", "phone"],
        "title": ["Title", "title"],
        "city": ["Person City", "city"],
        "country": ["Person Country", "country"],
        "linkedin_url": ["Person Linkedin Url", "linkedin_url"],
    },
    "smartlead": {
        "first_name": ["First Name", "first_name"],
        "last_name": ["Last Name", "last_name"],
        "email": ["Email", "email"],
        "company_name": ["Company Name", "company_clean", "company"],
        "website": ["Website", "website", "company_domain"],
        "location": ["Location", "location", "city"],
        "title": ["Title", "title"],
        "phone_number": ["Phone Number", "phone"],
        "linkedin_profile": ["Person Linkedin Url", "linkedin_url"],
    },
    "hubspot": {
        "First Name": ["First Name", "first_name"],
        "Last Name": ["Last Name", "last_name"],
        "Email": ["Email", "email"],
        "Company Name": ["Company Name", "company_clean", "company"],
        "Job Title": ["Title", "title"],
        "Phone Number": ["Phone Number", "phone"],
        "Website URL": ["Website", "website", "company_domain"],
        "City": ["Person City", "city"],
        "Country/Region": ["Person Country", "country"],
        "LinkedIn": ["Person Linkedin Url", "linkedin_url"],
    },
    "salesforce": {
        "First Name": ["First Name", "first_name"],
        "Last Name": ["Last Name", "last_name"],
        "Company": ["Company Name", "company_clean", "company"],
        "Email": ["Email", "email"],
        "Phone": ["Phone Number", "phone"],
        "Title": ["Title", "title"],
        "Website": ["Website", "website", "company_domain"],
        "City": ["Person City", "city"],
        "Country": ["Person Country", "country"],
    },
}

LABELS = {"instantly": "Instantly", "smartlead": "Smartlead", "hubspot": "HubSpot", "salesforce": "Salesforce"}


def profile_names() -> list[str]:
    return list(PROFILES.keys())


def remap_rows(rows: list[dict], profile: str) -> tuple[list[str], list[dict]]:
    """Return (columns, rows) remapped to `profile`'s target column names/order.

    Raises KeyError if `profile` isn't registered — callers translate that into an HTTP 400.
    """
    mapping = PROFILES[profile]
    cols = list(mapping.keys())
    out = []
    for r in rows:
        remapped = {}
        for target, sources in mapping.items():
            value = ""
            for src in sources:
                v = r.get(src)
                if v not in (None, ""):
                    value = v
                    break
            remapped[target] = value
        out.append(remapped)
    return cols, out
