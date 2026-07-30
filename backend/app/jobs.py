"""Pull-job engine — memory-safe, resumable, background.

Phases: collect (paginate Blitz, checkpoint raw rows to JSONL) -> process (dedupe, enrich, audit,
verify, ICP-score, route to tabs) -> colleagues (on passed-with-email) -> write output -> done.

Memory-safety: raw rows are streamed to <job>/raw.jsonl during collect (never a 50k in-RAM list is
required to persist); processing reads the deduped set in bounded batches. Each phase updates the
job meta on disk so a crash/restart can resume. One heavy job at a time (module-level lock).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Optional

from datetime import datetime, timezone

log = logging.getLogger("icp")

from .blitz import MAX_COMPANY_URLS, BlitzClient, shard_company_urls
from .blocklist import BlocklistFilter, extract_sheet_id, load_blocklist
from . import clients as clients_mod
from .clients import DncFilter, load_used, record_used
from .colleagues import enrich_and_verify, find_colleagues_for_lead
from .currentrole import title_match_label
from .enrich import (derive_website, domain_match, is_free_mail, is_non_company_domain, name_match,
                     pattern_candidates, sendable, should_verify)
from .icp import IcpStatus, deterministic_title_match, is_non_commercial_entity, normalize_title, score
from .llm import LLMClient, LLMUnavailable
from .millionverifier import MillionVerifier
from .models import RunConfig
from .sheets import lead_to_row, make_output
from . import subindustry

JOBS_DIR = Path("data/jobs")
JOBS_DIR.mkdir(parents=True, exist_ok=True)

_REGISTRY: dict[str, dict] = {}

# Auto-resume this many times before giving up on a run (crash-loop guard — see resume_pending).
MAX_AUTO_RESUME = 3

# Peak-memory guards for the per-chunk fan-outs. Without these, a chunk where many leads pass fires
# ONE concurrent task PER lead — for colleagues that's one full company-staff page (~50 people) +
# ~4 colleague enrichments each held in memory at once. On a high pass-rate chunk that spike OOM-kills
# the container (the 10,629-goal run died at chunk 26 this way). Rate limiters bound request THROUGHPUT
# but not the number of in-flight response objects — these semaphores bound the object count.
COLLEAGUE_CONCURRENCY = 6      # heavy: each op pulls a staff page + enriches ~4 colleagues
RECOVER_CONCURRENCY = 10       # lighter: sequential MV verifies per lead
_CANCEL: set[str] = set()          # job ids requested to stop; the run loop checks this between chunks
_HEAVY_LOCK = asyncio.Lock()

_CLASSIFY_SYS = (
    "You are a strict JSON API for B2B lead classification. Reply ONLY with a JSON object, no prose."
)
_NORM_SYS = "You normalize B2B lead fields. Reply ONLY with a JSON object, no prose."


def _classify_user(title: str, company: str, target_titles: list[str]) -> str:
    return (
        f"Lead title: {title!r}. Company: {company!r}. Target ICP titles: {target_titles}.\n"
        'Return {"icp_title_match": true|false, "title_clean": "<short canonical title>", '
        '"industry": "<one industry label>", "gender": "male|female|unknown", '
        '"b2b_b2c": "B2B|B2C|unknown", "reason": "<one short sentence>"}.'
    )


# Company description: first non-empty of these fields, else specialties, else "industry · size"
# (ported from n8n Build Company Map so the Company Description column is never blank).
_DESC_FIELDS = ("about", "description", "tagline", "summary", "short_description", "long_description")
_HEADCOUNT_FIELDS = ("employees_on_linkedin", "employee_count", "estimated_num_employees",
                     "num_employees", "headcount", "linkedin_employee_count", "employees_count")


def _compose_description(ce: dict) -> str:
    for k in _DESC_FIELDS:
        v = ce.get(k)
        if v and str(v).strip():
            return str(v).strip()[:600]
    sp = ce.get("specialties") or ce.get("keywords")
    if isinstance(sp, list) and sp:
        return ("Specialties: " + ", ".join(str(x) for x in sp[:8]))[:600]
    ind, size = ce.get("industry"), ce.get("size") or ce.get("employees_on_linkedin")
    parts = [x for x in [ind, (f"{size} employees" if size else None)] if x]
    return " · ".join(str(p) for p in parts)


def _resolve_headcount(ce: dict) -> Optional[int]:
    """First positive headcount across the fields Blitz has used for company size."""
    for k in _HEADCOUNT_FIELDS:
        v = ce.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
        if isinstance(v, str) and v.strip().isdigit() and int(v.strip()) > 0:
            return int(v.strip())
    return None


def _icp_summary(f) -> str:
    """Short human ICP label from structured filters (for the sheet's ICP Prompt when no NL brief)."""
    parts = []
    if f.person.titles:
        parts.append(", ".join(f.person.titles))
    if f.person.countries:
        parts.append("in " + ", ".join(f.person.countries))
    return " ".join(parts)


def _name_company_key(r: dict, exp0: dict) -> str:
    """Dedup key that collapses surname variants: first name + PRIMARY surname segment (before any
    space/hyphen) + company. 'Hope Kitterman' and 'Hope Kitterman-Sinac' at the same company -> same."""
    import re as _re
    fn = _re.sub(r"[^a-z]", "", (r.get("first_name") or "").lower())
    ln = (r.get("last_name") or "").lower().strip()
    ln_primary = _re.sub(r"[^a-z]", "", _re.split(r"[\s\-]", ln)[0]) if ln else ""
    comp = _re.sub(r"[^a-z0-9]", "", (exp0.get("company_name") or "").lower())
    if not (fn and ln_primary and comp):
        return ""
    return f"nc:{fn}|{ln_primary}|{comp}"


def _flatten(r: dict) -> dict:
    exps = r.get("experiences") or [{}]
    e0 = exps[0] or {}
    loc = r.get("location") or {}
    return {
        "first_name": r.get("first_name"), "last_name": r.get("last_name"),
        "full_name": r.get("full_name"),
        "title": e0.get("job_title") or r.get("headline"),
        "job_level": r.get("job_level") or e0.get("job_level"),
        "job_function": r.get("job_function") or e0.get("job_function"),
        "company": e0.get("company_name"), "company_domain": e0.get("company_domain"),
        "company_linkedin_url": e0.get("company_linkedin_url"),
        "company_website": e0.get("company_website"),
        "linkedin_url": r.get("linkedin_url"),
        "country": loc.get("country_code"), "city": loc.get("city"),
        "headline": r.get("headline"),
        "job_start_date": e0.get("start_date") or e0.get("job_start_date") or r.get("job_start_date"),
    }


class JobManager:
    def create(self, cfg: RunConfig) -> str:
        job_id = uuid.uuid4().hex[:10]
        (JOBS_DIR / job_id).mkdir(parents=True, exist_ok=True)
        meta = {
            "id": job_id, "status": "queued", "phase": "collect",
            "goal": cfg.goal, "collected": 0, "processed": 0,
            "counts": {}, "location": "", "error": "", "config": cfg.model_dump(),
        }
        _REGISTRY[job_id] = meta
        self._save(job_id)
        return job_id

    def get(self, job_id: str) -> Optional[dict]:
        # Prefer the DB (shared source of truth) so status is CONSISTENT across workers/restarts —
        # reading per-process in-memory state caused a live/stale "queued" flicker while polling.
        from . import db
        try:
            rec = db.run_get(job_id)
        except Exception:  # noqa: BLE001
            rec = None
        if rec:
            return rec
        if job_id in _REGISTRY:
            return _REGISTRY[job_id]
        p = JOBS_DIR / job_id / "meta.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return None

    def cancel(self, job_id: str) -> dict:
        """Request a graceful stop. The run loop checks _CANCEL between chunks and exits, keeping
        everything already delivered to the sheet. Returns the current status for the UI.
        Single worker => the running job lives in THIS process's _REGISTRY, so this is reliable."""
        from . import db
        rec = None
        try:
            rec = db.run_get(job_id)
        except Exception:  # noqa: BLE001
            pass
        status = (rec or _REGISTRY.get(job_id) or {}).get("status")
        if status in ("done", "error", "cancelled"):
            return {"job_id": job_id, "status": status, "note": "already finished"}
        _CANCEL.add(job_id)
        meta = _REGISTRY.get(job_id)
        if meta is not None:
            # live in THIS process: flag it; the run loop finalizes it between chunks
            meta["status"] = "cancelling"
            try:
                self._save(job_id)
            except Exception:  # noqa: BLE001
                pass
            return {"job_id": job_id, "status": "cancelling"}
        # not running here (zombie: its process died on a restart) — no loop will pick up the flag,
        # so write the terminal state directly.
        db.run_mark(job_id, "cancelled", "stopped (no active task — server had restarted)")
        return {"job_id": job_id, "status": "cancelled"}

    def can_resume(self, job_id: str) -> bool:
        """A run is resumable if a checkpoint survived (persistent disk) and it wasn't finished."""
        st = self._load_state(job_id)
        return bool(st and not st.get("done"))

    def _relaunch(self, job_id: str, rec: dict) -> None:
        """Rebuild the in-memory meta from a DB record and start run() (which resumes from checkpoint)."""
        import asyncio
        _REGISTRY[job_id] = {
            "id": job_id, "status": "running", "phase": rec.get("phase") or "collect",
            "goal": rec.get("goal"), "collected": rec.get("collected", 0),
            "processed": rec.get("processed", 0), "counts": rec.get("counts") or {},
            "location": rec.get("location", ""), "error": "", "config": rec.get("config") or {},
            "summary": rec.get("summary") or {},
        }
        asyncio.create_task(self.run(job_id))

    async def resume(self, job_id: str) -> dict:
        """On-demand resume of an interrupted/errored run from its checkpoint (no redeploy needed)."""
        from . import db
        live = _REGISTRY.get(job_id)
        if live and live.get("status") in ("running", "cancelling"):
            return {"job_id": job_id, "status": "already running"}
        rec = db.run_rec(job_id)
        if not rec:
            return {"job_id": job_id, "status": "not found"}
        if not (self.can_resume(job_id) and rec.get("config")):
            return {"job_id": job_id, "status": "no checkpoint to resume"}
        self._relaunch(job_id, rec)
        return {"job_id": job_id, "status": "resuming"}

    async def resume_pending(self) -> int:
        """Startup: relaunch runs that were mid-flight AND still have a checkpoint (persistent disk);
        cancel the ones with no checkpoint. Returns how many were resumed. Called from app startup."""
        import asyncio
        from . import db
        resumed = 0
        try:
            pending = db.runs_nonterminal()
        except Exception:  # noqa: BLE001
            pending = []
        # Single-run system: auto-resume at most ONE run (the most recently updated resumable one).
        # Resuming every interrupted run would pile them all into the single-run lock and clog the
        # queue for a long time. The rest are cancelled but keep their checkpoint on disk — a user can
        # restart any of them on demand via the Resume button in the Pulls tab.
        # Emergency kill-switch (env DISABLE_AUTO_RESUME): boot clean, resume nothing. Every pending
        # run is left resumable-on-disk so it can be restarted by hand from Pulls once things are fixed.
        from .config import get_settings
        if get_settings().disable_auto_resume:
            for rec in pending:
                db.run_mark(rec["id"], "cancelled", "auto-resume disabled (DISABLE_AUTO_RESUME) — resume manually from Pulls")
            return 0
        resumable = [r for r in pending
                     if r.get("status") != "cancelling" and self.can_resume(r["id"]) and r.get("config")]
        resumable.sort(key=lambda r: r.get("updated_at") or r.get("created_at") or 0, reverse=True)
        keep = resumable[0]["id"] if resumable else None
        for rec in pending:
            jid = rec["id"]
            if jid == keep:
                # Crash-loop guard: if this run has already been auto-resumed MAX_AUTO_RESUME times
                # without reaching a terminal state, it is almost certainly a poison run (e.g. it OOMs
                # the container on resume). An OOM is a SIGKILL Python can't catch, so we bump + persist
                # the counter to the on-disk checkpoint BEFORE relaunching — it survives the kill, so
                # after MAX restarts we stop auto-resuming it and the boot loop breaks. The counter is
                # reset to 0 whenever the run makes real forward progress (a chunk checkpoints).
                st = self._load_state(jid) or {}
                attempts = st.get("resume_attempts", 0)
                if attempts >= MAX_AUTO_RESUME:
                    db.run_mark(jid, "error", f"auto-resume stopped after {attempts} restarts without "
                                "completing (likely OOM/crash loop) — fix, then resume manually from Pulls")
                    continue
                st["resume_attempts"] = attempts + 1
                self._save_state(jid, st)              # persisted BEFORE launch so it survives an OOM kill
                self._relaunch(jid, rec)               # rebuild meta + run() resumes from checkpoint
                resumed += 1
            elif rec.get("status") == "cancelling":
                db.run_mark(jid, "cancelled", "stopped by user")
            elif self.can_resume(jid):
                db.run_mark(jid, "cancelled", "not auto-resumed on restart (single-run: only the latest resumes — use Resume in Pulls)")
            else:
                db.run_mark(jid, "cancelled", "interrupted by a server restart (no checkpoint to resume)")
        return resumed

    def _crumb(self, job_id: str, tag: str) -> None:
        """Append a timestamped breadcrumb + current RSS to <job>/crumbs.log on the persistent disk.
        Survives an OOM/segfault/health-kill, so the LAST crumb pinpoints where the process died —
        even when nothing is caught in Python. Read via GET /api/jobs/{id}/crumbs. Diagnostic only."""
        try:
            rss = ""
            try:
                with open("/proc/self/status", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("VmRSS:"):
                            rss = f"{int(line.split()[1]) // 1024}MB"
                            break
            except Exception:  # noqa: BLE001
                pass
            p = JOBS_DIR / job_id / "crumbs.log"
            with p.open("a", encoding="utf-8") as fh:
                fh.write(f"{time.time():.1f} rss={rss} {tag}\n")
                fh.flush()
                os.fsync(fh.fileno())          # force to disk so a hard kill can't lose the last crumb
        except Exception:  # noqa: BLE001 — diagnostics must never break a run
            pass

    def list(self) -> list[dict]:
        from . import db
        return db.run_list(limit=100)          # history from the DB (SQLite / Supabase)

    def _save(self, job_id: str) -> None:
        meta = _REGISTRY[job_id]
        (JOBS_DIR / job_id / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        # Persist to the DB at most every 2s (+ always on terminal state) — status is now served
        # FROM the DB, so this cadence sets how smoothly the live progress bar advances. Still
        # throttled so a big run isn't a network round-trip on every tick.
        now = time.time()
        if meta.get("status") in ("done", "error") or now - meta.get("_db_ts", 0) > 2:
            meta["_db_ts"] = now
            try:
                from . import db
                db.run_upsert(meta)
            except Exception:  # noqa: BLE001 — DB persistence must never break a run
                pass

    # ---- resume state (cursor / shard / cumulative counts) persisted per job ----
    def _state_path(self, job_id: str) -> Path:
        return JOBS_DIR / job_id / "state.json"

    def _load_state(self, job_id: str) -> Optional[dict]:
        p = self._state_path(job_id)
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return None
        return None

    def _save_state(self, job_id: str, state: dict) -> None:
        self._state_path(job_id).write_text(json.dumps(state), encoding="utf-8")

    async def run(self, job_id: str) -> None:
        meta = _REGISTRY[job_id]
        cfg = RunConfig(**meta["config"])
        async with _HEAVY_LOCK:
            try:
                meta["status"] = "running"
                self._crumb(job_id, "run_start")
                # reads the blocklist Google Sheet (blocking gspread) -> thread so it can't stall health checks
                blk = await asyncio.to_thread(BlocklistFilter, cfg.client_blocklists)
                # Auto-include the client's CONNECTED block-list tab (Brent: connect a client to a
                # sheet tab once, and every run for that client applies it — no manual tab-picking).
                # Domain-level rows -> the domain blocklist; email-level rows -> the DNC email set.
                conn_bl = {"domains": set(), "emails": set()}
                if cfg.client:
                    conn = clients_mod.get_blocklist_conn(cfg.client)
                    if conn.get("tab"):
                        conn_bl = await asyncio.to_thread(
                            load_blocklist, [conn["tab"]], extract_sheet_id(conn.get("sheet")))
                        blk.domains |= conn_bl["domains"]
                self._crumb(job_id, f"blocklist_done size={blk.size}")
                dnc = DncFilter(cfg.client, cfg.client_blocklists)   # per-client file DNC (emails + domains)
                dnc.emails |= conn_bl["emails"]                      # + email-level rows from the connected tab
                used = load_used(cfg.client) if cfg.client else {}
                self._crumb(job_id, f"dnc+used_done used={len(used)}")
                meta.setdefault("filtered", {"blocked_domain": 0, "skipped_used": 0,
                                             "blocklist_domains": blk.size,
                                             "blocked_domain_dnc": 0, "blocked_email": 0})

                urls = cfg.filters.company.linkedin_urls
                shards = shard_company_urls(urls) if len(urls) > MAX_COMPANY_URLS else [None]
                meta["shards"] = len(shards)
                raw_cap = cfg.goal * max(1, cfg.oversample)
                # cap-N passed leads per company (keep most senior/sendable), OFF in domain mode
                # where the user explicitly chose the companies (Tim §9).
                domain_mode = bool(urls)
                per_company_cap = 0 if domain_mode else max(0, cfg.max_per_company)

                # resume if a prior (unfinished) run left checkpoint state for this job
                prior = self._load_state(job_id)
                resuming = bool(prior and not prior.get("done"))
                if resuming:
                    state = prior
                    meta["resumed"] = True
                else:
                    state = {"shard_idx": 0, "cursor": None, "pages": 0, "collected": 0,
                             "processed": 0, "delivered": 0, "exhausted": False,
                             "counts": {}, "seen": [], "chunk": 0, "done": False}
                seen: set[str] = set(state["seen"])
                claimed: set[str] = set(state.get("claimed", []))   # every email assigned this run (dedupe guard)

                # ONE append-capable output object, reused across every chunk (progressive delivery).
                # On resume, DON'T wipe the sheet — keep the rows already delivered, keep appending.
                # make_output opens the sheet (+ wipes tabs on a fresh run) via blocking gspread -> thread.
                self._crumb(job_id, f"make_output_start resuming={resuming} seen={len(seen)}")
                out = await asyncio.to_thread(
                    make_output, job_id, cfg.sheet_id, cfg.campaign_name or f"ICP {job_id}", resuming)
                meta["location"] = out.location
                self._save(job_id)
                self._crumb(job_id, "make_output_done")

                # Persist every routed lead to <job>/leads.jsonl so a per-run workbook is downloadable
                # from Pulls forever — independent of the single Google Sheet (which each run overwrites).
                leads_path = JOBS_DIR / job_id / "leads.jsonl"
                if not resuming:
                    leads_path.write_text("", encoding="utf-8")

                CHUNK = min(150, raw_cap)                        # ~n8n chunk size; small goals shrink it
                cancelled = False
                while True:
                    if job_id in _CANCEL:                         # user pressed Stop — exit gracefully
                        cancelled = True
                        break
                    if state["delivered"] >= cfg.goal:            # delivered what was asked
                        break
                    if state["exhausted"]:                        # Blitz cursor + shards drained
                        break
                    if state["collected"] >= raw_cap or state["pages"] >= 800:
                        break
                    self._crumb(job_id, f"collect_start chunk={state['chunk']} shard={state['shard_idx']} "
                                        f"cursor={'y' if state.get('cursor') else 'n'} collected={state['collected']}")
                    chunk = await self._collect_chunk(job_id, cfg, blk, dnc, shards, state, seen, CHUNK, raw_cap)
                    self._crumb(job_id, f"collect_done got={len(chunk)}")
                    if chunk:
                        leads = await self._process(job_id, cfg, chunk, used, dnc, claimed)
                        self._crumb(job_id, f"process_done leads={len(leads)}")
                        # tally catch-all verdicts — leads at catch-all domains (e.g. Google) can't be
                        # confirmed sendable; surfacing this explains a low/zero sendable count honestly.
                        state["catch_all"] = state.get("catch_all", 0) + sum(
                            1 for l in leads if (l.get("verification_status") or "").lower() == "catch_all")
                        if per_company_cap:
                            leads = self._apply_company_cap(state, leads, per_company_cap)
                        buckets = self._route(leads)
                        if cfg.enrich_colleagues:
                            self._crumb(job_id, f"colleagues_start n={len(buckets['ICP_Passed_With_Email'])}")
                            await self._colleagues(cfg, buckets["ICP_Passed_With_Email"])
                            self._crumb(job_id, "colleagues_done")
                        # gspread writes are SYNCHRONOUS and can take >5s — run them in a thread so
                        # the single event loop stays free to answer Render's 5s health check.
                        with leads_path.open("a", encoding="utf-8") as lf:
                            for tab, rows in buckets.items():
                                if rows:
                                    out_rows = [lead_to_row(l) for l in rows]
                                    # Durable-first: persist to leads.jsonl (the per-run workbook source)
                                    # and count from here BEFORE touching Google Sheets — so a Sheets
                                    # hiccup can never lose data or kill the run.
                                    for row in out_rows:
                                        lf.write(json.dumps({"_tab": tab, **row}) + "\n")
                                    state["counts"][tab] = state["counts"].get(tab, 0) + len(rows)
                                    await self._safe_sheet(out.write_tab, state, meta, tab, out_rows)
                        if leads:
                            state["counts"]["Raw_Leads"] = state["counts"].get("Raw_Leads", 0) + len(leads)
                            await self._safe_sheet(out.write_tab, state, meta, "Raw_Leads", [lead_to_row(l) for l in leads])
                        state["delivered"] = state["counts"].get("ICP_Passed_With_Email", 0)
                        state["chunk"] += 1
                        if cfg.client and buckets["ICP_Passed_With_Email"]:
                            record_used(cfg.client, buckets["ICP_Passed_With_Email"], cfg.campaign_name,
                                        datetime.now(timezone.utc).strftime("%Y-%m-%d"))
                        # checkpoint AFTER the chunk is written -> a crash resumes without re-buying it
                        state["seen"] = list(seen)
                        state["claimed"] = sorted(claimed)      # persist the dedupe set for resume
                        state["resume_attempts"] = 0   # forward progress — clear the crash-loop counter
                        self._save_state(job_id, state)
                        meta["counts"] = state["counts"]
                        meta["collected"] = state["collected"]
                        meta["delivered"] = state["delivered"]
                        meta["summary"] = self._run_summary(job_id, cfg, state, "IN PROGRESS")
                        # write the live-funnel tab at most every ~45s (it's clear+update+append = 3
                        # Google writes) — cuts write volume that was tripping Sheets' 503 throttle.
                        now = time.time()
                        if now - meta.get("_status_ts", 0) > 45:
                            meta["_status_ts"] = now
                            await self._safe_sheet(out.write_run_status, state, meta, meta["summary"])
                        self._save(job_id)

                # seed any standard tab that never received rows (so every tab exists with a header)
                for tab in ("ICP_Passed_With_Email", "ICP_Passed_Without_Email", "ICP_Failed_With_Email",
                            "ICP_Failed_Without_Email", "Manual_Review", "Recovery_Not_Sendable", "Raw_Leads"):
                    if tab not in state["counts"]:
                        await self._safe_sheet(out.write_tab, state, meta, tab, [])
                summary = self._run_summary(job_id, cfg, state, "CANCELLED" if cancelled else "COMPLETE")
                # Why did the run stop? (so the UI explains "pool exhausted" vs "low yield" honestly).
                # Stored INSIDE summary because that dict survives the DB round-trip (manager.get reads
                # a fixed column set from the DB; a bare meta key would be dropped).
                if cancelled:
                    reason = "cancelled"
                elif state["delivered"] >= cfg.goal:
                    reason = "goal_met"
                elif state["exhausted"]:
                    reason = "pool_exhausted"
                elif state["pages"] >= 800:
                    reason = "page_cap"
                elif state["collected"] >= raw_cap:
                    reason = "fetch_cap"
                else:
                    reason = "complete"
                summary["stop_reason"] = reason
                await self._safe_sheet(out.write_run_status, state, meta, summary)
                state["done"] = True
                self._save_state(job_id, state)
                meta["counts"] = state["counts"]
                meta["summary"] = summary
                meta["stop_reason"] = reason
                meta["status"] = "cancelled" if cancelled else "done"
                meta["phase"] = "cancelled" if cancelled else "done"
            except Exception as e:  # noqa: BLE001 — surface loudly, never silent-empty
                meta["status"] = "error"
                meta["error"] = f"{type(e).__name__}: {e}"
            finally:
                _CANCEL.discard(job_id)               # clear the flag whatever the outcome
                self._save(job_id)

    async def _safe_sheet(self, fn, state: dict, meta: dict, *args) -> None:
        """Attempt a Google Sheets write off the event loop. A Sheets failure must NEVER kill a run —
        the leads are already durable in leads.jsonl (the per-run workbook), so we log it, count it,
        and keep going. (gspread transient 429/5xx are already retried inside; this catches whatever
        survives, incl. non-retryable 4xx.)"""
        try:
            await asyncio.to_thread(fn, *args)
        except Exception as e:  # noqa: BLE001
            state["sheet_errors"] = state.get("sheet_errors", 0) + 1
            meta["sheet_warn"] = f"{type(e).__name__}: {e}"[:200]
            log.warning("Google Sheets write failed (run continues; data safe in the workbook): %s", e)

    async def _collect_chunk(self, job_id: str, cfg: RunConfig, blk: BlocklistFilter, dnc: DncFilter,
                             shards: list, state: dict, seen: set, chunk_target: int,
                             raw_cap: int) -> list[dict]:
        """Fetch up to `chunk_target` NEW leads from the current cursor/shard, streaming raw rows to
        disk and advancing `state` (cursor, shard_idx, pages, collected, exhausted). Returns the slim
        flattened leads for this chunk (may be short if a shard drains)."""
        meta = _REGISTRY[job_id]
        meta["phase"] = "collect"
        raw_path = JOBS_DIR / job_id / "raw.jsonl"
        new: list[dict] = []
        inner_pages = 0
        with open(raw_path, "a", encoding="utf-8") as fh:
            async with BlitzClient() as blitz:
                while len(new) < chunk_target and inner_pages < 12:
                    if state["shard_idx"] >= len(shards):
                        state["exhausted"] = True
                        break
                    if state["collected"] >= raw_cap:
                        break
                    shard = shards[state["shard_idx"]]
                    page_size = max(1, min(50, chunk_target - len(new)))
                    self._crumb(job_id, f"blitz_search p={state['pages']} shard_idx={state['shard_idx']} size={page_size}")
                    resp = await blitz.search_people(cfg.filters, max_results=page_size,
                                                     cursor=state["cursor"], company_url_shard=shard)
                    rows = resp.get("results") or []
                    self._crumb(job_id, f"blitz_search_ret rows={len(rows)}")
                    added = 0
                    for r in rows:
                        key = (r.get("linkedin_url") or "").lower()
                        if key and key in seen:
                            continue
                        exp0 = (r.get("experiences") or [{}])[0] or {}
                        cdom = exp0.get("company_domain") or ""
                        if blk.blocks_domain(cdom):
                            meta["filtered"]["blocked_domain"] += 1
                            continue
                        if dnc.blocks_domain(cdom):          # per-client DNC domain — drop before credits
                            meta["filtered"]["blocked_domain_dnc"] += 1
                            continue
                        # surname-variant dedup (Tim: "Hope Kitterman" == "Hope Kitterman-Sinac" at the
                        # same company) — key on first name + primary surname segment + company.
                        nk = _name_company_key(r, exp0)
                        if nk and nk in seen:
                            continue
                        if key:
                            seen.add(key)
                        if nk:
                            seen.add(nk)
                        fh.write(json.dumps(r) + "\n")            # raw streamed to disk for resume
                        new.append(_flatten(r))
                        state["collected"] += 1
                        added += 1
                    state["pages"] += 1
                    inner_pages += 1
                    state["cursor"] = resp.get("cursor")
                    # No-progress guard: a page that returned rows but 0 NEW leads means the pool is
                    # recycling duplicates. After 3 straight such pages, treat the shard as drained
                    # rather than grinding cursor pages (that were re-serving people we already have)
                    # up to the 800-page ceiling. Resets whenever a page yields something new.
                    state["stall"] = state.get("stall", 0) + 1 if (rows and added == 0) else 0
                    if not state["cursor"] or not rows or state["stall"] >= 3:  # drained / empty / recycling
                        state["shard_idx"] += 1
                        state["cursor"] = None
                        state["stall"] = 0
                        if state["shard_idx"] >= len(shards):
                            state["exhausted"] = True
                            break
        meta["collected"] = state["collected"]
        self._save(job_id)
        return new

    async def _process(self, job_id: str, cfg: RunConfig, leads_in: list[dict],
                       used: dict, dnc: DncFilter, claimed: set) -> list[dict]:
        """ICP-score FIRST (title/location — no enrichment needed), then enrich ONLY the deliverable
        (passed/manual) leads. A 20k search that passes ~2k does ~2k enrich calls, not 20k —
        big speed + credit win, since ICP-pass is independent of email."""
        meta = _REGISTRY[job_id]
        llm = LLMClient()
        mv = MillionVerifier()
        company_cache: dict[str, dict] = {}
        title_cache: dict[str, object] = {}
        sem = asyncio.Semaphore(12)

        # 1) used-lead memory (skip/tag). leads are already flattened in _collect.
        leads: list[dict] = []
        for lead in leads_in:
            url = (lead.get("linkedin_url") or "").lower()
            if url and url in used:
                if cfg.skip_used:
                    meta["filtered"]["skipped_used"] += 1
                    continue
                rec = used[url]
                lead["used_in"] = f"{rec.get('campaign','')} ({rec.get('date','')})"
            leads.append(lead)

        # 2) classify (batched) + ICP score — no enrichment required
        meta["phase"] = "classify"
        self._save(job_id)
        self._crumb(job_id, f"classify_start leads={len(leads)}")
        await self._batch_classify(llm, cfg, leads, title_cache)
        for lead in leads:
            self._finalize_score(cfg, lead, title_cache)
        self._crumb(job_id, "classify_done")

        # 3) enrich ONLY deliverable leads (ICP-passed or manual-review)
        deliverable = [l for l in leads if l.get("_passed") or l.get("_manual")]
        meta["phase"] = "enrich"
        meta["deliverable"] = len(deliverable)
        self._save(job_id)
        self._crumb(job_id, f"enrich_start deliverable={len(deliverable)}")
        done = 0
        try:
            async with BlitzClient() as blitz:
                async def enrich(lead):
                    nonlocal done
                    async with sem:
                        await self._enrich_lead(blitz, mv, cfg, lead, company_cache)
                    done += 1
                    meta["processed"] = done
                    if done % 25 == 0:
                        self._save(job_id)
                await asyncio.gather(*(enrich(l) for l in deliverable))
                self._crumb(job_id, "enrich_done")
                # Register Blitz-FOUND emails as claimed, so a later synthesized guess can't reuse one.
                # If Blitz itself returns the same address for another person (a duplicate/near-dup
                # profile — e.g. "Michael Gamble" + "Michael G." at one company), flag the later one so
                # a reviewer can drop it (final email-level dedupe, Brent CK8).
                for l in deliverable:
                    e = (l.get("email") or "").strip().lower()
                    if e:
                        if e in claimed:
                            l["duplicate_email"] = True
                        claimed.add(e)

                # 3b) email recovery — synthesize first.last@domain for passers Blitz gave no email,
                #     MV-verify, promote only confirmed-deliverable (no catch-all promotion)
                if cfg.recover_emails:
                    meta["phase"] = "recover"
                    self._save(job_id)
                    self._crumb(job_id, "recover_start")
                    await self._recover_emails(mv, deliverable, claimed)
                    self._crumb(job_id, "recover_done")
        finally:
            await mv.aclose()

        # 3c) normalize fields (gender, cleaned title/plural, B2B/B2C, department, industry) via LLM,
        #     then social proof from the map — deliverable leads only
        if deliverable:
            meta["phase"] = "normalize"
            self._save(job_id)
            self._crumb(job_id, "normalize_start")
            await self._batch_normalize(llm, cfg, deliverable)
            self._crumb(job_id, "normalize_done")
        self._apply_social_proof(cfg, leads)

        # 3d) per-client DNC email removal (email unknown until now) — blank + mark not sendable
        if dnc.emails:
            for lead in deliverable:
                if lead.get("email") and dnc.blocks_email(lead["email"]):
                    lead["email"] = ""
                    lead["sendable"] = False
                    lead["blitz_email_status"] = "dnc_removed"
                    meta["filtered"]["blocked_email"] += 1

        # 3e) junk-website guard (Brent deep-dive): a "website" that's a link-in-bio / URL shortener /
        # social page isn't a real company site, so its email isn't a deliverable company inbox
        # (chris@linkedin.com verifies "ok" but is bogus). Route these to Manual_Review instead of
        # letting them pass as normal — covers both the with-email and the no-email (linktr.ee) cases.
        for lead in deliverable:
            site = lead.get("website") or lead.get("company_website") or ""
            edom = (lead.get("email") or "").split("@", 1)[1] if "@" in (lead.get("email") or "") else ""
            bad = (is_non_company_domain(site) or is_non_company_domain(lead.get("company_domain") or "")
                   or is_non_company_domain(edom))
            if bad and not lead.get("_manual"):
                lead["_passed"] = False
                lead["_manual"] = True
                lead["sendable"] = False
                lead["junk_website"] = True
                lead["icp_status"] = "manual_review"
                lead["icp_check"] = ("MANUAL_REVIEW: website/email domain is a link-in-bio, URL "
                                     f"shortener, or social page ('{site or edom}'), not a real company site — verify")

        # 4) post-fetch filters (exact headcount only) — Manual_Review exempt.
        # Cities and keyword-exclude are LIVE Blitz filters (people.location.city /
        # company.keywords.exclude), so we trust Blitz's match and do NOT re-filter post-fetch —
        # doing so only over-dropped leads (e.g. a city returned as "Amsterdam, North Holland",
        # or an exclude keyword appearing incidentally in the title/industry text).
        out: list[dict] = []
        for lead in leads:
            if self._post_fetch_drop(cfg, lead):
                meta["filtered"]["post_fetch_dropped"] = meta["filtered"].get("post_fetch_dropped", 0) + 1
                continue
            out.append(lead)
        return out

    @staticmethod
    def _post_fetch_drop(cfg: RunConfig, lead: dict) -> bool:
        if lead.get("_manual"):
            return False
        c = cfg.filters.company
        emp = lead.get("employees")
        ec = c.employee_count
        if isinstance(emp, int) and (ec.min is not None or ec.max is not None):
            if (ec.min is not None and emp < ec.min) or (ec.max is not None and emp > ec.max):
                return True
        return False

    async def _enrich_lead(self, blitz, mv, cfg, lead, company_cache) -> None:
        # 1) company enrich (cached per company)
        cu = lead.get("company_linkedin_url")
        if cfg.enrich_company and cu:
            if cu not in company_cache:
                from . import db
                cached = None
                try:
                    # OFF the event loop: this is a synchronous DB call, and under the 12-way-concurrent
                    # enrich fan-out a slow/flaky Supabase connection would otherwise block the loop, stall
                    # /health, and get the whole instance health-check-killed by Render (not an OOM).
                    cached = await asyncio.to_thread(db.company_cache_get, cu)  # persistent cache, 90-day TTL
                except Exception:  # noqa: BLE001
                    cached = None
                if cached is not None:
                    company_cache[cu] = cached
                else:
                    try:
                        ce = (await blitz.enrich_company(cu)).get("company") or {}
                        hq = ce.get("hq") or {}
                        specialties = ce.get("specialties")
                        data = {"industry": ce.get("industry"),
                                "employees": _resolve_headcount(ce),
                                "website": ce.get("website") or ce.get("domain"),
                                "company_clean": ce.get("name"),
                                "hq_city": hq.get("city"),
                                "hq_country": hq.get("country_code") or hq.get("country"),
                                "description": _compose_description(ce),
                                "company_keywords": ", ".join(specialties) if isinstance(specialties, list)
                                else (ce.get("keywords") or "")}
                        company_cache[cu] = data
                        try:
                            await asyncio.to_thread(db.company_cache_put, cu, data)  # off-loop (see above)
                        except Exception:  # noqa: BLE001
                            pass
                    except Exception:  # noqa: BLE001
                        company_cache[cu] = {}
            lead.update({k: v for k, v in company_cache[cu].items() if v})
        # 2) email reveal
        email = ""
        if cfg.reveal_emails and lead.get("linkedin_url"):
            try:
                er = await blitz.enrich_email(lead["linkedin_url"])
                if er.get("found"):
                    email = er.get("email") or ""
            except Exception:  # noqa: BLE001
                pass
        lead["email"] = email
        lead["blitz_email_status"] = "found" if email else "not_found"
        lead["email_source"] = "blitz" if email else ""
        # 2b) phone reveal (optional; US-only; 422 if the plan lacks the phone package — never fatal)
        if cfg.enrich_phones and lead.get("linkedin_url"):
            try:
                pr = await blitz.enrich_phone(lead["linkedin_url"])
                lead["phone"] = pr.get("phone") or pr.get("phone_number") or ""
            except Exception:  # noqa: BLE001 — no package / not found; leave phone blank
                pass
        # 3) website + audit
        lead["website"] = derive_website(lead.get("website", ""), email, lead.get("company", ""))
        lead["domain_match"] = domain_match(email, lead.get("company", ""), lead.get("website", "")) if email else "no"
        lead["name_match"] = name_match(email, lead.get("first_name", ""), lead.get("last_name", "")) if email else "no"
        # 4) MV verify (only when audited)
        lead["verification_status"] = ""
        lead["verification_quality"] = ""
        lead["verification_provider"] = ""
        lead["sendable"] = False
        if email and should_verify(email, lead.get("company", ""), lead.get("website", ""),
                                   lead.get("first_name", ""), lead.get("last_name", "")):
            res = await mv.verify(email)
            lead["verification_provider"] = "MillionVerifier"
            lead["verification_status"] = res["result"]
            lead["verification_quality"] = res["quality"]
            lead["sendable"] = sendable(res["result"], lead["domain_match"])

    async def _recover_emails(self, mv, leads: list[dict], claimed: set) -> None:
        """For passed leads with no Blitz email: try surname-based first.last@domain patterns,
        MV-verify each, promote ONLY a confirmed-deliverable (ok) hit. No catch-all promotion.

        `claimed` is the run-level set of emails already assigned (Blitz-found + earlier synthesized).
        A synthesized guess is NEVER allowed to reuse a claimed address — that's what produced Brent's
        two-different-people-same-email collisions (two 'Ebba's -> ebba@... ). Leads run CONCURRENTLY;
        MillionVerifier's own semaphore bounds real concurrency."""
        targets = [l for l in leads if not l.get("email") and l.get("_passed")]
        if not targets:
            return
        sem = asyncio.Semaphore(RECOVER_CONCURRENCY)     # bound in-flight task count

        async def one(lead):
            async with sem:
                dom = lead.get("company_domain") or ""
                for cand in pattern_candidates(lead.get("first_name", ""), lead.get("last_name", ""), dom):
                    if cand.lower() in claimed:            # taken by another person -> don't reuse
                        continue
                    res = await mv.verify(cand)
                    if res["result"] != "ok":
                        continue
                    if cand.lower() in claimed:            # re-check after the await (concurrency)
                        continue
                    claimed.add(cand.lower())
                    lead["email"] = cand
                    lead["email_source"] = "synthesized_pattern"
                    lead["blitz_email_status"] = "synthesized"
                    # Honest domain match: the guess sits on company_domain, but that may be a shared
                    # catch-all (e.g. uk.com) that isn't the company's real domain — compare to the
                    # company website/name so the sheet flags a mismatch instead of asserting "yes".
                    lead["domain_match"] = domain_match(cand, lead.get("company", ""), lead.get("website", ""))
                    lead["name_match"] = name_match(cand, lead.get("first_name", ""), lead.get("last_name", ""))
                    lead["verification_provider"] = "MillionVerifier"
                    lead["verification_status"] = res["result"]
                    lead["verification_quality"] = res["quality"]
                    lead["sendable"] = True
                    return
        await asyncio.gather(*(one(l) for l in targets))

    async def _batch_classify(self, llm, cfg, leads, title_cache) -> None:
        """One LLM call per ~15 UNIQUE near-miss titles (not per lead) — the scale fix.

        Exact/containment title matches never reach the LLM. Identical titles are deduped, so a
        20k pull with a few hundred distinct near-miss titles makes only tens of LLM calls."""
        targets = cfg.filters.person.titles
        if not targets:
            return
        uniq: list[tuple[str, str]] = []
        seen: set[str] = set()
        for lead in leads:
            t = lead.get("title") or ""
            if not t or deterministic_title_match(t, targets):
                continue
            k = normalize_title(t)
            if k in seen or k in title_cache:
                continue
            seen.add(k)
            uniq.append((k, t))

        BATCH = 15
        chunks = [uniq[i:i + BATCH] for i in range(0, len(uniq), BATCH)]
        sem = asyncio.Semaphore(4)   # a few concurrent batch calls; Ollama Cloud tolerates this

        async def classify_chunk(chunk):
            listing = "\n".join(f"{j}. {t}" for j, (_, t) in enumerate(chunk))
            user = (
                f"Target ICP job titles: {targets}.\n"
                "For EACH numbered job title below, decide if the person CURRENTLY holds a role that "
                "semantically matches ANY target title. Treat abbreviations/local languages as equal "
                "(CEO=Chief Executive Officer, Geschaftsfuhrer, Directeur general, etc.). Exclude "
                "assistants/deputies/'office of'/'chief of staff'.\n"
                f"TITLES:\n{listing}\n\n"
                'Return ONLY JSON: {"results":[{"i":0,"match":true,"clean":"CFO","reason":"..."}, ...]} '
                "with one object per number."
            )
            try:
                async with sem:
                    out = await llm.chat_json(_CLASSIFY_SYS, user)
                arr = out.get("results") or out.get("items") or next(
                    (v for v in out.values() if isinstance(v, list)), [])
                verdicts: dict[int, dict] = {}
                for obj in arr:
                    if not isinstance(obj, dict):
                        continue
                    if isinstance(obj.get("matches"), list):   # qwen shape: {target, matches:[{i,match}]}
                        for m in obj["matches"]:
                            idx = m.get("i")
                            if isinstance(idx, int):
                                v = verdicts.setdefault(idx, {"match": False})
                                v["match"] = v["match"] or bool(m.get("match"))
                    else:                                       # standard shape: {i, match, clean, reason}
                        idx = obj.get("i")
                        if isinstance(idx, int):
                            verdicts[idx] = {"match": bool(obj.get("match")),
                                             "reason": obj.get("reason"), "clean": obj.get("clean")}
                for idx, v in verdicts.items():
                    if 0 <= idx < len(chunk):
                        title_cache[chunk[idx][0]] = {
                            "icp_title_match": v.get("match", False),
                            "reason": v.get("reason"), "title_clean": v.get("clean"),
                        }
                for k, _ in chunk:           # titles the model omitted -> unknown (not a fail)
                    title_cache.setdefault(k, None)
            except LLMUnavailable:
                for k, _ in chunk:
                    title_cache[k] = None

        await asyncio.gather(*(classify_chunk(c) for c in chunks))

    async def _batch_normalize(self, llm, cfg, leads: list[dict]) -> None:
        """One LLM call per ~8 deliverable leads -> gender, cleaned title (+plural), B2B/B2C,
        department, cleaned industry, physical_stores, force-fit industry, and an icebreaker.
        Best-effort; silent on LLM failure."""
        ff = cfg.forcefit_industries or []
        ff_line = (f"Force-fit industries (pick EXACTLY one per lead, or 'Fallback'): {ff}.\n" if ff else "")
        BATCH = 8
        chunks = [leads[i:i + BATCH] for i in range(0, len(leads), BATCH)]
        sem = asyncio.Semaphore(4)

        async def do(chunk):
            listing = "\n".join(
                f"{j}. name={l.get('first_name','')} {l.get('last_name','')}; title={l.get('title','')}; "
                f"company={l.get('company','')}; industry={l.get('industry','')}; "
                f"about={(l.get('description') or '')[:180]}"
                for j, l in enumerate(chunk))
            # Sub-industry options for the broad buckets present in this batch (Construction /
            # Manufacturing / Wholesale) so those leads get a specific category, not Fallback.
            sub_block = subindustry.prompt_block([l.get("industry", "") for l in chunk])
            user = (
                ff_line + "For each numbered B2B lead return normalized fields.\n" + listing + "\n" + sub_block + "\n"
                'Return {"results":[{"i":0,"gender":"male|female|unknown","title_clean":"short canonical title",'
                '"title_plural":"lowercase plural of the title","b2b_b2c":"B2B|B2C|unknown",'
                '"department":"e.g. Finance / Marketing / Operations","industry":"clean industry label",'
                '"physical_stores":"yes|no|unknown",'
                + ('"force_fit":"one of the force-fit industries or Fallback",' if ff else '')
                + ('"sub_industry":"the best-fitting sub-category (only for Construction/Manufacturing/Wholesale)",' if sub_block else '')
                + '"icebreaker":"one friendly, specific sentence referencing their company (no greeting)"}]}'
            )
            try:
                async with sem:
                    out = await llm.chat_json(_NORM_SYS, user)
            except LLMUnavailable:
                return
            arr = out.get("results") or out.get("items") or next(
                (v for v in out.values() if isinstance(v, list)), [])
            for obj in arr:
                idx = obj.get("i")
                if not (isinstance(idx, int) and 0 <= idx < len(chunk)):
                    continue
                l = chunk[idx]
                for k_src, k_dst in [("gender", "gender"), ("title_clean", "title_clean"),
                                     ("title_plural", "title_plural"), ("b2b_b2c", "b2b_b2c"),
                                     ("physical_stores", "physical_stores"), ("icebreaker", "icebreaker")]:
                    if obj.get(k_src):
                        l[k_dst] = obj[k_src]
                if obj.get("department") and not l.get("job_function"):
                    l["job_function"] = obj["department"]
                if obj.get("industry") and not l.get("industry"):
                    l["industry_clean"] = obj["industry"]
                if ff and obj.get("force_fit"):
                    l["force_fit_industry"] = obj["force_fit"]
                    l["target_industry"] = obj["force_fit"]
                # Validate the sub-category against the lead's own broad bucket (guard against the
                # LLM inventing one or cross-assigning), then store it.
                sub = (obj.get("sub_industry") or "").strip()
                if sub and sub in subindustry.sub_options(l.get("industry", "")):
                    l["industry_sub"] = sub

        await asyncio.gather(*(do(c) for c in chunks))
        # Force-fit is optional. Any lead the force-fit list didn't classify would be "Fallback" —
        # but if it's one of the broad buckets and we resolved a sub-category, use THAT as the Target
        # Industry instead of Fallback (Brent: cut the Construction/Manufacturing/Wholesale overflow).
        for l in leads:
            if not l.get("force_fit_industry"):
                l["force_fit_industry"] = "Fallback"
                l["target_industry"] = "Fallback"
            if (l.get("target_industry") or "Fallback") == "Fallback" and l.get("industry_sub"):
                l["target_industry"] = l["industry_sub"]

    def _apply_social_proof(self, cfg: RunConfig, leads: list[dict]) -> None:
        smap = {k.lower(): v for k, v in (cfg.social_proof_map or {}).items()}
        fb = cfg.social_proof_fallback or ""
        if not smap and not fb:
            return
        for l in leads:
            key = (l.get("force_fit_industry") or l.get("industry_clean") or l.get("industry") or "").lower()
            l["social_proof"] = smap.get(key, fb)

    def _finalize_score(self, cfg, lead, title_cache) -> None:
        title = lead.get("title") or ""
        lead["icp_prompt"] = cfg.nlp_icp or _icp_summary(cfg.filters)   # shown in the sheet's ICP Prompt col
        targets = cfg.filters.person.titles
        llm_match = None
        llm_reason = None
        llm_down = False
        if targets and title and not deterministic_title_match(title, targets):
            c = title_cache.get(normalize_title(title))
            if c is None:
                llm_down = True                       # LLM couldn't confirm -> Manual_Review, never auto-fail
            else:
                llm_match = bool(c.get("icp_title_match"))
                llm_reason = c.get("reason")
                if c.get("title_clean"):
                    lead["title_clean"] = c["title_clean"]
        res = score(lead_title=title, lead_country=lead.get("country"), filters=cfg.filters,
                    llm_title_match=llm_match, llm_fail_reason=llm_reason, llm_unavailable=llm_down)
        lead["icp_status"] = res.status.value
        lead["icp_check"] = res.check_cell
        lead["_passed"] = res.status is IcpStatus.PASSED
        lead["_manual"] = res.status is IcpStatus.MANUAL_REVIEW

        # non-commercial entity exclusion (Tim: drop associations/foundations/NGOs/advocacy)
        if cfg.exclude_associations and is_non_commercial_entity(lead.get("company") or ""):
            lead["_passed"] = False
            lead["_manual"] = False
            lead["icp_status"] = "failed"
            lead["icp_check"] = f"FAILED: non-commercial entity ('{lead.get('company','')}') — associations/foundations/NGOs excluded"
            return

        # "Only current role" enforcement + Title Match label (current/past)
        tm = title_match_label(targets, title, lead.get("headline", ""), cfg.filters.person.include_headline)
        lead["title_match"] = tm
        if cfg.filters.only_current_role and tm == "past" and lead["_passed"]:
            lead["_passed"] = False
            lead["_manual"] = True
            lead["icp_status"] = "manual_review"
            lead["icp_check"] = "MANUAL_REVIEW: title matched a PAST role, not current — needs confirmation"

        # Tenure / "new in role" — Blitz has no server-side filter; computed from job_start_date.
        # Always surface Time in Role; enforce only when cfg.enforce_tenure. Unknown start =
        # set-aside to Manual_Review (never silently dropped); too-long = Failed. Routes via the
        # existing Failed/Manual tabs (like only_current_role), so counts stay consistent on resume.
        from .tenure import tenure_days, time_in_role_label
        _tdays = tenure_days(lead.get("job_start_date"))
        lead["time_in_role"] = time_in_role_label(_tdays)
        if cfg.enforce_tenure and lead.get("_passed"):
            if _tdays is None:
                lead["_passed"] = False
                lead["_manual"] = True
                lead["icp_status"] = "manual_review"
                lead["icp_check"] = "MANUAL_REVIEW: no start date on file — Needs Tenure Confirmation"
            elif _tdays > cfg.tenure_max_days:
                lead["_passed"] = False
                lead["_manual"] = False
                lead["icp_status"] = "failed"
                lead["icp_check"] = f"FAILED: in role {lead['time_in_role']} (> {cfg.tenure_max_days}d — not new in role)"

    @staticmethod
    def _apply_company_cap(state: dict, leads: list[dict], cap: int) -> list[dict]:
        """Keep at most `cap` PASSED leads per company across the whole run, most senior + sendable
        first (Tim §4.5). Failed/Manual leads are untouched. The per-company counter lives in `state`
        so the cap holds across chunks (and survives resume). Over-cap passed leads are dropped."""
        from .colleagues import _level_rank
        counts: dict = state.setdefault("company_counts", {})
        passed = [l for l in leads if l.get("_passed")]
        others = [l for l in leads if not l.get("_passed")]
        # most valuable first: sendable, then seniority
        passed.sort(key=lambda l: (0 if l.get("sendable") else 1, _level_rank(l.get("job_level"))))
        kept: list[dict] = []
        for l in passed:
            key = (l.get("company_linkedin_url") or l.get("company") or "").lower()
            if not key:
                kept.append(l)
                continue
            if counts.get(key, 0) < cap:
                counts[key] = counts.get(key, 0) + 1
                kept.append(l)
            else:
                state["capped"] = state.get("capped", 0) + 1     # dropped: over the per-company cap
        return others + kept

    def _run_summary(self, job_id: str, cfg: RunConfig, state: dict, status: str) -> dict:
        """A human funnel of the run — written to the Run_Status tab (live + final) and the UI."""
        meta = _REGISTRY[job_id]
        f = meta.get("filtered", {})
        c = state.get("counts", {})
        passed_total = (c.get("ICP_Passed_With_Email", 0) + c.get("ICP_Passed_Without_Email", 0)
                        + c.get("Recovery_Not_Sendable", 0))
        return {
            "Run Status": status,
            # reflect the terminal state so a finished run doesn't report the last in-flight phase
            "Phase": "done" if status == "COMPLETE" else "cancelled" if status == "CANCELLED" else meta.get("phase", ""),
            "Goal": cfg.goal,
            "Chunks done": state.get("chunk", 0),
            "Fetched (raw leads)": state.get("collected", 0),
            "ICP passed (total)": passed_total,
            "Sendable (verified email)": c.get("ICP_Passed_With_Email", 0),
            "Catch-all (unverifiable domain)": state.get("catch_all", 0),
            "Passed - no/unverified email": c.get("ICP_Passed_Without_Email", 0) + c.get("Recovery_Not_Sendable", 0),
            "Manual review": c.get("Manual_Review", 0),
            "Failed ICP": c.get("ICP_Failed_With_Email", 0) + c.get("ICP_Failed_Without_Email", 0),
            "Blocklist domains loaded": f.get("blocklist_domains", 0),
            "Dropped - blocklist": f.get("blocked_domain", 0),
            "Dropped - client DNC domain": f.get("blocked_domain_dnc", 0),
            "Removed - client DNC email": f.get("blocked_email", 0),
            "Dropped - already used": f.get("skipped_used", 0),
            "Dropped - post-fetch filter": f.get("post_fetch_dropped", 0),
            "Dropped - per-company cap": state.get("capped", 0),
            "Sheet write errors (non-fatal — data safe in workbook)": state.get("sheet_errors", 0),
            "Tab counts": c,
            "run_id": job_id,
        }

    def _route(self, leads: list[dict]) -> dict[str, list[dict]]:
        buckets: dict[str, list[dict]] = {t: [] for t in [
            "ICP_Passed_With_Email", "ICP_Passed_Without_Email", "ICP_Failed_With_Email",
            "ICP_Failed_Without_Email", "Manual_Review", "Recovery_Not_Sendable"]}
        for lead in leads:
            has_email = bool(lead.get("email"))
            if lead.get("_manual"):
                tab = "Manual_Review"
            elif lead.get("_passed"):
                tab = ("ICP_Passed_With_Email" if lead.get("sendable")
                       else "Recovery_Not_Sendable" if has_email else "ICP_Passed_Without_Email")
            else:
                tab = "ICP_Failed_With_Email" if has_email else "ICP_Failed_Without_Email"
            lead["_tab_route"] = tab                    # surfaced in the sheet's _tab_route column
            buckets[tab].append(lead)
        return buckets

    async def _colleagues(self, cfg: RunConfig, passed: list[dict]) -> None:
        """Colleague enrichment for the chunk's sendable leads, run CONCURRENTLY (bounded by the
        Blitz + MV rate limiters) instead of one lead at a time."""
        if not passed:
            return
        mv = MillionVerifier()
        seen: set[str] = set()
        sem = asyncio.Semaphore(COLLEAGUE_CONCURRENCY)   # bound peak memory (staff pages are large)
        try:
            async with BlitzClient() as blitz:
                async def one(lead):
                    cu = lead.get("company_linkedin_url")
                    if not cu:
                        return
                    async with sem:
                        picks = await find_colleagues_for_lead(blitz, lead, cu, n=3, seen=seen)
                        picks = await enrich_and_verify(blitz, mv, picks, website=lead.get("website", ""))
                    for i, c in enumerate(picks[:4], start=1):
                        lead[f"colleague_{i}"] = c
                await asyncio.gather(*(one(l) for l in passed))
        finally:
            await mv.aclose()

manager = JobManager()
