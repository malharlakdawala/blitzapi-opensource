"""Saved ICP preset endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import presets
from ..models import SearchFilter

router = APIRouter(prefix="/api/presets", tags=["presets"])


@router.get("")
async def list_all() -> dict:
    return {"presets": presets.list_presets()}


# Name is a QUERY param, not a path segment: a preset named "Client A / CMOs" or "B2B/B2C" has a
# slash that breaks path routing (the server 404s on %2F). Query params carry any character safely.
@router.get("/one")
async def get_one(name: str) -> SearchFilter:
    f = presets.get_preset(name)
    if f is None:
        raise HTTPException(404, "preset not found")
    return f


@router.put("")
async def save(name: str, filters: SearchFilter) -> dict:
    presets.save_preset(name, filters)
    return {"saved": name}


@router.delete("")
async def delete(name: str) -> dict:
    if not presets.delete_preset(name):
        raise HTTPException(404, "preset not found")
    return {"deleted": name}
