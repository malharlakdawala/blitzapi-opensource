"""Company Staff — Blitz employee-finder. PAGE-based pagination (page/total_pages), NOT cursor."""
from __future__ import annotations

from fastapi import APIRouter

from ..blitz import BlitzClient
from ..models import EmployeeFinderQuery

router = APIRouter(prefix="/api", tags=["staff"])


def _person_view(r: dict) -> dict:
    exps = r.get("experiences") or [{}]
    exp0 = exps[0] or {}
    loc = r.get("location") or {}
    return {
        "full_name": r.get("full_name") or f"{r.get('first_name','')} {r.get('last_name','')}".strip(),
        "first_name": r.get("first_name"),
        "last_name": r.get("last_name"),
        "title": exp0.get("job_title") or r.get("headline"),
        "company": exp0.get("company_name"),
        "job_level": r.get("job_level"),
        "job_function": r.get("job_function"),
        "country": loc.get("country_code"),
        "city": loc.get("city"),
        "linkedin_url": r.get("linkedin_url"),
        "company_linkedin_url": exp0.get("company_linkedin_url"),
        "headline": r.get("headline"),
    }


@router.post("/search/employee-finder")
async def employee_finder(q: EmployeeFinderQuery) -> dict:
    """Staff at a company. Accepts a company LinkedIn URL OR a domain (resolved server-side)."""
    url = q.company_linkedin_url.strip()
    async with BlitzClient() as blitz:
        if not url and q.domain.strip():
            try:
                r = await blitz.domain_to_linkedin(q.domain.strip())
                url = (r.get("company_linkedin_url")
                       or (r.get("results") or [{}])[0].get("company_linkedin_url", ""))
            except Exception:  # noqa: BLE001
                url = ""
        if not url:
            return {"results": [], "page": q.page, "total_pages": 0, "total_results": 0,
                    "error": "Provide a company LinkedIn URL (or a resolvable domain)."}
        resp = await blitz.employee_finder(
            company_linkedin_url=url, job_level=q.job_levels or None, job_function=q.job_functions or None,
            country_code=q.countries or None, sales_region=q.sales_regions or None,
            min_connections_count=q.min_connections, max_results=q.max_results, page=q.page)
    results = [_person_view(x) for x in (resp.get("results") or [])]
    return {"results": results, "company_linkedin_url": url, "page": q.page,
            "total_pages": resp.get("total_pages"), "total_results": resp.get("total_results")}
