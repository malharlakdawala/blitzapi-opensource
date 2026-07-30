"""Enum/option lists for the UI + natural-language ICP parsing."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import blocklist as bl
from ..industries import valid_industries
from ..llm import LLMClient, LLMUnavailable
from ..sheets import _google_creds_info
from ..models import (COMPANY_TYPES, CONTINENTS, COUNTRIES, EMPLOYEE_RANGES, FUNDING_TYPES,
                      JOB_FUNCTIONS, JOB_LEVELS, SALES_REGIONS, SearchFilter)

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/enums")
async def enums() -> dict:
    """All option lists the frontend needs to build multi-selects."""
    return {
        "industries": list(valid_industries()),          # 530 canonical Blitz values
        "job_levels": JOB_LEVELS,
        "job_functions": JOB_FUNCTIONS,
        "employee_ranges": EMPLOYEE_RANGES,
        "company_types": COMPANY_TYPES,
        "continents": CONTINENTS,
        "sales_regions": SALES_REGIONS,
        "funding_types": FUNDING_TYPES,
        "countries": [{"code": c, "name": n} for c, n in COUNTRIES],
    }


@router.get("/blocklists")
async def blocklists(sheet: str = "") -> dict:
    """Client blocklist tabs. With no `sheet`, lists tabs of the shared Sales Boutique sheet;
    pass a Sheets URL/id to list that sheet's tabs (for the client DNC connect picker).
    `configured` is False until the Google service account is set up + the sheet is shared with it."""
    import asyncio
    configured = _google_creds_info() is not None
    if not configured:
        return {"configured": False, "tabs": []}
    sheet_id = bl.extract_sheet_id(sheet)
    tabs = await asyncio.to_thread(bl.list_tabs, sheet_id)
    return {"configured": True, "tabs": tabs}


@router.post("/blocklists/preview")
async def blocklists_preview(body: dict) -> dict:
    """Load the blocked domains for the selected tabs and report how many + a small sample.
    Lets the UI (and QA) confirm a blocklist actually loads before a pull relies on it."""
    tabs = body.get("tabs") or []
    domains = bl.load_blocked_domains(tabs)
    return {"tabs": tabs, "count": len(domains), "sample": sorted(domains)[:15]}


class ParseIn(BaseModel):
    text: str


_PARSE_SYS = "You convert a plain-English B2B prospecting brief into a strict JSON filter. Reply ONLY with JSON."


def _parse_user(text: str) -> str:
    return (
        "Convert this ICP description to JSON. Use ISO-2 country codes. Employee ranges must be from "
        '["1-10","11-50","51-200","201-500","501-1000","1001-5000","5001-10000","10001+"]. '
        "Job levels from [C-Team,VP,Director,Manager,Staff,Other]. Expand region words "
        "(DACH=DE,AT,CH; Benelux=BE,NL,LU; Nordics=SE,NO,DK,FI,IS).\n"
        f"BRIEF: {text}\n\n"
        'Return {"titles":[],"titles_exclude":[],"job_levels":[],"industries":[],"countries":[],'
        '"employee_ranges":[],"keywords":[]} — only fields you can infer, others empty.'
    )


@router.post("/parse")
async def parse(body: ParseIn) -> SearchFilter:
    """Natural-language ICP -> structured SearchFilter (best-effort; empty on LLM failure)."""
    try:
        p = await LLMClient().chat_json(_PARSE_SYS, _parse_user(body.text))
    except LLMUnavailable:
        return SearchFilter()

    def lst(k):
        v = p.get(k)
        return [str(x) for x in v] if isinstance(v, list) else []

    return SearchFilter(
        person={
            "titles": lst("titles"), "titles_exclude": lst("titles_exclude"),
            "job_levels": [x for x in lst("job_levels") if x in JOB_LEVELS],
            "countries": [x.upper() for x in lst("countries") if len(x) == 2],
        },
        company={
            "industries": lst("industries"),
            "employee_ranges": [x for x in lst("employee_ranges") if x in EMPLOYEE_RANGES],
            "keywords": lst("keywords"),
        },
    )
