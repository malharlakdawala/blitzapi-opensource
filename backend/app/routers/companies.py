"""Companies search / count — firmographic Blitz `search/companies`.

Filters MUST nest under `company` (handled by BlitzClient.search_companies_filtered via
_build_company_filter) — top-level firmographics are silently ignored by Blitz.
"""
from __future__ import annotations

from fastapi import APIRouter

from ..blitz import BlitzClient
from ..industries import resolve as resolve_industries
from ..models import CompanyCountResult, SearchFilter

router = APIRouter(prefix="/api", tags=["companies"])


def _company_view(r: dict) -> dict:
    loc = r.get("hq") or r.get("headquarters") or {}
    return {
        "name": r.get("name") or r.get("company_name"),
        "domain": r.get("domain") or r.get("company_domain") or r.get("website"),
        "website": r.get("website"),
        "industry": r.get("industry"),
        "size": r.get("size"),                                    # the size-range bracket the filter matches (e.g. "51-200")
        "employees": r.get("employees_on_linkedin") or r.get("employee_count"),  # actual LinkedIn headcount (can differ from the bracket)
        "type": r.get("type") or r.get("company_type"),
        "founded_year": r.get("founded_year"),
        "followers": r.get("followers") or r.get("linkedin_followers"),
        "hq_city": loc.get("city"),
        "hq_country": loc.get("country_code") or loc.get("country"),
        "linkedin_url": r.get("linkedin_url") or r.get("company_linkedin_url"),
        "description": r.get("about") or r.get("description"),
    }


@router.post("/count/companies", response_model=CompanyCountResult)
async def count_companies(filters: SearchFilter) -> CompanyCountResult:
    """Company TAM + a 10-company sample; reports industry match/unmatch like /api/count."""
    async with BlitzClient() as blitz:
        total = await blitz.count_companies(filters)
        resp = await blitz.search_companies_filtered(filters, max_results=10)
    sample = [_company_view(r) for r in (resp.get("results") or [])[:10]]
    inc_m, inc_u = resolve_industries(filters.company.industries)
    exc_m, exc_u = resolve_industries(filters.company.industries_exclude)
    return CompanyCountResult(total_results=total, sample=sample,
                              industries_matched=inc_m + exc_m, industries_unmatched=inc_u + exc_u)


@router.post("/search/companies")
async def search_companies(filters: SearchFilter, limit: int = 25) -> dict:
    """One page of companies (cursor-paginated), up to `limit`."""
    collected: list[dict] = []
    cursor = None
    async with BlitzClient() as blitz:
        while len(collected) < limit:
            resp = await blitz.search_companies_filtered(filters, max_results=50, cursor=cursor)
            rows = resp.get("results") or []
            for r in rows:
                collected.append(_company_view(r))
                if len(collected) >= limit:
                    break
            cursor = resp.get("cursor")
            if not cursor or not rows:
                break
    return {"count": len(collected), "companies": collected}
