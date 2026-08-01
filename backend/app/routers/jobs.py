"""Pull-job endpoints — start a bulk pull, poll status, list jobs."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
import tempfile

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse

from ..export_profiles import PROFILES, remap_rows
from ..jobs import JOBS_DIR, manager
from ..models import RunConfig
from ..sheets import CANONICAL_HEADER

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

# The lead tabs, in workbook order (Run_Status is a funnel, not leads).
_LEAD_TABS = ["Sendable", "Not_Sendable", "Raw_Leads"]

# Illegal XML control chars that openpyxl rejects (and that corrupt an Excel CSV import). Blitz data
# occasionally carries them; scrub every exported cell + cap at Excel's 32767 per-cell limit.
_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _cell(v):
    if isinstance(v, str):
        v = _ILLEGAL_XML.sub("", v)
        return v[:32767] if len(v) > 32767 else v
    return v


def _load_run_leads(job_id: str) -> list[dict]:
    """Every routed lead for a finished/interrupted run (persisted to <job>/leads.jsonl)."""
    path = JOBS_DIR / job_id / "leads.jsonl"
    if not path.exists():
        raise HTTPException(404, "no downloadable leads for this run "
                                 "(it predates per-run workbooks, or hasn't delivered any rows yet)")
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _fname(job_id: str, ext: str) -> str:
    meta = manager.get(job_id) or {}
    label = re.sub(r"[^A-Za-z0-9_-]+", "-", (meta.get("campaign") or "").strip()) or job_id
    return f"leads-{label}-{job_id[:8]}.{ext}"


@router.post("")
async def start_job(cfg: RunConfig, background: BackgroundTasks) -> dict:
    job_id = manager.create(cfg)
    background.add_task(_run, job_id)
    return {"job_id": job_id, "status": "queued"}


async def _run(job_id: str) -> None:
    await manager.run(job_id)


@router.get("/{job_id}")
async def job_status(job_id: str) -> dict:
    meta = manager.get(job_id)
    if not meta:
        raise HTTPException(404, "job not found")
    return meta


@router.post("/{job_id}/cancel")
async def cancel_job(job_id: str) -> dict:
    """Gracefully stop a running pull. Anything already delivered to the sheet is kept."""
    if manager.get(job_id) is None:
        raise HTTPException(404, "job not found")
    return manager.cancel(job_id)


@router.post("/{job_id}/resume")
async def resume_job(job_id: str) -> dict:
    """Resume an interrupted/errored run from its checkpoint (no redeploy needed)."""
    if manager.get(job_id) is None:
        raise HTTPException(404, "job not found")
    return await manager.resume(job_id)


@router.get("")
async def list_jobs() -> dict:
    return {"jobs": manager.list()}


@router.get("/{job_id}/crumbs")
async def job_crumbs(job_id: str, tail: int = 60) -> dict:
    """Diagnostic: the last N execution breadcrumbs for a run (persisted to disk, survive a hard
    kill). The final crumb pinpoints where the process died when nothing was caught in Python."""
    p = JOBS_DIR / job_id / "crumbs.log"
    if not p.exists():
        return {"job_id": job_id, "crumbs": []}
    lines = p.read_text(encoding="utf-8").splitlines()
    return {"job_id": job_id, "crumbs": lines[-tail:]}


@router.get("/{job_id}/leads")
async def job_leads(job_id: str, offset: int = 0, limit: int = 100) -> dict:
    """A page of this run's routed leads, for the in-app results table in the Pulls tab (the durable
    per-run workbook download covers the "keep a copy" case; this is for browsing without one)."""
    limit = max(1, min(limit, 500))
    rows = _load_run_leads(job_id)
    return {"total": len(rows), "offset": offset, "leads": rows[offset:offset + limit]}


@router.get("/{job_id}/export.xlsx")
async def export_run_xlsx(job_id: str, profile: str | None = Query(None)):
    """Download this run's full workbook (one sheet per tab) — survives the Google Sheet being
    overwritten by later runs. This is the durable per-run deliverable.

    `profile` (instantly/smartlead/hubspot) collapses every tab into one flat, remapped "Leads"
    sheet ready to import into that outreach tool, instead of the tab-per-bucket canonical layout.
    """
    from openpyxl import Workbook
    rows = _load_run_leads(job_id)
    fd, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    if profile:
        if profile not in PROFILES:
            raise HTTPException(400, f"unknown export profile '{profile}'")
        cols, mapped = remap_rows(rows, profile)
        wb = Workbook(write_only=True)
        ws = wb.create_sheet("Leads")
        ws.freeze_panes = "A2"
        ws.append(cols)
        for r in mapped:
            ws.append([_cell(r.get(c, "")) for c in cols])
        wb.save(path)
        return FileResponse(path, filename=_fname(job_id, "xlsx"),
                            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    by_tab: dict[str, list[dict]] = {}
    for r in rows:
        by_tab.setdefault(r.get("_tab", "Raw_Leads"), []).append(r)
    # write_only streams rows straight to disk instead of holding the whole workbook in RAM —
    # a 5000-goal run (~12k rows x 78 cols x 6 sheets) otherwise OOMs Render's 512MB tier.
    wb = Workbook(write_only=True)
    for tab in _LEAD_TABS:
        trows = by_tab.get(tab)
        if not trows:
            continue
        ws = wb.create_sheet(tab[:31])
        ws.freeze_panes = "A2"
        ws.append(CANONICAL_HEADER)
        for r in trows:
            ws.append([_cell(r.get(c, "")) for c in CANONICAL_HEADER])
    if not wb.sheetnames:                       # every tab empty — still hand back a valid file
        wb.create_sheet("Leads").append(CANONICAL_HEADER)
    wb.save(path)
    return FileResponse(path, filename=_fname(job_id, "xlsx"),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/{job_id}/export.csv")
async def export_run_csv(job_id: str, profile: str | None = Query(None)):
    """Download this run's leads as one CSV (tab in the first column), or — with `profile` set — as
    a flat CSV remapped to that CRM's expected import columns (no `_tab` column)."""
    rows = _load_run_leads(job_id)
    if profile:
        if profile not in PROFILES:
            raise HTTPException(400, f"unknown export profile '{profile}'")
        cols, rows = remap_rows(rows, profile)
    else:
        cols = ["_tab", *CANONICAL_HEADER]
    buf = io.StringIO()
    buf.write("﻿")                              # UTF-8 BOM for Excel
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({c: _cell(r.get(c, "")) for c in cols})
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{_fname(job_id, "csv")}"'})
