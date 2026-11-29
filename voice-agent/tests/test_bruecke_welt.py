"""Reiter „Wohnungen“: GET /api/pipeline/welt (app/bruecke_welt.py).

Prüft, dass jede Datei des Arbio-Datenpakets in der Oberfläche ankommt (Vollständigkeit) und dass kein
Geheimnis durchrutscht: keine Zugangscodes, keine WLAN-Passwörter, auch nicht aus Fließtext.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("pipeline.kern")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import bruecke  # noqa: E402
from app.bruecke_echt import Echt  # noqa: E402
from app.bruecke_welt import _sauber  # noqa: E402
from tests.arbio_fixtures import *  # noqa: F401,F403,E402
from tests.arbio_fixtures import S06_NOW  # noqa: E402


@pytest.fixture
def client(monkeypatch, spy, at):
    monkeypatch.setenv("PIPELINE", "an")
    at(S06_NOW)
    e = Echt()
    bruecke.setze_echt(e)
    app = FastAPI()
    app.include_router(bruecke.router)
    yield TestClient(app), e
    bruecke.setze_echt(None)
    monkeypatch.setenv("PIPELINE", "aus")


def test_sauber_maskiert_kennwoerter_im_fliesstext():
    assert "Neukoelln2020" not in _sauber("WLAN **Kanalblick-12** Passwort: **Neukoelln2020** Router")
    assert _sauber("the code is ABCD12") == "the code is ••••"
    assert "4471" not in _sauber("Key box code: 4471# in the bike room")
    # normale Sätze mit „code“ bleiben lesbar
    assert _sauber("Type your code on the small keypad") == "Type your code on the small keypad"


def test_welt_zeigt_jede_datei_des_pakets(client):
    c, e = client
    r = c.get("/api/pipeline/welt")
    assert r.status_code == 200
    d = r.json()
    welt = e.p.welt
    z = d["zahlen"]
    assert z["wohnungen"] == len(welt.wohnungen) == len(d["wohnungen"])
    assert z["situationen"] == len(welt.situationen) == len(d["situationen"])
    assert len(d["personen"]) == len(welt.personen)
    assert len(d["mails"]) == len(welt.mails)
    # Jede Situation hängt an mindestens einer Wohnung, jede Wohnung zeigt ihre Situationen.
    for s in d["situationen"]:
        assert s["wohnungen"], s["id"]
        for wid in s["wohnungen"]:
            assert s["id"] in next(w for w in d["wohnungen"] if w["id"] == wid)["situationen"]
    # Lexikon je Wohnung: Wissen, Plan, Check-in, Ausstattung kommen an.
    assert sum(len(w["wissen"]) for w in d["wohnungen"]) > 0
    assert sum(len(w["plan"]) for w in d["wohnungen"]) == len(welt.auftraege)
    assert all(w["check_in"] for w in d["wohnungen"])
    assert any(w["ausstattung"] for w in d["wohnungen"])


def test_welt_ohne_geheimnisse(client):
    c, e = client
    text = json.dumps(c.get("/api/pipeline/welt").json(), ensure_ascii=False)
    lecks = sorted(g for g in set(e.p.welt.geheimnisse.values()) if len(g) >= 4 and g in text)
    assert lecks == []


def test_mails_landen_bei_der_richtigen_wohnung(client):
    c, _ = client
    d = c.get("/api/pipeline/welt").json()
    for m in d["mails"]:
        betroffen = [w["name"] for w in d["wohnungen"] if m["id"] in w["mails"]]
        if "Vorderhaus" in (m["betreff"] or ""):
            # Wartung der Zentralheizung im Vorderhaus: beide Wohnungen im Vorderhaus, keine im Hinterhaus (S04).
            assert len(betroffen) == 2 and all("Front building" in (w["lage"] or "")
                                                for w in d["wohnungen"] if w["name"] in betroffen)


def test_welt_im_beispielmodus_404(monkeypatch):
    monkeypatch.setenv("PIPELINE", "aus")
    bruecke.setze_echt(None)
    app = FastAPI()
    app.include_router(bruecke.router)
    assert TestClient(app).get("/api/pipeline/welt").status_code == 404
