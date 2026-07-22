"""Impact estimators — sample up to 50 real matches, project onto the TAM count.

Reuses `count_people`, `currentrole.title_match_label`, and `tenure.tenure_days` — no engine changes.
"""
from __future__ import annotations

from fastapi import APIRouter

from ..blitz import BlitzClient
from ..currentrole import title_match_label
from ..models import SearchFilter
from ..tenure import tenure_days

router = APIRouter(prefix="/api", tags=["estimate"])


async def _sample(blitz, filters: SearchFilter, n: int = 50) -> list[dict]:
    rows: list[dict] = []
    cursor = None
    while len(rows) < n:
        resp = await blitz.search_people(filters, max_results=min(50, n - len(rows)), cursor=cursor)
        page = resp.get("results") or []
        rows.extend(page)
        cursor = resp.get("cursor")
        if not cursor or not page:
            break
    return rows[:n]


@router.post("/estimate/title-match")
async def estimate_title_match(filters: SearchFilter) -> dict:
    """% of matches that hold the title NOW vs in a past role (current-role check), extrapolated."""
    targets = filters.person.titles
    async with BlitzClient() as blitz:
        total = await blitz.count_people(filters)
        rows = await _sample(blitz, filters, 50)
    now = past = 0
    for r in rows:
        exp0 = (r.get("experiences") or [{}])[0] or {}
        title = exp0.get("job_title") or r.get("headline") or ""
        label = title_match_label(targets, title, r.get("headline", ""), filters.person.include_headline)
        if label == "current":
            now += 1
        elif label == "past":
            past += 1
    sampled = len(rows)
    pct_now = round(100 * now / sampled) if sampled else 0
    return {"sampled": sampled, "now": now, "past": past, "pct_now": pct_now,
            "total_results": total, "extrapolated_now": round(total * now / sampled) if sampled else 0}


@router.post("/estimate/tenure")
async def estimate_tenure(filters: SearchFilter, tenure_max_days: int = 365) -> dict:
    """% of matches new in role (within N days) vs too-long vs unknown-start, extrapolated."""
    async with BlitzClient() as blitz:
        total = await blitz.count_people(filters)
        rows = await _sample(blitz, filters, 50)
    new = too_long = unknown = 0
    for r in rows:
        exp0 = (r.get("experiences") or [{}])[0] or {}
        d = tenure_days(exp0.get("start_date") or exp0.get("job_start_date") or r.get("job_start_date"))
        if d is None:
            unknown += 1
        elif d <= tenure_max_days:
            new += 1
        else:
            too_long += 1
    sampled = len(rows)
    pct_new = round(100 * new / sampled) if sampled else 0
    return {"sampled": sampled, "new": new, "too_long": too_long, "unknown": unknown, "pct_new": pct_new,
            "total_results": total, "extrapolated_new": round(total * new / sampled) if sampled else 0}
