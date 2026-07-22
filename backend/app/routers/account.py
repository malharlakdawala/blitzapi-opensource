"""Account / credits — proxy Blitz account/key-info for the header badge."""
from __future__ import annotations

from fastapi import APIRouter

from ..blitz import BlitzClient, BlitzError

router = APIRouter(prefix="/api", tags=["account"])


@router.get("/account")
async def account() -> dict:
    async with BlitzClient() as blitz:
        try:
            r = await blitz.account_key_info()
        except BlitzError as e:
            return {"plan": "", "credits": None, "max_rps": None, "api_key_ok": False, "error": str(e)}
    # Blitz returns the plan under active_plans[0].name (Brent's tool reads the same field);
    # remaining_credits can be the string "unlimited".
    plans = r.get("active_plans") or []
    plan = ""
    if plans and isinstance(plans[0], dict):
        plan = plans[0].get("name") or ""
    plan = plan or r.get("plan") or r.get("plan_name") or ""
    return {
        "plan": plan,
        "credits": r.get("remaining_credits", r.get("credits")),
        "max_rps": r.get("max_requests_per_seconds") or r.get("max_requests_per_second"),
        "api_key_ok": True,
    }
