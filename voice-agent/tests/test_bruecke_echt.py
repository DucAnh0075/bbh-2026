"""Brücke gegen die echte Ticket-Pipeline (backend/, ab Tag `faden`). Owner: Session 2.

Läuft nur, wenn das Backend mit Kern installiert ist (`pip install -e ../backend`), sonst übersprungen.
Welt ist das Datenpaket des Voice-Agents (wie im Gespräch); erwartete Werte kommen zur Laufzeit aus der Welt.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("pipeline.kern")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import bruecke  # noqa: E402
from app import bruecke_json as bj  # noqa: E402
from app.bruecke_beispiel import BEISPIEL_DIR  # noqa: E402
from app.bruecke_echt import Echt  # noqa: E402
from app.brain import tools  # noqa: E402
from app.cases import store as cases  # noqa: E402
from app.context import CallContext  # noqa: E402
from tests.arbio_fixtures import *  # noqa: F401,F403,E402
from tests.arbio_fixtures import HOFFMANN_PHONE, OKAFOR_PHONE, S02_NOW, S06_NOW, run  # noqa: E402

TICKET = {"id", "abteilung", "an", "aktion", "ergebnis", "frist", "status", "arbeitsstand", "rueckbau", "grund",
          "betrag_eur", "freigabe", "geaendert", "kinder"}


def _vorlage() -> dict:
    return json.loads((BEISPIEL_DIR / "vorgang.json").read_text(encoding="utf-8"))


@pytest.fixture
def echt_an(monkeypatch, spy, at):
    monkeypatch.setenv("PIPELINE", "an")
    at(S06_NOW)
    e = Echt()
    bruecke.setze_echt(e)
    yield e
    bruecke.setze_echt(None)
    monkeypatch.setenv("PIPELINE", "aus")


def _anruf(phone: str) -> CallContext:
    ctx = CallContext(channel="phone", caller_number=phone)
    run(tools.prepare_call(ctx))
    return ctx


def _job(ctx, kind, title, details="", priority="high"):
    return run(tools.dispatch("create_job", {"kind": kind, "title": title, "priority": priority, "details": details},
                              ctx))


def test_bauen_auf_dem_paket(echt_an):
    assert echt_an.p.uhr.jetzt() == echt_an.jetzt()
    assert echt_an.vorgaenge() == []


def test_rauchmelder_wird_vorgang_und_fall(echt_an):
    ctx = _anruf(HOFFMANN_PHONE)
    out = _job(ctx, "replace_item", "Replace smoke detector in the kids room", "beeps every few seconds")
    assert "error" not in out
    assert echt_an.p.vorgaenge, "kein Vorgang angelegt"
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    v = echt_an.p.vorgaenge[vid]
    assert v.fallart == "defekt" and v.wohnung_ids == [ctx.unit_id]
    case = cases.get_case(echt_an.spiegel.faelle[vid])
    assert case["id"] in ctx.case_ids
    assert any(a["kind"] == "job" for a in case["actions"]), case["actions"]
    assert any("rauchmelder" in a["text"].lower() for a in case["actions"])  # Titel aus dem Symptom


def test_json_hat_die_form_der_beispieldatei(echt_an):
    ctx = _anruf(HOFFMANN_PHONE)
    _job(ctx, "repair", "Shower has no hot water", "since this morning")
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    vd = echt_an.vorgang(vid)
    assert set(_vorlage()) <= set(vd), set(_vorlage()) - set(vd)
    for t in bj.alle_tickets(vd["tickets"]):
        assert TICKET <= set(t), t["id"]
    liste = echt_an.vorgaenge()
    assert liste[0]["id"] == vid and set(liste[0]["weg"]) == {"aktuell"}
    json.dumps(vd)  # serialisierbar


def test_batterie_landet_auf_dem_fall_des_anrufs(echt_an, at):
    at(S02_NOW)
    ctx = _anruf(OKAFOR_PHONE)
    run(tools.dispatch("send_access_instructions_sms", {"what": "backup_key"}, ctx))
    _job(ctx, "battery", "Replace lock battery Studio 11", "keypad offline, battery low")
    assert len([c for c in ctx.case_ids if cases.get_case(c)]) == 1
    texts = " ".join(a["text"] for a in cases.get_case(ctx.case_ids[0])["actions"]).lower()
    assert "batter" in texts and "key" in texts


def test_router_echt_und_klick(echt_an):
    ctx = _anruf(HOFFMANN_PHONE)
    _job(ctx, "repair", "Shower has no hot water")
    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    assert c.get("/api/pipeline").json()["modus"] == "echt"
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    vd = c.get(f"/api/pipeline/vorgang/{vid}").json()
    offen = [t for t in bj.alle_tickets(vd["tickets"]) if t["status"] == "ausgefuehrt" and t["aktion"] == "auftrag"]
    assert offen, vd["tickets"]
    r = c.post("/api/pipeline/ticket/erledigt", json={"id": offen[0]["id"], "absender": "Handwerker"})
    assert r.status_code == 200, r.json()
    p = c.get("/api/pipeline/protokoll").json()
    assert p["zeilen"] and p["zeilen"][0]["nr"] == 1


def test_gast_entwarnt_zieht_zurueck(echt_an):
    ctx = _anruf(HOFFMANN_PHONE)
    _job(ctx, "repair", "TV does not work", "no picture")
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    echt_an.melden(ctx, {"fallart": "defekt", "meldungen": [["defekt", "nein"]], "_vorgang": vid}, "TV works again")
    case = cases.get_case(echt_an.spiegel.faelle[vid])
    failed = [a for a in case["actions"] if a["status"] == "failed"]
    assert failed and all((a["result"] or "").startswith("zurückgezogen") for a in failed)


def test_szenario_dusche_schrittweise(echt_an):
    from app.sim import clock

    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    leer = c.get("/api/pipeline/szenario").json()
    assert leer["name"] is None and "dusche" in leer["verfuegbar"]
    r = c.post("/api/pipeline/szenario", json={"name": "dusche", "schritt": True}).json()
    assert r["schritt"] == 1 and r["gesamt"] >= 9 and r["naechster"]
    assert clock.now().date().isoformat() == "2026-12-03"  # eine Uhr: die Voice-Uhr folgt dem Szenario
    assert c.get("/api/pipeline/vorgaenge").json()[0]["id"] == 1
    for _ in range(r["gesamt"] - 1):
        r = c.post("/api/pipeline/szenario", json={"schritt": True}).json()
    assert r["schritt"] == r["gesamt"] and r["naechster"] is None
    v1 = c.get("/api/pipeline/vorgang/1").json()
    assert v1["finanzen"]["gebucht_eur"] == 95
    assert c.post("/api/pipeline/szenario", json={"schritt": True}).status_code == 400


def test_signal_ueber_http_kennt_gast_und_eingang(echt_an):
    """Befund Session 3: EINGANG gehört zum Vorgang, `gast` ist gesetzt, wenn das Signal eine Reservierung nennt."""
    from app.arbio import store as voice_store

    r = voice_store.reservation("rsv-20f03ee86992")
    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    out = c.post("/api/pipeline/signal", json={
        "quelle": "chat", "absender": "Gast", "rolle": "gast", "text": "Die Dusche ist kalt",
        "reservierung_id": r["resourceId"], "wohnung_id": r["unitResourceId"],
        "verstanden": {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}}).json()
    assert out["ok"] and out["vorgang_ids"], out
    vid = out["vorgang_ids"][0]
    eingang = [z for z in out["zeilen"] if z["art"] == "EINGANG"]
    assert eingang and eingang[0]["vorgang_id"] == vid
    vd = c.get(f"/api/pipeline/vorgang/{vid}").json()
    assert vd["gast"]["reservierung_id"] == r["resourceId"]
    assert vd["protokoll"][0].split()[1] == "EINGANG"
    p = c.get("/api/pipeline/protokoll").json()
    assert next(z for z in p["zeilen"] if z["art"] == "EINGANG")["vorgang_id"] == vid


def test_rauchmelder_symptom_beendet_auftrag_bleibt(echt_an):
    """S06: Melder abgenommen, Piepen weg -> Stufe 1, der Tausch bleibt beauftragt."""
    ctx = _anruf(HOFFMANN_PHONE)
    _job(ctx, "replace_item", "Replace smoke detector in the kids room", "guest twisted it off")
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    assert echt_an.p.vorgaenge[vid].objekt == "geraet:Smoke detector"
    run(tools.dispatch("confirm_resolution", {"fix_confirmed": True, "guest_confirmed": True,
                                              "summary": "Beeping stopped, detector removed"}, ctx))
    v = echt_an.p.vorgaenge[vid]
    assert any(e.fakt == "symptom_beendet" and e.wert == "ja" for e in v.tagebuch)
    auftraege = [t for t in v.tickets.values() if t.soll.aktion == "auftrag"]
    assert auftraege and all(t.status != "zurueckgezogen" for t in auftraege)
    assert v.status != "erledigt"


def test_zwei_probleme_zwei_vorgaenge(echt_an, at):
    at(S02_NOW)
    ctx = _anruf(OKAFOR_PHONE)
    _job(ctx, "battery", "Replace lock battery Studio 11", "keypad offline")
    _job(ctx, "repair", "Shower has no hot water", "since tonight")
    assert len(echt_an.vorgaenge_des_anrufs(ctx.call_id)) == 2


def _workflow(name: str) -> bool:
    return bruecke._workflow_da(name)


@pytest.mark.skipif(not _workflow("entschaedigung"), reason="Workflow entschaedigung (Task 36) fehlt noch")
def test_entschaedigung_entscheidet_der_lead(echt_an):
    ctx = _anruf(HOFFMANN_PHONE)
    out = run(tools.dispatch("offer_goodwill", {"kind": "compensation", "amount_eur": 80,
                                                "reason": "kids could not sleep, detector beeped all night"}, ctx))
    assert out["granted"] is False and out["decision_pending"] is True, out
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    assert echt_an.p.vorgaenge[vid].fallart == "entschaedigung"
    assert "amount" not in out["say"].lower().replace("do not promise an amount", "")


def test_spaeter_checkout_bleibt_gewaehrt(echt_an, at):
    at("2026-11-28T09:30:00+01:00")
    ctx = _anruf(HOFFMANN_PHONE)
    out = run(tools.dispatch("offer_goodwill", {"kind": "late_checkout", "time": "", "reason": "train at 14:30"}, ctx))
    assert "error" not in out  # gewährt oder begründet abgelehnt wie bisher; die Zusage geht nur zusätzlich mit


def test_zuruecksetzen_mit_vorlauf_bringt_waechter(echt_an):
    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    r = c.post("/api/pipeline/zuruecksetzen", json={"vorlauf": True})
    assert r.status_code == 200, r.json()
    w = c.get("/api/pipeline/waechter").json()
    assert w, "Vorlauf liefert Wächter-Funde"
    for f in w:
        assert {"art", "wohnung", "erkannt_um", "unentdeckt_seit", "vorgang_id"} <= set(f)
        assert isinstance(f["wohnung"], dict) and "name" in f["wohnung"]
    assert c.post("/api/pipeline/zuruecksetzen").status_code == 200  # ohne Body: ohne Vorlauf
    assert c.get("/api/pipeline/vorgaenge").json() == []


def test_buchungen_haben_id(echt_an):
    """Wunsch Session 3: jede Buchung mit `id`, Gegenbuchungen zeigen per `bezug` darauf."""
    ctx = _anruf(HOFFMANN_PHONE)
    _job(ctx, "repair", "TV does not work", "no picture")
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    echt_an.melden(ctx, {"fallart": "defekt", "meldungen": [["defekt", "nein"]], "_vorgang": vid}, "TV works again")
    buchungen = echt_an.finanzen()["buchungen"]
    assert buchungen and all(b["id"] for b in buchungen)
    ids = {b["id"] for b in buchungen}
    assert all(b["bezug"] in ids for b in buchungen if b["bezug"])


@pytest.mark.skipif(not bruecke._workflow_da("zugang"), reason="Workflow zugang (Task 30) fehlt")
def test_schloss_batterie_geht_an_den_zugang(echt_an, at):
    """S02: Gast ist mit Ersatzschlüssel drin -> nur Batterien tauschen, kein Aufschließen, keine falsche Nachricht."""
    at(S02_NOW)
    ctx = _anruf(OKAFOR_PHONE)
    out = _job(ctx, "battery", "Replace lock battery Studio 11", "keypad offline, battery 5%")
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    v = echt_an.p.vorgaenge[vid]
    assert v.fallart == "zugang"
    keys = list(v.tickets)
    assert any(k.startswith("objektbetreuung/batterien/") for k in keys), keys
    assert not any("aufschliessen" in k for k in keys), keys
    assert out["plan"]["bis"]


def test_rauchmelder_batterie_bleibt_defekt(echt_an):
    ctx = _anruf(HOFFMANN_PHONE)
    _job(ctx, "battery", "Replace smoke detector battery", "beeping")
    vid = echt_an.vorgaenge_des_anrufs(ctx.call_id)[0]
    assert echt_an.p.vorgaenge[vid].fallart == "defekt"


def test_notfall_im_haus_wird_haus_vorgang(echt_an):
    """handle_emergency mit building_wide -> Haus-Vorgang (Task 17), Gefahr bei Lebensgefahr, kein Absturz."""
    ctx = _anruf(HOFFMANN_PHONE)
    out = run(tools.dispatch("handle_emergency", {"what": "Water is coming through the ceiling from the flat above",
                                                  "trade": "plumbing", "building_wide": True,
                                                  "danger_to_life": False}, ctx))
    assert "error" not in out, out
    vids = echt_an.vorgaenge_des_anrufs(ctx.call_id)
    assert vids
    fallarten = {echt_an.p.vorgaenge[v].fallart for v in vids}
    assert fallarten & {"gebaeude", "defekt"}
    assert out.get("plan") is not None


def test_szenarien_auch_aus_unterordnern(echt_an, tmp_path, monkeypatch):
    """Paket-Szenarien (szenarien/paket/*.json) erscheinen als 'paket/<name>' in `verfuegbar` (Demo-Steuerung)."""
    from pipeline import szenario as sz_mod

    (tmp_path / "pipeline").mkdir()
    (tmp_path / "szenarien" / "paket").mkdir(parents=True)
    (tmp_path / "szenarien" / "dusche.json").write_text("{}", encoding="utf-8")
    (tmp_path / "szenarien" / "paket" / "s05.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sz_mod, "__file__", str(tmp_path / "pipeline" / "szenario.py"))
    assert echt_an.szenario_status()["verfuegbar"] == ["dusche", "paket/s05"]


def _paket_szenario(name: str) -> bool:
    from pathlib import Path

    from pipeline import szenario as sz_mod

    return (Path(sz_mod.__file__).resolve().parent.parent / "szenarien" / f"{name}.json").exists()


@pytest.mark.skipif(not _paket_szenario("paket/s06"), reason="Paket-Szenario s06 (Session 1) fehlt")
def test_paket_szenario_schrittweise_ueber_die_bruecke(echt_an):
    """Paket-Szenarien haben Schritte ohne `zeit` (Vorlauf, Verlauf, Prüfpunkt) und Bedingungen: die Brücke spielt
    sie genau wie `szenario.abspielen`, ohne Fehler bis zum letzten Schritt (Demo-Steuerung von Session 3)."""
    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    assert "paket/s06" in c.get("/api/pipeline/szenario").json()["verfuegbar"]
    r = c.post("/api/pipeline/szenario", json={"name": "paket/s06", "schritt": True})
    assert r.status_code == 200, r.json()
    gesamt = r.json()["gesamt"]
    for _ in range(gesamt - 1):
        r = c.post("/api/pipeline/szenario", json={"schritt": True})
        assert r.status_code == 200, r.json()
    assert r.json()["schritt"] == gesamt
    assert c.get("/api/pipeline/vorgaenge").json()


@pytest.mark.skipif(not _paket_szenario("paket/s06"), reason="Paket-Szenario s06 (Session 1) fehlt")
def test_szenario_name_mit_unterordner_laedt_nicht_neu(echt_an):
    """Wiederholtes POST mit name='paket/s06' (wie in verfuegbar) rückt weiter, statt bei Schritt 1 zu bleiben."""
    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    r1 = c.post("/api/pipeline/szenario", json={"name": "paket/s06", "schritt": True})
    assert r1.status_code == 200 and r1.json()["schritt"] == 1
    r2 = c.post("/api/pipeline/szenario", json={"name": "paket/s06", "schritt": True})
    assert r2.status_code == 200 and r2.json()["schritt"] == 2
    r3 = c.post("/api/pipeline/szenario", json={"name": "s06", "schritt": True})
    assert r3.status_code == 200 and r3.json()["schritt"] == 3
