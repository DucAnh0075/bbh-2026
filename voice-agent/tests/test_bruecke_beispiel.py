"""/api/pipeline/* im Beispielmodus (INTEGRATION.md §5). Owner: Session 2."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import bruecke
from app.bruecke_beispiel import BEISPIEL_DIR, Beispiel

LISTE = {"id", "titel", "fallart", "objekt", "status", "stufe", "wohnung", "gast", "dringlichkeit", "weg",
         "offene_tickets", "freigaben_offen"}
TICKET = {"id", "abteilung", "an", "aktion", "ergebnis", "frist", "status", "arbeitsstand", "rueckbau", "grund",
          "betrag_eur", "freigabe", "geaendert", "kinder"}
STATUS = {"offen", "wartet_freigabe", "wartet_beruhigung", "ausgefuehrt", "erledigt", "zurueckgezogen", "blockiert"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PIPELINE", "aus")
    monkeypatch.setattr(bruecke, "_BEISPIEL", Beispiel())
    app = FastAPI()
    app.include_router(bruecke.router)
    return TestClient(app)


def test_status_und_modus(client):
    r = client.get("/api/pipeline")
    assert r.status_code == 200
    assert r.json()["modus"] == "beispiel"
    assert r.headers["X-Pipeline-Modus"] == "beispiel"


def test_vorgang_1_ist_die_beispieldatei(client):
    soll = json.loads((BEISPIEL_DIR / "vorgang.json").read_text(encoding="utf-8"))
    assert client.get("/api/pipeline/vorgang/1").json() == soll
    assert client.get("/api/pipeline/vorgang/99").status_code == 404
    assert "fehler" in client.get("/api/pipeline/vorgang/99").json()


def test_liste_hat_genau_die_felder(client):
    liste = client.get("/api/pipeline/vorgaenge").json()
    assert [v["id"] for v in liste] == [1, 2]
    for v in liste:
        assert set(v) == LISTE
        assert set(v["weg"]) == {"aktuell"}
    eins = liste[0]
    assert eins["weg"]["aktuell"] == "reparatur_jetzt"
    assert eins["offene_tickets"] == 2  # Auftrag und Rückgabe ausgeführt, Rest erledigt/zurückgezogen
    assert liste[1]["freigaben_offen"][0]["ticket_id"] == "V2/handwerker/auftrag#1"


def test_tickets_haben_vertragsform(client):
    for vid in (1, 2):
        v = client.get(f"/api/pipeline/vorgang/{vid}").json()
        stapel = list(v["tickets"])
        while stapel:
            t = stapel.pop()
            assert TICKET <= set(t), t["id"]
            assert t["status"] in STATUS
            stapel += t["kinder"]


def test_abteilung(client):
    hw = client.get("/api/pipeline/abteilung/handwerker").json()
    assert {t["id"] for t in hw} >= {"V1/handwerker/auftrag#1", "V1/handwerker/rueckgabe#1", "V2/handwerker/auftrag#1"}
    assert all({"vorgang_id", "vorgang_titel"} <= set(t) for t in hw)
    lead = client.get("/api/pipeline/abteilung/lead_objektbetreuung").json()
    assert [t["id"] for t in lead] == ["V2/handwerker/auftrag#1"]  # wartet bei ihr auf Freigabe
    assert client.get("/api/pipeline/abteilung/niemand").json() == []


def test_gast_sieht_nur_seins(client):
    g = client.get("/api/pipeline/gast/rsv-mini00000001").json()
    assert [v["titel"] for v in g["vorgaenge"]] == ["Dusche kalt"]
    assert set(g["vorgaenge"][0]) == {"titel", "status", "naechster_schritt", "naechstes_update"}
    assert g["nachrichten"][0]["text"] == "Handwerker kommt heute, kein Umzug"
    assert g["nachrichten"][0]["version"] == 3
    text = json.dumps(g, ensure_ascii=False)
    for verboten in ("handwerker/", "betrag", "finanzen", "abteilung"):
        assert verboten not in text
    assert client.get("/api/pipeline/gast/rsv-unbekannt").json()["vorgaenge"] == []


def test_finanzen_lager_waechter_protokoll(client):
    f = client.get("/api/pipeline/finanzen").json()
    assert f["summe"] == {"zugesagt_eur": 180, "gebucht_eur": 95}
    assert all("vorgang_id" in b for b in f["buchungen"])
    lager = client.get("/api/pipeline/lager").json()
    assert lager["bestand"]["Mischbatterie"] == 1
    assert lager["bewegungen"][0]["ticket"] == "V1/lager/entnahme#1"
    w = client.get("/api/pipeline/waechter").json()
    assert {"art", "wohnung", "erkannt_um", "unentdeckt_seit", "vorgang_id"} <= set(w[0])
    p = client.get("/api/pipeline/protokoll").json()
    assert p["zeilen"][0] == {"nr": 1, "zeit": "09:00", "art": "EINGANG", "text": "Gast M1: Dusche nur kalt",
                              "vorgang_id": 1}
    ab = client.get("/api/pipeline/protokoll", params={"seit": p["naechste"] - 1}).json()
    assert len(ab["zeilen"]) == 1 and ab["naechste"] == p["naechste"]


def test_erledigt_und_zuruecksetzen(client):
    r = client.post("/api/pipeline/ticket/erledigt", json={"id": "V1/handwerker/rueckgabe#1", "absender": "Lager"})
    assert r.status_code == 200 and r.json()["ticket"]["status"] == "erledigt"
    assert client.get("/api/pipeline/vorgaenge").json()[0]["offene_tickets"] == 1
    client.post("/api/pipeline/zuruecksetzen")
    assert client.get("/api/pipeline/vorgaenge").json()[0]["offene_tickets"] == 2


def test_freigeben_bucht_obligo(client):
    r = client.post("/api/pipeline/ticket/freigeben",
                    json={"id": "V2/handwerker/auftrag#1", "absender": "Lead OB", "betrag_eur": 570})
    t = r.json()["ticket"]
    assert t["status"] == "ausgefuehrt" and t["freigabe"]["von"] == "Lead OB"
    v2 = client.get("/api/pipeline/vorgang/2").json()
    assert v2["freigaben_offen"] == [] and v2["finanzen"]["zugesagt_eur"] == 570
    again = client.post("/api/pipeline/ticket/freigeben", json={"id": "V2/handwerker/auftrag#1", "absender": "x"})
    assert again.status_code == 400


def test_ablehnen_zieht_zurueck(client):
    r = client.post("/api/pipeline/ticket/ablehnen",
                    json={"id": "V2/handwerker/auftrag#1", "absender": "Lead OB", "text": "zu teuer"})
    t = r.json()["ticket"]
    assert t["status"] == "zurueckgezogen" and "zu teuer" in t["grund"]
    assert t["kinder"][0]["status"] == "zurueckgezogen"


def test_fehler_sind_text(client):
    assert client.post("/api/pipeline/ticket/erledigt", json={"id": "V9/gibt/es/nicht#1"}).status_code == 404
    assert client.post("/api/pipeline/ticket/kaputt", json={"id": "x"}).status_code == 404
    r = client.post("/api/pipeline/signal", json={"text": "ohne Absender"})
    assert r.status_code == 400 and "fehler" in r.json()
    bad = client.post("/api/pipeline/fakt", content=b"kein json", headers={"content-type": "application/json"})
    assert bad.status_code == 400


def test_signal_fakt_uhr(client):
    s = client.post("/api/pipeline/signal", json={"quelle": "chat", "absender": "Gast M1", "rolle": "gast",
                                                  "text": "Danke!", "vorgang_id": 1}).json()
    assert s["zeilen"][0]["art"] == "EINGANG" and s["vorgang_ids"] == [1]
    f = client.post("/api/pipeline/fakt", json={"vorgang_id": 1, "fakt": "teil_im_lager", "wert": "ja",
                                                "rolle": "lager", "absender": "Lager"}).json()
    assert f["eintrag"]["nr"] == 4
    u = client.post("/api/pipeline/uhr", json={"plus_minuten": 30}).json()
    assert u["jetzt"].startswith("2026-12-03T12:30")
    assert client.post("/api/pipeline/uhr", json={}).status_code == 400


def test_strom_meldet_sich(client):
    with client.stream("GET", "/api/pipeline/strom", params={"once": True}) as r:
        text = "".join(r.iter_text())
    assert text.startswith("retry: 2000") and "verbunden" in text


def test_klick_sendet_ereignis(client):
    import asyncio

    async def lauf():
        q = bruecke.HUB.abonnieren()
        try:
            bruecke.HUB.senden([{"art": "ticket", "vorgang_id": 1}])
            return await asyncio.wait_for(q.get(), 1)
        finally:
            bruecke.HUB.abbestellen(q)

    e = asyncio.run(lauf())
    assert e["art"] == "ticket" and e["vorgang_id"] == 1 and e["seq"] >= 1


def test_server_bindet_router_ein(monkeypatch):
    from app.server import app

    monkeypatch.setenv("PIPELINE", "aus")
    r = TestClient(app).get("/api/pipeline/vorgaenge")
    assert r.status_code == 200 and r.json()[0]["id"] == 1


def test_uhr_meldet_sich_im_strom(client):
    import asyncio

    async def lauf():
        q = bruecke.HUB.abonnieren()
        try:
            await asyncio.to_thread(client.post, "/api/pipeline/uhr", json={"plus_minuten": 5})
            return await asyncio.wait_for(q.get(), 2)
        finally:
            bruecke.HUB.abbestellen(q)

    e = asyncio.run(lauf())
    assert e["art"] == "uhr" and e["jetzt"].startswith("2026-12-03T12:05")


def test_gastnachricht_mit_ticket(client):
    n = client.get("/api/pipeline/gast/rsv-mini00000001").json()["nachrichten"][0]
    assert n["ticket"] == "V1/gaestekommunikation/gast_info/rsv-mini00000001#1.v3"
    assert "gesendet_um" in n


def test_szenario_gibt_es_im_beispielmodus_nicht(client):
    assert client.get("/api/pipeline/szenario").status_code == 404
    assert client.post("/api/pipeline/szenario", json={"name": "dusche", "schritt": True}).status_code == 404
