"""Saved ICP preset endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import presets
from ..models import SearchFilter

router = APIRouter(prefix="/api/presets", tags=["presets"])


@router.get("")
async def list_all() -> dict:
    return {"presets": presets.list_presets()}


@router.get("/{name}")
async def get_one(name: str) -> SearchFilter:
    f = presets.get_preset(name)
    if f is None:
        raise HTTPException(404, "preset not found")
    return f


@router.put("/{name}")
async def save(name: str, filters: SearchFilter) -> dict:
    presets.save_preset(name, filters)
    return {"saved": name}


@router.delete("/{name}")
async def delete(name: str) -> dict:
    if not presets.delete_preset(name):
        raise HTTPException(404, "preset not found")
    return {"deleted": name}
