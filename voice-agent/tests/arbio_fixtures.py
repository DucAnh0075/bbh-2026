"""Shared fixtures for Team B tests (import with `from tests.arbio_fixtures import *`)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import pytest

from app.arbio import state, store
from app.sim import clock

S06_NOW = "2026-11-28T10:12:00+01:00"
S06_AFTER_PARTNER = "2026-11-28T10:25:00+01:00"
S02_NOW = "2026-11-28T23:52:00+01:00"
HOFFMANN_PHONE = "+49 171 39200 81"
OKAFOR_PHONE = "+234 000 789 3990"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def fresh_state():
    state.reset()
    yield
    state.reset()
    clock.set_now(None)


@pytest.fixture
def at():
    """at("2026-11-28T10:12") pins the simulated clock."""
    def _set(iso: str) -> None:
        clock.set_now(iso if "+" in iso else iso + "+01:00")
    return _set


class NotifySpy:
    def __init__(self) -> None:
        self.sms: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []

    async def send_sms(self, to, text, to_role="guest"):
        self.sms.append({"to": to, "text": text, "to_role": to_role})
        return {"ok": True, "mode": "simulated", "channel": "sms", "to_role": to_role, "to": to, "sid": None,
                "reply": None, "error": None}

    async def place_call(self, to_role, purpose, script, person_name=None):
        self.calls.append({"to_role": to_role, "purpose": purpose, "script": script, "person_name": person_name})
        return {"ok": True, "mode": "simulated", "channel": "call", "to_role": to_role, "to": None, "sid": None,
                "reply": f"{person_name or to_role}: OK", "error": None}


@pytest.fixture
def spy(monkeypatch):
    s = NotifySpy()
    from app.brain import tools
    monkeypatch.setattr(tools.notify, "send_sms", s.send_sms)
    monkeypatch.setattr(tools.notify, "place_call", s.place_call)
    return s


def secrets_in(obj: Any) -> list[str]:
    """Every access / key box / door code that appears in obj (as text)."""
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return [s for s in store.data().secrets if re.search(rf"(?<!\d){re.escape(s)}(?!\d)", text)]
