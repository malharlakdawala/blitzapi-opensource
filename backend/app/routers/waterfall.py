"""Waterfall ICP — Blitz waterfall-icp-keyword. One tiered-cascade call per target company."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter

from ..blitz import BlitzClient
from ..models import WaterfallQuery

router = APIRouter(prefix="/api", tags=["waterfall"])


def _wf_view(c: dict) -> dict:
    exps = c.get("experiences") or [{}]
    exp0 = exps[0] or {}
    loc = c.get("location") or {}
    return {
        "full_name": c.get("full_name") or f"{c.get('first_name','')} {c.get('last_name','')}".strip(),
        "first_name": c.get("first_name"),
        "last_name": c.get("last_name"),
        "title": exp0.get("job_title") or c.get("headline"),
        "company": exp0.get("company_name"),
        "icp_tier": c.get("icp") or c.get("icp_tier") or c.get("tier"),
        "ranking": c.get("ranking") or c.get("rank"),
        "country": loc.get("country_code"),
        "linkedin_url": c.get("linkedin_url"),
        "company_linkedin_url": exp0.get("company_linkedin_url"),
    }


@router.post("/search/waterfall-icp")
async def waterfall_icp(q: WaterfallQuery) -> dict:
    """For each target company URL, run the ordered title cascade and return best-fit contacts."""
    cascade = [s.model_dump() for s in q.cascade]
    urls = [u.strip() for u in q.company_linkedin_urls if u.strip()]
    if not urls or not cascade:
        return {"count": 0, "results": [], "per_company": [], "error": "Need company URLs + a cascade."}
    sem = asyncio.Semaphore(5)                      # limiter is the real throttle; keeps memory flat

    async with BlitzClient() as blitz:
        async def one(url: str) -> dict:
            async with sem:
                try:
                    r = await blitz.waterfall_icp(company_linkedin_url=url, cascade=cascade,
                                                  max_results=q.max_results)
                    rows = r.get("results") or r.get("contacts") or []
                    if isinstance(rows, dict):
                        rows = [rows]
                    return {"company_linkedin_url": url, "results": rows}
                except Exception as e:  # noqa: BLE001
                    return {"company_linkedin_url": url, "results": [], "error": str(e)[:200]}
        per_company = await asyncio.gather(*[one(u) for u in urls])

    flat: list[dict] = []
    for pc in per_company:
        for c in pc.get("results", []):
            flat.append({**_wf_view(c), "target_company_url": pc["company_linkedin_url"]})
    return {"count": len(flat), "results": flat, "per_company": per_company}
