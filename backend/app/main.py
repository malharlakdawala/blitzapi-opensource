"""FastAPI app — Sales Boutique ICP Prospector backend."""
from __future__ import annotations

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .config import get_settings
from .routers import (account, clients, companies, domains, estimate, export, jobs, lookups, meta,
                      presets, search, staff, waterfall)

settings = get_settings()

app = FastAPI(title="ICP Prospector API", version=__version__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def api_key_gate(request, call_next):
    """If APP_API_KEY is set, require it on /api/* (except health). Blank = open (local dev)."""
    if settings.app_api_key and request.url.path.startswith("/api"):
        if request.headers.get("x-api-key") != settings.app_api_key:
            raise HTTPException(status_code=401, detail="invalid or missing X-API-Key")
    return await call_next(request)


@app.on_event("startup")
async def _startup() -> None:
    # Create tables, but NEVER let a DB hiccup crash startup (which would fail the whole deploy).
    # session() re-inits lazily, so the DB recovers on the next successful connection.
    import logging
    from .db import init_db
    from .jobs import manager
    log = logging.getLogger("icp")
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
    return {
        "status": "ok",
        "rss_mb": _rss_mb(),
        "version": __version__,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.ollama_model if settings.llm_provider == "ollama" else settings.anthropic_model,
        "blitz_configured": bool(settings.blitz_api_key),
        "mv_configured": bool(settings.mv_api_key),
        "google_sheets": bool(_google_creds_info()) and bool(settings.google_sheet_id),
        "sheet_id_set": bool(settings.google_sheet_id),
    }


app.include_router(meta.router)
app.include_router(search.router)
app.include_router(jobs.router)
app.include_router(presets.router)
app.include_router(clients.router)
app.include_router(domains.router)
app.include_router(companies.router)
app.include_router(staff.router)
app.include_router(waterfall.router)
app.include_router(lookups.router)
app.include_router(account.router)
app.include_router(estimate.router)
app.include_router(export.router)
