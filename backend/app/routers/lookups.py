"""Lookups — thin proxy over Blitz /v2/enrichment/* one-off tools."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..blitz import BlitzClient, BlitzError
from ..models import LOOKUP_KINDS, LookupRequest

router = APIRouter(prefix="/api", tags=["lookups"])


@router.get("/lookups")
async def list_lookups() -> dict:
    """The available tools + their required param keys (drives the UI form)."""
    return {"kinds": [{"kind": k, "params": v} for k, v in LOOKUP_KINDS.items()]}


@router.post("/lookups/{kind}")
async def run_lookup(kind: str, req: LookupRequest) -> dict:
    if kind not in LOOKUP_KINDS:
        raise HTTPException(400, f"unknown lookup '{kind}'")
    missing = [p for p in LOOKUP_KINDS[kind] if not req.params.get(p)]
    if missing:
        raise HTTPException(422, f"missing required param(s): {', '.join(missing)}")
    async with BlitzClient() as blitz:
        try:
            data = await blitz.enrichment(kind, req.params)
        except BlitzError as e:                       # surface 422 (no package) etc. verbatim
            raise HTTPException(e.status or 502, str(e))
    return {"kind": kind, "result": data}
