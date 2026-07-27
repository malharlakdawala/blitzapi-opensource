"""Canonical filter schema (Apollo-style, mirrors Blitz wire format) + run/preset DTOs.

Field naming follows Blitz's request shape closely so the body builder in `blitz.py` is a thin,
auditable transform. Enums are ported from Brent's `data.js` (the values Blitz accepts).
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

# ----------------------------------------------------------------- enums (Blitz-accepted values)
JOB_LEVELS = ["C-Team", "VP", "Director", "Manager", "Staff", "Other"]

JOB_FUNCTIONS = [
    "Advertising & Marketing", "Art, Culture and Creative Professionals", "Construction",
    "Customer/Client Service", "Education", "Engineering", "Finance & Accounting",
    "General Business & Management", "Healthcare & Human Services", "Human Resources",
    "Information Technology", "Legal", "Manufacturing & Production", "Operations", "Other",
    "Public Administration & Safety", "Purchasing", "Research & Development",
    "Sales & Business Development", "Science", "Supply Chain & Logistics", "Writing/Editing",
]

EMPLOYEE_RANGES = ["1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+"]

COMPANY_TYPES = [
    "Educational", "Educational Institution", "Government Agency", "Nonprofit", "Partnership",
    "Privately Held", "Public Company", "Self-Employed", "Self-Owned", "Sole Proprietorship",
]

CONTINENTS = ["Africa", "Antarctica", "Asia", "Europe", "North America", "Oceania", "South America"]

SALES_REGIONS = ["NORAM", "LATAM", "EMEA", "APAC"]

FUNDING_TYPES = [
    "Pre seed", "Seed", "Series A", "Series B", "Series C", "Series D", "Series E-J",
    "Angel", "Grant", "Private equity", "Debt financing", "Convertible note", "Corporate round",
    "Post IPO equity", "Post IPO debt", "Post IPO secondary", "Product crowdfunding",
    "Equity crowdfunding", "Secondary market", "Initial coin offering", "Non equity assistance",
    "Undisclosed", "Series unknown",
]

# Full ISO 3166-1 country list (loaded from data/countries.json) as (ISO-2, display name).
def _load_countries() -> list[tuple[str, str]]:
    import json
    from pathlib import Path
    p = Path(__file__).parent / "data" / "countries.json"
    return [(c["code"], c["name"]) for c in json.loads(p.read_text(encoding="utf-8"))]


COUNTRIES = _load_countries()

# name/alias -> ISO-2 code, so a country NAME that reaches the API (stale client, LLM output, a
# pasted "United Kingdom") still resolves to a code Blitz accepts instead of erroring the whole
# count. Mirrors the frontend's resolver — belt-and-suspenders.
import re as _re
_NAME2CODE: dict[str, str] = {}
for _code, _name in COUNTRIES:
    _NAME2CODE[_name.lower()] = _code.upper()
    _NAME2CODE[_code.lower()] = _code.upper()
_NAME2CODE.update({
    "usa": "US", "u.s.": "US", "u.s.a.": "US", "u.s.a": "US", "america": "US",
    "united states of america": "US", "uk": "GB", "u.k.": "GB", "britain": "GB",
    "great britain": "GB", "england": "GB", "holland": "NL", "the netherlands": "NL",
    "uae": "AE", "united arab emirates": "AE", "south korea": "KR", "north korea": "KP",
    "czech republic": "CZ", "czechia": "CZ", "russia": "RU",
})


_VALID_CODES = {c.upper() for c, _ in COUNTRIES}         # every real ISO-2 code

def resolve_country(x: str) -> str:
    """Resolve a country name / alias / 'Name (XX)' label to its ISO-2 code. An unknown value returns
    "" (drop it) — every real code + name is in the map above, so a miss is genuine garbage; forwarding
    it (e.g. 'WAKANDA') would make Blitz reject the whole request. Callers must skip empties."""
    if not x:
        return ""
    s = str(x).strip()
    m = _re.match(r"^(.*?)\s*\(([A-Za-z]{2})\)\s*$", s)   # 'United Kingdom (GB)' -> GB
    if m:
        code = m.group(2).upper()
        return code if code in _VALID_CODES else ""
    return _NAME2CODE.get(s.lower(), "")


# ----------------------------------------------------------------- include/exclude helper
class IncludeExclude(BaseModel):
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)


class MinMax(BaseModel):
    min: Optional[int] = None
    max: Optional[int] = None


# ----------------------------------------------------------------- person / company filters
class PersonFilter(BaseModel):
    titles: list[str] = Field(default_factory=list)              # -> people.job_title.include
    titles_exclude: list[str] = Field(default_factory=list)      # -> people.job_title.exclude
    titles_exact: bool = False                                   # wrap each title in [brackets]
    include_headline: bool = False                               # people.job_title.include_linkedin_headline
    job_levels: list[str] = Field(default_factory=list)          # people.job_level
    job_functions: list[str] = Field(default_factory=list)       # people.job_function
    countries: list[str] = Field(default_factory=list)           # people.location.country_code (ISO-2)
    countries_exclude: list[str] = Field(default_factory=list)   # subtracted from the country set
    cities: list[str] = Field(default_factory=list)              # people.location.city (also post-fetch)
    sales_regions: list[str] = Field(default_factory=list)       # people.location.sales_region
    continents: list[str] = Field(default_factory=list)          # people.location.continent
    min_connections: Optional[int] = None                        # people.min_connections
    education: list[str] = Field(default_factory=list)           # people.education.include (school/degree phrases)
    education_exclude: list[str] = Field(default_factory=list)   # people.education.exclude


class CompanyFilter(BaseModel):
    employee_ranges: list[str] = Field(default_factory=list)     # company.employee_range (bucket)
    employee_count: MinMax = Field(default_factory=MinMax)       # company.employee_count {min,max}
    founded_year: MinMax = Field(default_factory=MinMax)         # company.founded_year {min,max}
    industries: list[str] = Field(default_factory=list)          # company.industry.include
    industries_exclude: list[str] = Field(default_factory=list)  # company.industry.exclude
    keywords: list[str] = Field(default_factory=list)            # company.keywords.include
    keywords_exclude: list[str] = Field(default_factory=list)    # company.keywords.exclude (live Blitz filter)
    names: list[str] = Field(default_factory=list)               # company.name.include
    names_exclude: list[str] = Field(default_factory=list)       # company.name.exclude
    types: list[str] = Field(default_factory=list)               # company.type.include
    types_exclude: list[str] = Field(default_factory=list)       # company.type.exclude
    web_traffic_tier: str = ""                                   # "" | low | medium | high -> company.web_traffic preset
    web_traffic: MinMax = Field(default_factory=MinMax)          # company.web_traffic {min,max} (explicit override)
    revenue: MinMax = Field(default_factory=MinMax)              # company.revenue {min,max}
    ad_spend: MinMax = Field(default_factory=MinMax)             # company.ad_spend {min,max}
    naics_codes: list[str] = Field(default_factory=list)         # company.naics_code.include
    naics_exclude: list[str] = Field(default_factory=list)       # company.naics_code.exclude
    sic_codes: list[str] = Field(default_factory=list)           # company.sic_code.include
    sic_exclude: list[str] = Field(default_factory=list)         # company.sic_code.exclude
    total_funding: MinMax = Field(default_factory=MinMax)        # company.total_funding {min,max}
    last_funding_year: MinMax = Field(default_factory=MinMax)    # company.last_funding_year {min,max}
    funding_types: list[str] = Field(default_factory=list)       # company.last_funding_type.include (funding stage)
    funding_types_exclude: list[str] = Field(default_factory=list)  # company.last_funding_type.exclude
    lead_investors: list[str] = Field(default_factory=list)      # company.lead_investors.include
    lead_investors_exclude: list[str] = Field(default_factory=list)  # company.lead_investors.exclude
    min_followers: Optional[int] = None                          # company.min_linkedin_followers
    linkedin_urls: list[str] = Field(default_factory=list)       # company.linkedin_url[] (<=50 -> shard)
    website_domains: list[str] = Field(default_factory=list)     # resolved to linkedin_url via domain-to-linkedin
    hq_countries: list[str] = Field(default_factory=list)        # company.hq.country_code
    hq_states: list[str] = Field(default_factory=list)           # company.hq.state.include
    hq_cities: list[str] = Field(default_factory=list)           # company.hq.city.include
    hq_sales_regions: list[str] = Field(default_factory=list)    # company.hq.sales_region
    hq_continents: list[str] = Field(default_factory=list)       # company.hq.continent


class SearchFilter(BaseModel):
    """The canonical filter object (a.k.a. icp_state)."""
    person: PersonFilter = Field(default_factory=PersonFilter)
    company: CompanyFilter = Field(default_factory=CompanyFilter)
    only_current_role: bool = True                               # anti-stale-data enforcement
    # post-fetch-only extras (do NOT move the Blitz count)
    emp_min: Optional[int] = None
    emp_max: Optional[int] = None


# ----------------------------------------------------------------- run / job config
class RunConfig(BaseModel):
    filters: SearchFilter
    goal: int = Field(default=100, ge=1, le=50000)               # target leads
    oversample: int = 5                                          # fetch goal*oversample (form used 5x)
    campaign_name: str = ""
    user_email: str = ""                                         # results-delivered-to
    client: str = ""                                             # for DNC + used-lead memory
    skip_used: bool = False                                      # skip vs tag previously-used leads
    reveal_emails: bool = True                                   # gate Blitz email enrich (credits)
    enrich_phones: bool = False                                  # Blitz phone enrich (US-only, ~5 credits); may 422 if no package
    enrich_company: bool = True
    enrich_colleagues: bool = True
    recover_emails: bool = True                                 # synthesize+verify first.last@domain for no-email passers
    enforce_tenure: bool = False                                # "new in role" — drop/set-aside by job_start_date
    tenure_max_days: int = 365                                   # within N days = new-in-role
    exclude_associations: bool = True                           # drop associations/foundations/NGOs (Tim 2026-06-19)
    max_per_company: int = 0                                    # cap passed leads/company (0 = OFF = unlimited); opt-in only. Plan §7: no per-company cap by default — a low cap silently gutted a 5k pull to 40. Auto-off in domain mode too.
    client_blocklists: list[str] = Field(default_factory=list)   # DNC lists to apply
    sheet_id: str = ""                                           # existing sheet to write into (blank -> create)
    # optional NL brief (parsed -> filters as a pre-step); blank when structured filters are supplied
    nlp_icp: str = ""
    # classification / output enrichment (carried from the old Page-1 form; preserve verbatim)
    forcefit_industries: list[str] = Field(default_factory=list)
    social_proof_map: dict[str, str] = Field(default_factory=dict)
    social_proof_fallback: str = ""


class Preset(BaseModel):
    name: str
    filters: SearchFilter


class CountResult(BaseModel):
    total_results: int
    sample: list[dict] = Field(default_factory=list)
    # industry-filter transparency (Brent: a mistyped industry must never be silently dropped)
    industries_matched: list[str] = Field(default_factory=list)
    industries_unmatched: list[str] = Field(default_factory=list)


class CompanyCountResult(BaseModel):
    total_results: int
    sample: list[dict] = Field(default_factory=list)
    industries_matched: list[str] = Field(default_factory=list)
    industries_unmatched: list[str] = Field(default_factory=list)


# ----------------------------------------------------------------- Company Staff (employee finder)
class EmployeeFinderQuery(BaseModel):
    company_linkedin_url: str = ""
    domain: str = ""                                             # resolved to a company URL server-side if given
    job_levels: list[str] = Field(default_factory=list)
    job_functions: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    sales_regions: list[str] = Field(default_factory=list)
    min_connections: Optional[int] = None
    page: int = 1
    max_results: int = 50


# ----------------------------------------------------------------- Waterfall ICP
class CascadeStep(BaseModel):
    include_title: list[str] = Field(default_factory=list)
    exclude_title: list[str] = Field(default_factory=list)
    include_headline_search: bool = False


class WaterfallQuery(BaseModel):
    company_linkedin_urls: list[str] = Field(default_factory=list)
    cascade: list[CascadeStep] = Field(default_factory=list)
    max_results: int = 50
    enforce_current: bool = False    # verify the matched title is the person's CURRENT role (not a past one)


# ----------------------------------------------------------------- Lookups (one-off enrichment)
# kind -> required param keys (drives the UI form + server validation)
LOOKUP_KINDS: dict[str, list[str]] = {
    "email": ["person_linkedin_url"],
    "phone": ["person_linkedin_url"],
    "company": ["company_linkedin_url"],
    "domain-to-linkedin": ["domain"],
    "linkedin-to-domain": ["company_linkedin_url"],
    "email-to-person": ["email"],
    "phone-to-person": ["phone"],
    "company-distribution-by-country": ["company_linkedin_url"],
    "company-distribution-by-department": ["company_linkedin_url"],
}


class LookupRequest(BaseModel):
    params: dict = Field(default_factory=dict)
