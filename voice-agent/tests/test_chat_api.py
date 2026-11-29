"""Tests für Live-AI-Chat-API (/api/chat/*) und notify_person -> Pipeline-Brücke."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import bruecke, chat
from app.brain import tools
from app.context import CallContext
from tests.arbio_fixtures import *  # noqa: F401,F403
from tests.arbio_fixtures import HOFFMANN_PHONE, S06_NOW, run


class _FakeModels:
    def __init__(self, reply: str = "Ich kümmere mich sofort darum.") -> None:
        self.reply = reply
        self.calls: list[dict] = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        part = SimpleNamespace(text=self.reply, thought=False, function_call=None)
        content = SimpleNamespace(parts=[part])
        return SimpleNamespace(candidates=[SimpleNamespace(content=content)])


def _client(monkeypatch, reply: str = "Ich habe die Hausverwaltung informiert.") -> TestClient:
    chat.reset()
    fake = SimpleNamespace(aio=SimpleNamespace(models=_FakeModels(reply)))
    monkeypatch.setattr("app.textmode.make_client", lambda api_key=None: fake)
    app = FastAPI()
    app.include_router(chat.router)
    return TestClient(app)


def test_chat_start_and_send_known_guest(monkeypatch, at):
    at(S06_NOW)
    c = _client(monkeypatch, "Oh je, ich melde die Heizung direkt.")
    r1 = c.post("/api/chat/start", json={"guest": "rsv-20f03ee86992"})
    assert r1.status_code == 200, r1.json()
    d1 = r1.json()
    assert d1["ok"] and d1["verified"] and d1["guest"] == "Markus Hoffmann"
    assert "Clara von Arbio" in d1["greeting"]

    r2 = c.post("/api/chat/send", json={"call_id": d1["call_id"], "text": "Die Heizung ist aus."})
    assert r2.status_code == 200, r2.json()
    d2 = r2.json()
    assert d2["ok"] and d2["call_id"] == d1["call_id"]
    assert "Heizung" in d2["reply"]

    r3 = c.post("/api/chat/end", json={"call_id": d1["call_id"]})
    assert r3.status_code == 200 and r3.json()["ok"]


def test_chat_send_auto_starts_for_unknown_guest(monkeypatch, at):
    at(S06_NOW)
    c = _client(monkeypatch, "Hallo! Nennen Sie mir gerne kurz Ihren Namen und Ihre Wohnung.")
    r = c.post("/api/chat/send", json={"guest": "unknown-de", "text": "hallo"})
    assert r.status_code == 200, r.json()
    d = r.json()
    assert d["ok"] and d["call_id"] and d["greeting"] and "Namen" in d["reply"]


def test_chat_send_requires_text(monkeypatch):
    c = _client(monkeypatch)
    r = c.post("/api/chat/send", json={"text": "   "})
    assert r.status_code == 400


def test_notify_person_building_management_creates_pipeline_case(monkeypatch, spy, at):
    import pytest

    pytest.importorskip("pipeline.kern")
    from app.bruecke_echt import Echt

    monkeypatch.setenv("PIPELINE", "an")
    at(S06_NOW)
    e = Echt()
    bruecke.setze_echt(e)
    try:
        ctx = CallContext(channel="text", caller_number=HOFFMANN_PHONE)
        run(tools.prepare_call(ctx))
        res = run(tools.dispatch("notify_person", {
            "role": "building_management",
            "message": "Heizung in Hofgarten Family 7 ist ausgefallen",
        }, ctx))
        assert res["ok"] and "plan" in res
        vids = e.vorgaenge_des_anrufs(ctx.call_id)
        assert vids and e.p.vorgaenge[vids[0]].fallart == "gebaeude"
    finally:
        bruecke.setze_echt(None)
        monkeypatch.setenv("PIPELINE", "aus")
