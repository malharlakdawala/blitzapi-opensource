"""Search / TAM-count endpoints (the Apollo 'check audience then pull' loop)."""
from __future__ import annotations

from fastapi import APIRouter

from ..blitz import BlitzClient
from ..icp import score
from ..industries import resolve as resolve_industries
from ..models import CountResult, SearchFilter
from ..tenure import tenure_days, time_in_role_label

router = APIRouter(prefix="/api", tags=["search"])


def _lead_view(r: dict) -> dict:
    exps = r.get("experiences") or [{}]
    exp0 = exps[0] or {}
    start = exp0.get("start_date") or exp0.get("job_start_date") or r.get("job_start_date")
    tdays = tenure_days(start)
    return {
        "full_name": r.get("full_name") or f"{r.get('first_name','')} {r.get('last_name','')}".strip(),
        "first_name": r.get("first_name"),
        "last_name": r.get("last_name"),
        "title": exp0.get("job_title") or r.get("headline"),
        "company": exp0.get("company_name"),
        "company_domain": exp0.get("company_domain"),
        "company_linkedin_url": exp0.get("company_linkedin_url"),
        "linkedin_url": r.get("linkedin_url"),
        "country": (r.get("location") or {}).get("country_code"),
        "city": (r.get("location") or {}).get("city"),
        "headline": r.get("headline"),
        "profile_picture_url": r.get("profile_picture_url") or r.get("profile_pic_url"),
        "connections": r.get("connections") or r.get("connections_count"),
        "job_start_date": start,
        "time_in_role": time_in_role_label(tdays),
        "tenure_status": "unknown" if tdays is None else "known",
    }


@router.post("/industries/validate")
async def validate_industries(values: list[str]) -> dict:
    """Live check: which industry values map to Blitz's enum vs would be dropped. Uses the SAME
    resolve() as the search body, so aliases (e.g. 'saas'->'Software Development') don't false-warn."""
    matched, unmatched = resolve_industries(values)
    return {"matched": matched, "unmatched": unmatched}


@router.post("/count", response_model=CountResult)
async def count(filters: SearchFilter) -> CountResult:
    """TAM check — total audience size + a small ICP-scored preview sample."""
    async with BlitzClient() as blitz:
        total = await blitz.count_people(filters)
        resp = await blitz.search_people(filters, max_results=10)
    sample = []
    for r in (resp.get("results") or [])[:10]:
        v = _lead_view(r)
        res = score(lead_title=v["title"] or "", lead_country=v["country"], filters=filters)
        sample.append({**v, "icp_check": res.check_cell, "icp_status": res.status.value})
    # Report which industry values actually mapped to Blitz's enum vs were dropped, so a mistyped/
    # unknown industry is visible instead of silently voiding the filter (and inflating the count).
    inc_m, inc_u = resolve_industries(filters.company.industries)
    exc_m, exc_u = resolve_industries(filters.company.industries_exclude)
    return CountResult(total_results=total, sample=sample,
                       industries_matched=inc_m + exc_m,
                       industries_unmatched=inc_u + exc_u)


@router.post("/search")
async def search(filters: SearchFilter, limit: int = 25) -> dict:
    """One page of live results (preview), ICP-scored. Bulk pulls go through /api/jobs."""
    collected: list[dict] = []
    cursor = None
    total_results = 0
    async with BlitzClient() as blitz:
        while len(collected) < limit:
            resp = await blitz.search_people(filters, max_results=50, cursor=cursor)
            if not total_results:
                total_results = int(resp.get("total_results") or 0)   # full matching count, same as Brent
            rows = resp.get("results") or []
            for r in rows:
                v = _lead_view(r)
                res = score(lead_title=v["title"] or "", lead_country=v["country"], filters=filters)
                collected.append({**v, "icp_check": res.check_cell, "icp_status": res.status.value})
                if len(collected) >= limit:
                    break
            cursor = resp.get("cursor")
            if not cursor or not rows:
                break
    passed = sum(1 for c in collected if c["icp_status"] == "passed")
    return {"count": len(collected), "total_results": total_results, "icp_passed": passed, "leads": collected}
