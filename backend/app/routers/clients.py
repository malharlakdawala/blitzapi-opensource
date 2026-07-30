"""Client + DNC (blocklist) endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import blocklist, clients

router = APIRouter(prefix="/api/clients", tags=["clients"])


class NameIn(BaseModel):
    name: str


class DncIn(BaseModel):
    entries: list[str]   # emails and/or domains; comma/newline/semicolon separated allowed


class BlocklistIn(BaseModel):
    sheet: str = ""      # full Google Sheets URL or bare id; blank = the global blocklist sheet
    tab: str = ""        # tab/worksheet name for this client (blank clears the connection)


@router.get("")
async def list_all() -> dict:
    return {"clients": clients.list_clients()}


@router.post("")
async def create(body: NameIn) -> dict:
    return clients.create_client(body.name)


@router.put("/{client}")
async def rename(client: str, body: NameIn) -> dict:
    return clients.rename_client(client, body.name)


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


@router.get("/{client}/blocklist")
async def get_blocklist(client: str) -> dict:
    return clients.get_blocklist_conn(client)


@router.post("/{client}/blocklist")
async def set_blocklist(client: str, body: BlocklistIn):
    """Connect this client to a block-list sheet tab. Validates + previews (count + first 5 domains)
    so the UI can show a tick, then stores the connection. A blank tab clears it."""
    import asyncio
    tab = (body.tab or "").strip()
    if not tab:
        clients.set_blocklist_conn(client, "", "")
        return {"ok": True, "count": 0, "sample": [], "connected": False}
    sheet_id = blocklist.extract_sheet_id(body.sheet)
    prev = await asyncio.to_thread(blocklist.preview_tab, tab, sheet_id)
    if prev.get("ok"):
        clients.set_blocklist_conn(client, body.sheet or "", tab)
    return {**prev, "connected": prev.get("ok", False)}
