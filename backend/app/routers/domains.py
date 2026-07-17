"""Domain upload -> LinkedIn company URL resolution (for 'search within these domains')."""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter
from pydantic import BaseModel

from ..blitz import BlitzClient
from ..enrich import normalize_domain

router = APIRouter(prefix="/api/domains", tags=["domains"])


class DomainsIn(BaseModel):
    domains: list[str]     # raw pasted domains/URLs (comma/newline/semicolon separated allowed)


@router.post("/resolve")
async def resolve(body: DomainsIn) -> dict:
    tokens: list[str] = []
    for raw in body.domains:
        for tok in re.split(r"[,\n;\s]+", raw or ""):
            d = normalize_domain(tok)
            if d and "." in d:
                tokens.append(d)
    tokens = list(dict.fromkeys(tokens))  # dedupe, keep order

    resolved: list[str] = []
    unresolved: list[str] = []
    async with BlitzClient() as blitz:
        async def one(d: str):
            try:
                r = await blitz.domain_to_linkedin(d)
                if r.get("found") and r.get("company_linkedin_url"):
                    resolved.append(r["company_linkedin_url"])
                else:
                    unresolved.append(d)
            except Exception:  # noqa: BLE001
                unresolved.append(d)
        await asyncio.gather(*(one(d) for d in tokens))

    return {
        "matched": len(resolved), "total": len(tokens),
        "company_linkedin_urls": resolved, "unresolved": unresolved,
    }
