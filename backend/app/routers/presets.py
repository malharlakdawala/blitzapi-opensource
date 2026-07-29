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


# Backward-compatible PATH routes so an already-loaded (cached) frontend that still calls
# /api/presets/<name> keeps working WITHOUT a refresh. Declared AFTER "/one" so that stays a
# reserved single-fetch path. (A name with a "/" still needs the query-param routes above — the
# slash breaks path routing at the server before it reaches here; that's the whole reason we added
# the query-param variants.)
@router.get("/{name}")
async def get_one_path(name: str) -> SearchFilter:
    f = presets.get_preset(name)
    if f is None:
        raise HTTPException(404, "preset not found")
    return f


@router.put("/{name}")
async def save_path(name: str, filters: SearchFilter) -> dict:
    presets.save_preset(name, filters)
    return {"saved": name}


@router.delete("/{name}")
async def delete_path(name: str) -> dict:
    if not presets.delete_preset(name):
        raise HTTPException(404, "preset not found")
    return {"deleted": name}
