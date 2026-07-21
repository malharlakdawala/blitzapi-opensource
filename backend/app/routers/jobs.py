"""Pull-job endpoints — start a bulk pull, poll status, list jobs."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, BackgroundTasks, HTTPException

from ..jobs import manager
from ..models import RunConfig

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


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
