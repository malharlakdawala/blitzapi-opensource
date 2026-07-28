"""Domain upload -> LinkedIn company URL resolution (for 'search within these domains').

Primary path is Blitz domain-to-linkedin; a name-search fallback recovers ccTLD domains
(e.g. `.co.uk`) that Blitz's domain endpoint silently misses. See app/resolver.py.
"""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter
from pydantic import BaseModel

from ..blitz import BlitzClient
from ..enrich import normalize_domain
from ..resolver import DOMAIN_RESOLVER_VERSION, resolve_one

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

    # Cache: a re-run of the same domain list returns instantly instead of re-hitting Blitz (5 rps).
    # Batch read/write via a thread so the event loop stays free (never per-domain sync DB on the loop).
    from .. import db
    try:
        cached = await asyncio.to_thread(db.domain_cache_get_many, tokens, DOMAIN_RESOLVER_VERSION)
    except Exception:  # noqa: BLE001 — cache is best-effort; degrade to a live resolve
        cached = {}
    to_fetch = [d for d in tokens if d not in cached]

    fresh: list[dict] = []
    if to_fetch:
        async with BlitzClient() as blitz:
            fresh = await asyncio.gather(*(resolve_one(blitz, d) for d in to_fetch))
        try:
            await asyncio.to_thread(db.domain_cache_put_many, [(r["domain"], r) for r in fresh], DOMAIN_RESOLVER_VERSION)
        except Exception:  # noqa: BLE001
            pass

    # Reassemble in the original paste order: cached hits + freshly resolved.
    fresh_by_domain = {r["domain"]: r for r in fresh}
    results = [cached.get(d) or fresh_by_domain.get(d) or {"domain": d, "company_linkedin_url": None, "company_name": None, "method": None}
               for d in tokens]

    resolved_urls: list[str] = []    # confident, auto-usable
    matches: list[dict] = []
    suggestions: list[dict] = []     # likely brand match, needs user confirmation
    unresolved: list[str] = []
    via_domain = via_name = 0
    for r in results:
        method = r.get("method")
        if method in ("domain-to-linkedin", "name-search"):
            resolved_urls.append(r["company_linkedin_url"])
            matches.append({"domain": r["domain"], "company_linkedin_url": r["company_linkedin_url"],
                            "company_name": r.get("company_name"), "method": method})
            if method == "domain-to-linkedin":
                via_domain += 1
            else:
                via_name += 1
        elif method == "suggestion":
            suggestions.append({"domain": r["domain"], "company_linkedin_url": r["company_linkedin_url"],
                                "company_name": r.get("company_name"), "website": r.get("website"),
                                "industry": r.get("industry"), "size": r.get("size"),
                                "employees": r.get("employees"),
                                "hq_city": r.get("hq_city"), "hq_country": r.get("hq_country")})
        else:
            unresolved.append(r["domain"])

    return {
        "matched": len(resolved_urls), "total": len(tokens),
        "company_linkedin_urls": resolved_urls,
        "matches": matches,
        "suggestions": suggestions,
        "unresolved": unresolved,
        "by_method": {"domain_to_linkedin": via_domain, "name_search": via_name},
    }
