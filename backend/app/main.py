"""FastAPI app — BlitzProspector backend."""
from __future__ import annotations

import os

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .auth import get_current_user
from .blitz import BlitzError
from .config import get_effective_settings, get_settings
from .routers import (account, auth, companies, domains, estimate, export, jobs, lookups, meta,
                      presets, search, settings, staff, suppression, users, waterfall)

# The optional APP_API_KEY reverse-proxy gate and CORS origins are env-only (not part of the
# Settings screen's DB-fallback fields) — a plain get_settings() is correct for both.
app_settings = get_settings()

app = FastAPI(title="BlitzProspector API", version=__version__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=app_settings.origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def api_key_gate(request, call_next):
    """If APP_API_KEY is set, require it on /api/* (except health). Blank = open (local dev)."""
    if app_settings.app_api_key and request.url.path.startswith("/api"):
        if request.headers.get("x-api-key") != app_settings.app_api_key:
            raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")
    return await call_next(request)


@app.exception_handler(BlitzError)
async def _blitz_error(request: Request, exc: BlitzError) -> JSONResponse:
    """Surface upstream Blitz failures as themselves instead of an opaque 500.

    Without this, a missing/invalid BLITZ_API_KEY — the single most likely first-run mistake —
    reaches the UI as "500: Internal Server Error" with no hint about the key. Mirrors the
    per-route handling lookups.py/account.py already do, so `cleanErr` in the frontend gets the
    nested Blitz message it is written to unwrap. A Blitz 401 is NOT our session expiring: the
    frontend only treats /api/auth/me 401s as logged-out, so passing the status through is safe.
    """
    return JSONResponse(status_code=exc.status or 502, content={"detail": str(exc)})


@app.on_event("startup")
async def _startup() -> None:
    # Create tables, but NEVER let a DB hiccup crash startup (which would fail the whole deploy).
    # session() re-inits lazily, so the DB recovers on the next successful connection.
    import logging
    from .db import init_db
    from .jobs import manager
    log = logging.getLogger("main")
    try:
        init_db()
        # A prior process may have died mid-run (OOM / platform restart / deploy). Relaunch any run
        # whose checkpoint survived on the persistent disk; cancel the rest. Nothing re-bought.
        resumed = await manager.resume_pending()
        if resumed:
            log.info("resumed %d interrupted run(s) from checkpoint on startup", resumed)
    except Exception as e:  # noqa: BLE001
        log.warning("startup init/resume failed — DB features degrade until it recovers: %s", e)


def _rss_mb() -> int | None:
    """Resident memory of this process in MB (Linux /proc). Diagnostic: watch it during a run to
    catch a memory leak / spike before Render OOM-kills the container."""
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except Exception:  # noqa: BLE001 — non-Linux/dev; just omit
        return None
    return None


@app.get("/health")
async def health() -> dict:
    from .sheets import _google_creds_info
    s = get_effective_settings()  # reflects Settings-screen DB overrides, not just env vars
    return {
        "status": "ok",
        "rss_mb": _rss_mb(),
        "version": __version__,
        "blitz_configured": bool(s.blitz_api_key),
        "mv_configured": bool(s.mv_api_key),
        "google_sheets": bool(_google_creds_info()) and bool(s.google_sheet_id),
        "sheet_id_set": bool(s.google_sheet_id),
    }


# auth.py is deliberately NOT gated behind get_current_user — you can't require a session to get one.
app.include_router(auth.router)

_authed = [Depends(get_current_user)]
app.include_router(meta.router, dependencies=_authed)
app.include_router(search.router, dependencies=_authed)
app.include_router(jobs.router, dependencies=_authed)
app.include_router(presets.router, dependencies=_authed)
app.include_router(suppression.router, dependencies=_authed)
app.include_router(domains.router, dependencies=_authed)
app.include_router(companies.router, dependencies=_authed)
app.include_router(staff.router, dependencies=_authed)
app.include_router(waterfall.router, dependencies=_authed)
app.include_router(lookups.router, dependencies=_authed)
app.include_router(account.router, dependencies=_authed)
app.include_router(estimate.router, dependencies=_authed)
app.include_router(export.router, dependencies=_authed)
# users.py / settings.py already require require_admin (a superset of get_current_user) on every route.
app.include_router(users.router)
app.include_router(settings.router)

# Serve the built frontend (see backend/Dockerfile's node stage, which copies frontend/dist here as
# frontend_dist) at "/", same-origin with the API — no CORS/cross-site cookie handling needed for the
# default self-hosted path. Mounted LAST so it never shadows an /api/* route. Anyone running the
# frontend separately (e.g. local `vite dev`) just won't have this directory — ALLOWED_ORIGINS still
# handles CORS for that case.
_frontend_dist = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend_dist")
if os.path.isdir(_frontend_dist):
    app.mount("/", StaticFiles(directory=_frontend_dist, html=True), name="frontend")
