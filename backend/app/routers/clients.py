"""Client + DNC (blocklist) endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import clients

router = APIRouter(prefix="/api/clients", tags=["clients"])


class NameIn(BaseModel):
    name: str


class DncIn(BaseModel):
    entries: list[str]   # emails and/or domains; comma/newline/semicolon separated allowed


@router.get("")
async def list_all() -> dict:
    return {"clients": clients.list_clients()}


@router.post("")
async def create(body: NameIn) -> dict:
    return clients.create_client(body.name)


@router.delete("/{client}")
async def delete(client: str) -> dict:
    return clients.delete_client(client)


@router.get("/{client}/dnc")
async def get_dnc(client: str) -> dict:
    return clients.get_dnc(client)


@router.post("/{client}/dnc")
async def add_dnc(client: str, body: DncIn) -> dict:
    return clients.add_dnc(client, body.entries)


@router.delete("/{client}/dnc")
async def clear_dnc(client: str) -> dict:
    return clients.clear_dnc(client)
