"""Persistent storage (SQLAlchemy) — SQLite locally, Supabase Postgres in production.

Switching to Supabase is just setting DATABASE_URL to the Supabase Postgres connection string
(Supabase dashboard → Project Settings → Database → Connection string → URI). Tables are created
automatically on startup. Stores: presets, run history, used-lead memory, company-enrich cache.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from sqlalchemy import JSON, BigInteger, Column, Float, Integer, String, Text, create_engine, select
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import get_settings

Base = declarative_base()


class Preset(Base):
    __tablename__ = "presets"
    name = Column(String(200), primary_key=True)
    filters = Column(JSON, nullable=False)
    updated_at = Column(Float, default=time.time)


class Setting(Base):
    """Admin-configured fallback for env-var settings (Settings screen, Phase 4). Env vars always
    win when non-blank — see config.get_effective_settings()."""
    __tablename__ = "settings"
    key = Column(String(100), primary_key=True)
    value = Column(Text, default="")
    updated_at = Column(Float, default=time.time)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(120), unique=True, index=True, nullable=False)
    password_hash = Column(String(200), nullable=False)
    role = Column(String(20), default="member")  # "admin" | "member"
    active = Column(Integer, default=1)  # bool as int for cross-DB (SQLite/Postgres) simplicity
    created_at = Column(Float, default=time.time)


class Session(Base):
    __tablename__ = "sessions"
    token = Column(String(64), primary_key=True)
    user_id = Column(Integer, index=True, nullable=False)
    created_at = Column(Float, default=time.time)
    expires_at = Column(Float, nullable=False)


class UsedLead(Base):
    __tablename__ = "used_leads"
    id = Column(Integer, primary_key=True, autoincrement=True)
    client = Column(String(120), index=True, nullable=False)
    url = Column(String(400), index=True, nullable=False)
    email = Column(String(320), default="")
    campaign = Column(String(250), default="")
    date = Column(String(20), default="")


class Run(Base):
    __tablename__ = "runs"
    id = Column(String(20), primary_key=True)
    status = Column(String(20), index=True)
    phase = Column(String(20))
    goal = Column(Integer)
    collected = Column(Integer, default=0)
    processed = Column(Integer, default=0)
    location = Column(Text, default="")
    error = Column(Text, default="")
    counts = Column(JSON, default=dict)
    summary = Column(JSON, default=dict)
    config = Column(JSON, default=dict)
    created_at = Column(Float, default=time.time)
    updated_at = Column(Float, default=time.time)


class CompanyCache(Base):
    __tablename__ = "company_cache"
    company_linkedin_url = Column(String(400), primary_key=True)
    data = Column(JSON, default=dict)          # full company payload (industry, employees, hq, desc, keywords…)
    fetched_at = Column(Float, default=time.time)


class DomainCache(Base):
    """domain -> resolve result (method/url/name + suggestion evidence). Lets a re-run of the same
    domain list return instantly instead of re-hitting Blitz (which is capped at 5 rps). `version`
    invalidates cached entries when the resolver logic improves."""
    __tablename__ = "domain_cache"
    domain = Column(String(300), primary_key=True)
    data = Column(JSON, default=dict)
    version = Column(Integer, default=0)
    fetched_at = Column(Float, default=time.time)


_engine = None
_Session = None


def _make_engine():
    s = get_settings()
    url = s.database_url
    if url.startswith("sqlite"):
        Path("data").mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    # Postgres / Supabase — pool_pre_ping avoids stale connections
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800)


def init_db() -> None:
    global _engine, _Session
    if _engine is None:
        _engine = _make_engine()
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
        Base.metadata.create_all(_engine)


@contextmanager
def session():
    if _Session is None:
        init_db()
    s = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


# ---------------------------------------------------------------- presets
def preset_list() -> list[str]:
    with session() as s:
        return sorted(r[0] for r in s.execute(select(Preset.name)).all())


def preset_get(name: str) -> Optional[dict]:
    with session() as s:
        row = s.get(Preset, name)
        return dict(row.filters) if row else None


def preset_save(name: str, filters: dict) -> None:
    with session() as s:
        row = s.get(Preset, name)
        if row:
            row.filters = filters
            row.updated_at = time.time()
        else:
            s.add(Preset(name=name, filters=filters, updated_at=time.time()))


def preset_delete(name: str) -> bool:
    with session() as s:
        row = s.get(Preset, name)
        if not row:
            return False
        s.delete(row)
        return True


# ---------------------------------------------------------------- settings
def setting_get_all() -> dict[str, str]:
    with session() as s:
        rows = s.execute(select(Setting)).scalars().all()
        return {r.key: r.value or "" for r in rows}


def settings_set_many(values: dict[str, str]) -> None:
    with session() as s:
        for key, value in values.items():
            row = s.get(Setting, key)
            if row:
                row.value = value
                row.updated_at = time.time()
            else:
                s.add(Setting(key=key, value=value, updated_at=time.time()))


# ---------------------------------------------------------------- users & sessions
def users_count() -> int:
    with session() as s:
        return len(s.execute(select(User.id)).all())


def user_create(username: str, password_hash: str, role: str = "member") -> dict:
    with session() as s:
        row = User(username=username, password_hash=password_hash, role=role, active=1)
        s.add(row)
        s.flush()
        return {"id": row.id, "username": row.username, "role": row.role, "active": bool(row.active)}


def user_get_by_username(username: str) -> Optional[dict]:
    with session() as s:
        row = s.execute(select(User).where(User.username == username)).scalars().first()
        if not row:
            return None
        return {"id": row.id, "username": row.username, "password_hash": row.password_hash,
                "role": row.role, "active": bool(row.active)}


def user_get(user_id: int) -> Optional[dict]:
    with session() as s:
        row = s.get(User, user_id)
        if not row:
            return None
        return {"id": row.id, "username": row.username, "password_hash": row.password_hash,
                "role": row.role, "active": bool(row.active)}


def user_list() -> list[dict]:
    with session() as s:
        rows = s.execute(select(User).order_by(User.created_at.asc())).scalars().all()
        return [{"id": r.id, "username": r.username, "role": r.role, "active": bool(r.active),
                 "created_at": r.created_at} for r in rows]


def user_set_active(user_id: int, active: bool) -> bool:
    with session() as s:
        row = s.get(User, user_id)
        if not row:
            return False
        row.active = 1 if active else 0
        return True


def user_set_role(user_id: int, role: str) -> bool:
    with session() as s:
        row = s.get(User, user_id)
        if not row:
            return False
        row.role = role
        return True


def user_set_password_hash(user_id: int, password_hash: str) -> bool:
    with session() as s:
        row = s.get(User, user_id)
        if not row:
            return False
        row.password_hash = password_hash
        return True


def session_create(token: str, user_id: int, expires_at: float) -> None:
    with session() as s:
        s.add(Session(token=token, user_id=user_id, created_at=time.time(), expires_at=expires_at))


def session_get(token: str) -> Optional[dict]:
    with session() as s:
        row = s.get(Session, token)
        if not row:
            return None
        return {"token": row.token, "user_id": row.user_id, "expires_at": row.expires_at}


def session_delete(token: str) -> bool:
    with session() as s:
        row = s.get(Session, token)
        if not row:
            return False
        s.delete(row)
        return True


# ---------------------------------------------------------------- used-lead memory
def used_load(client: str) -> dict[str, dict]:
    with session() as s:
        rows = s.execute(select(UsedLead).where(UsedLead.client == client)).scalars().all()
        out: dict[str, dict] = {}
        for r in rows:
            if r.url and r.url not in out:
                out[r.url] = {"campaign": r.campaign, "date": r.date, "email": r.email}
        return out


def used_record(client: str, rows: list[dict], campaign: str, date: str) -> int:
    n = 0
    with session() as s:
        for r in rows:
            url = (r.get("linkedin_url") or "").lower()
            if url and not r.get("used_in"):
                s.add(UsedLead(client=client, url=url, email=r.get("email", ""),
                               campaign=campaign, date=date))
                n += 1
    return n


# ---------------------------------------------------------------- runs
def _reset_engine() -> None:
    """Drop the (possibly dead) connection pool so the next call reconnects fresh."""
    global _engine, _Session
    try:
        if _engine is not None:
            _engine.dispose()
    except Exception:  # noqa: BLE001
        pass
    _engine = None
    _Session = None


def run_upsert(meta: dict) -> None:
    """Persist a run's state. Retries with a fresh connection so a transient DB blip (e.g. a
    Supabase connection-limit drop) doesn't silently lose the run from history."""
    for attempt in range(3):
        try:
            with session() as s:
                row = s.get(Run, meta["id"])
                if row is None:
                    row = Run(id=meta["id"], created_at=time.time())
                    s.add(row)
                row.status = meta.get("status")
                row.phase = meta.get("phase")
                row.goal = meta.get("goal")
                row.collected = meta.get("collected", 0)
                row.processed = meta.get("processed", 0)
                row.location = meta.get("location", "")
                row.error = meta.get("error", "")
                row.counts = meta.get("counts", {})
                row.summary = meta.get("summary", {})
                row.config = meta.get("config", {})
                row.updated_at = time.time()
            return
        except Exception:  # noqa: BLE001 — transient connection error; reconnect + retry
            _reset_engine()
            if attempt < 2:
                time.sleep(0.4 * (attempt + 1))


