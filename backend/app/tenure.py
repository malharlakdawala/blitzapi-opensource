"""Tenure / "new in role" helpers.

Blitz has NO server-side tenure filter, so we compute it per-lead from `job_start_date`
(mirrors Brent). Handles the ISO / YYYY-MM / YYYY / "Mon YYYY" forms Blitz emits.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional


def _parse(s: str) -> Optional[datetime]:
    s = s.strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        pass
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y", "%b %Y", "%B %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except Exception:  # noqa: BLE001
            continue
    return None


def tenure_days(start_date, now: Optional[datetime] = None) -> Optional[int]:
    """Days in current role. None when blank/unparseable (caller treats None as 'unknown')."""
    if not isinstance(start_date, str) or not start_date.strip():
        return None
    dt = _parse(start_date)
    if dt is None:
        return None
    now = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0, (now - dt).days)


def time_in_role_label(days: Optional[int]) -> str:
    if days is None:
        return ""
    if days < 30:
        return f"{days} day{'s' if days != 1 else ''}"
    if days < 365:
        m = max(1, round(days / 30))
        return f"{m} month{'s' if m != 1 else ''}"
    y = days / 365
    return f"{y:.1f} years" if y < 10 else f"{int(y)} years"
