"""Global suppression (DNC) list endpoint."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import suppression

router = APIRouter(prefix="/api/suppression", tags=["suppression"])


class DncIn(BaseModel):
    entries: list[str]   # emails and/or domains; comma/newline/semicolon separated allowed


@router.get("")
async def get_suppression() -> dict:
    return suppression.get_dnc()


@router.post("")
async def add_suppression(body: DncIn) -> dict:
    return suppression.add_dnc(body.entries)


@router.delete("")
async def clear_suppression() -> dict:
    return suppression.clear_dnc()