def run_mark(run_id: str, status: str, note: str = "") -> bool:
    """Force a run to a terminal status (used to cancel a run whose process is gone / a zombie)."""
    try:
        with session() as s:
            row = s.get(Run, run_id)
            if row is None or row.status in ("done", "error", "cancelled"):
                return False
            row.status = status
            row.phase = status
            if note:
                row.error = note
            row.updated_at = time.time()
        return True
    except Exception:  # noqa: BLE001
        _reset_engine()
        return False


def runs_nonterminal() -> list[dict]:
    """Runs that should be resumed-or-cancelled on startup: those left mid-flight by a prior process,
    PLUS 'error' runs (a transient API blip may have killed one) — resume replays from the checkpoint,
    so if the error was permanent it simply errors again; if transient, it finishes."""
    try:
        with session() as s:
            rows = s.execute(
                select(Run).where(Run.status.in_(["running", "queued", "cancelling", "error"]))
            ).scalars().all()
            return [{"id": r.id, "status": r.status, "config": r.config or {}, "goal": r.goal,
                     "phase": r.phase, "collected": r.collected, "processed": r.processed,
                     "counts": r.counts or {}, "summary": r.summary or {}, "location": r.location}
                    for r in rows]
    except Exception:  # noqa: BLE001
        _reset_engine()
        return []


