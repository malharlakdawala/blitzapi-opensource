"""Colleague / buyer-persona enrichment.

Ported from n8n Sub-D with the hard-won rules:
  - Match colleagues by the lead's COMPANY LINKEDIN URL (bare array), NOT fuzzy company-name
    (~0.4% hit) and NOT a C-level job_level filter (crushed yield 25->1).
  - Selection (Tim's rule): prefer the SAME level as the primary; else one level DOWN in the SAME
    department; else the commercial dept (sales/marketing/operations). Keep top 1-3.
  - Exclude the primary lead and cross-lead duplicates.
  - Enrich each colleague's real email + MillionVerifier-verify; only keep verified/known-good ones.
  - Runs as a SEPARATE throttled pass (don't exhaust the Blitz budget mid-fetch).
"""
from __future__ import annotations

from typing import Optional

from .blitz import BlitzClient
from .enrich import domain_match, sendable
from .millionverifier import MillionVerifier
from .models import CompanyFilter, PersonFilter, SearchFilter

# lower index = more senior
LEVEL_ORDER = ["C-Team", "VP", "Director", "Manager", "Staff", "Other"]
COMMERCIAL = {"Sales & Business Development", "Advertising & Marketing", "Operations"}

# "Company" pages that thousands of unrelated people share — colleague search pinned to these returns
# noise (random founders at other stealth startups), so we skip colleague enrichment for them.
_PLACEHOLDER_NAMES = {
    "stealth", "stealth startup", "stealth mode", "stealth mode startup", "self-employed",
    "self employed", "freelance", "freelancer", "independent", "independent consultant",
    "unemployed", "confidential", "private", "n/a", "na", "none", "various", "retired",
}


def is_placeholder_company(name: str = "", linkedin_url: str = "") -> bool:
    n = (name or "").strip().lower()
    if n in _PLACEHOLDER_NAMES or "stealth" in n:
        return True
    slug = (linkedin_url or "").lower()
    return any(s in slug for s in ("stealth", "self-employed", "freelance"))


def _key(person: dict) -> str:
    return (person.get("linkedin_url") or person.get("email")
            or f"{person.get('first_name','')}|{person.get('last_name','')}").lower()


def _level_rank(level: Optional[str]) -> int:
    try:
        return LEVEL_ORDER.index(level)  # type: ignore[arg-type]
    except (ValueError, TypeError):
        return len(LEVEL_ORDER)


def pick_colleagues(primary: dict, candidates: list[dict], *, n: int = 3,
                    seen: Optional[set[str]] = None) -> list[dict]:
    """Pure selection — testable without any API. `candidates` are flattened person views."""
    seen = seen if seen is not None else set()
    primary_key = _key(primary)
    primary_level = primary.get("job_level")
    primary_dept = primary.get("job_function")
    p_rank = _level_rank(primary_level)

    def score(c: dict) -> tuple[int, int]:
        rank = _level_rank(c.get("job_level"))
        dept = c.get("job_function")
        # tier 0: same level; 1: one down same dept; 2: commercial dept; 3: other
        if rank == p_rank:
            tier = 0
        elif rank == p_rank + 1 and dept and dept == primary_dept:
            tier = 1
        elif dept in COMMERCIAL:
            tier = 2
        else:
            tier = 3
        return (tier, rank)

    out: list[dict] = []
    for c in sorted(candidates, key=score):
        k = _key(c)
        if not k or k == primary_key or k in seen:
            continue
        seen.add(k)
        out.append(c)
        if len(out) >= n:
            break
    return out


def _view(r: dict) -> dict:
    exps = r.get("experiences") or [{}]
    exp0 = exps[0] or {}
    return {
        "first_name": r.get("first_name"),
        "last_name": r.get("last_name"),
        "full_name": r.get("full_name"),
        "title": exp0.get("job_title") or r.get("headline"),
        "job_level": r.get("job_level") or exp0.get("job_level"),
        "job_function": r.get("job_function") or exp0.get("job_function"),
        "linkedin_url": r.get("linkedin_url"),
        "company_name": exp0.get("company_name"),
        "company_domain": exp0.get("company_domain"),
        "email": "",
    }


async def find_colleagues_for_lead(
    blitz: BlitzClient, primary_view: dict, company_linkedin_url: str, *, n: int = 3,
    seen: Optional[set[str]] = None,
) -> list[dict]:
    """Search same-company people by company LinkedIn URL, pick top N (no email yet)."""
    if not company_linkedin_url:
        return []
    if is_placeholder_company(primary_view.get("company", ""), company_linkedin_url):
        return []                       # generic "Stealth Startup"/"Self-Employed" page -> only noise
    # same company (by LinkedIn URL) AND same region as the primary, so colleagues aren't global
    country = (primary_view.get("country") or "").strip()
    f = SearchFilter(
        company=CompanyFilter(linkedin_urls=[company_linkedin_url]),
        person=PersonFilter(countries=[country] if country else []),  # no level filter — pick client-side
    )
    resp = await blitz.search_people(f, max_results=25)
    candidates = [_view(r) for r in (resp.get("results") or [])]
    return pick_colleagues(primary_view, candidates, n=n, seen=seen)


async def enrich_and_verify(blitz: BlitzClient, mv: MillionVerifier, colleagues: list[dict],
                            *, website: str = "") -> list[dict]:
    """Enrich each colleague's email + MV-verify; blank out anything not send-safe."""
    for c in colleagues:
        if not c.get("linkedin_url"):
            continue
        try:
            res = await blitz.enrich_email(c["linkedin_url"])
        except Exception:  # noqa: BLE001 — one bad colleague must not kill the pass
            continue
        if not res.get("found"):
            continue
        email = res.get("email") or ""
        dmatch = domain_match(email, c.get("company_name", ""), website or c.get("company_domain", ""))
        mv_res = await mv.verify(email)
        c["email"] = email if sendable(mv_res["result"], dmatch) else ""
    return colleagues
