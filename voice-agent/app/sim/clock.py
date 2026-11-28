"""Simulated clock. The data pack is a snapshot of Sat 2026-11-28 10:00 Europe/Berlin.

SIM_NOW sets the start time; the clock then runs forward in real time from process start, so a demo call at
SIM_NOW=2026-11-28T23:50 behaves like S02. Owner: lead (Team C may extend, keep the two functions).
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import app.config  # noqa: F401  loads voice-agent/.env so SIM_NOW is set

TZ = ZoneInfo("Europe/Berlin")
_START_WALL = time.monotonic()
_override: datetime | None = None


def _sim_start() -> datetime:
    raw = os.environ.get("SIM_NOW", "2026-11-28T10:00:00+01:00").strip()
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


def start_at(dt: datetime | str) -> None:
    """Restart the running clock at dt (it keeps moving forward in real time). Used by text chat / scenarios."""
    global _START_WALL, _override
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    os.environ["SIM_NOW"] = (dt if dt.tzinfo else dt.replace(tzinfo=TZ)).isoformat()
    _START_WALL = time.monotonic()
    _override = None


def set_now(dt: datetime | str | None) -> None:
    """Pin the clock (tests, scenario scripts). None returns to SIM_NOW + elapsed time."""
    global _override
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    _override = dt if (dt is None or dt.tzinfo) else dt.replace(tzinfo=TZ)


def now() -> datetime:
    if _override is not None:
        return _override.astimezone(TZ)
    return (_sim_start() + timedelta(seconds=time.monotonic() - _START_WALL)).astimezone(TZ)


def now_iso() -> str:
    return now().isoformat(timespec="seconds")