def reconcile_stale_runs() -> int:
    """On startup, any run still 'running'/'queued'/'cancelling' is stale — its in-memory task died
    with the previous process (checkpoints are ephemeral across a redeploy). Mark them cancelled so
    they don't linger as phantom 'running' rows in history. Returns how many were healed."""
    healed = 0
    try:
        with session() as s:
            rows = s.execute(
                select(Run).where(Run.status.in_(["running", "queued", "cancelling"]))
            ).scalars().all()
            for r in rows:
                r.status = "cancelled"
                r.phase = "cancelled"
                r.error = r.error or "interrupted by a server restart"
                r.updated_at = time.time()
                healed += 1
    except Exception:  # noqa: BLE001 — never let cleanup break startup
        _reset_engine()
    return healed


def run_rec(run_id: str) -> Optional[dict]:
    """Full record incl. config — used to rebuild a run's in-memory state for on-demand resume."""
    with session() as s:
        r = s.get(Run, run_id)
        if not r:
            return None
        return {"id": r.id, "config": r.config or {}, "goal": r.goal, "phase": r.phase,
                "collected": r.collected, "processed": r.processed, "counts": r.counts or {},
                "summary": r.summary or {}, "location": r.location, "status": r.status}


def run_get(run_id: str) -> Optional[dict]:
    with session() as s:
        r = s.get(Run, run_id)
        if not r:
            return None
        counts = r.counts or {}
        return {"id": r.id, "status": r.status, "phase": r.phase, "goal": r.goal,
                "collected": r.collected, "processed": r.processed, "location": r.location,
                "error": r.error, "counts": counts, "summary": r.summary,
                "delivered": counts.get("Sendable", 0),
                "campaign": (r.config or {}).get("campaign_name", "")}


def run_list(limit: int = 50) -> list[dict]:
    with session() as s:
        rows = s.execute(select(Run).order_by(Run.created_at.desc()).limit(limit)).scalars().all()
        return [{"id": r.id, "status": r.status, "goal": r.goal, "counts": r.counts,
                 "location": r.location, "created_at": r.created_at, "updated_at": r.updated_at,
                 "campaign": (r.config or {}).get("campaign_name", ""), "summary": r.summary}
                for r in rows]


# ---------------------------------------------------------------- company cache
def company_cache_get(url: str, ttl_days: int = 90) -> Optional[dict]:
    with session() as s:
        r = s.get(CompanyCache, url)
        if r and (time.time() - (r.fetched_at or 0)) < ttl_days * 86400:
            return dict(r.data or {})
        return None


def company_cache_put(url: str, data: dict) -> None:
    with session() as s:
        r = s.get(CompanyCache, url)
        if r is None:
            r = CompanyCache(company_linkedin_url=url)
            s.add(r)
        r.data = data
        r.fetched_at = time.time()


# ---------------------------------------------------------------- domain resolve cache (batched)
def domain_cache_get_many(domains: list[str], version: int, ttl_days: int = 60) -> dict:
    """Return {domain: data} for cached domains matching the current resolver version and TTL.
    ONE query for the whole batch — callers run it via asyncio.to_thread so the event loop stays free."""
    if not domains:
        return {}
    out: dict[str, dict] = {}
    now = time.time()
    with session() as s:
        rows = s.execute(select(DomainCache).where(DomainCache.domain.in_(list(domains)))).scalars().all()
        for r in rows:
            if r.version == version and (now - (r.fetched_at or 0)) < ttl_days * 86400:
                out[r.domain] = dict(r.data or {})
    return out


def domain_cache_put_many(items: list[tuple[str, dict]], version: int) -> None:
    """Upsert a batch of {domain: data}. One session for the whole batch (off the event loop)."""
    if not items:
        return
    now = time.time()
    with session() as s:
        for domain, data in items:
            r = s.get(DomainCache, domain)
            if r is None:
                r = DomainCache(domain=domain)
                s.add(r)
            r.data = data
            r.version = version
            r.fetched_at = now
