"""Brücke Hinweg und Rückweg gegen die Verträge des Bauplans (V1, V3), mit einer Attrappe der Pipeline.

Die Attrappe benutzt die echten Datentypen und Bücher aus `pipeline` (Modell, Protokoll, Uhr, Finanzbuch, Lager,
Welt auf dem Datenpaket des Voice-Agents); nur `einliefern` ist nachgebaut. Owner: Session 2.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

pytest.importorskip("pipeline.modell")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pipeline.finanzbuch import Finanzbuch  # noqa: E402
from pipeline.lager import Lager  # noqa: E402
from pipeline.modell import (  # noqa: E402
    AbteilungsTicket, Dringlichkeit, SollTicket, TagebuchEintrag, Vorgang, Weg,
)
from pipeline.protokoll import Protokoll  # noqa: E402
from pipeline.uhr import Uhr  # noqa: E402
from pipeline.welt import Welt  # noqa: E402

from app import bruecke  # noqa: E402
from app.bruecke_echt import Echt, vorgang_dict  # noqa: E402
from app.brain import tools  # noqa: E402
from app.cases import store as cases  # noqa: E402
from app.config import DATA_DIR  # noqa: E402
from app.context import CallContext  # noqa: E402
from app.sim import clock  # noqa: E402
from tests.arbio_fixtures import *  # noqa: F401,F403,E402
from tests.arbio_fixtures import HOFFMANN_PHONE, OKAFOR_PHONE, S02_NOW, S06_NOW, run  # noqa: E402

HOFFMANN, OKAFOR = "rsv-20f03ee86992", "rsv-198d6c3f0eda"
_WELT = Welt(DATA_DIR)


class _Aw:
    def __init__(self) -> None:
        self.gast_nachrichten: dict[str, list[dict]] = {}


class FakePipeline:
    """Nachbau des Kerns (Task 13) im Kleinen: Defekt ja -> Auftrag + Obligo + Gastnachricht; Defekt nein -> Rückzug."""

    def __init__(self, start=None, keine_tickets: bool = False, kaputt: bool = False):
        self.uhr = Uhr(start or clock.now() - timedelta(minutes=1))
        self.protokoll = Protokoll(self.uhr)
        self.finanzbuch = Finanzbuch()
        self.lager = Lager({"Mischbatterie": 2})
        self.welt = _WELT
        self.aw = _Aw()
        self.vorgaenge: dict[int, Vorgang] = {}
        self.signale: list = []
        self.verarbeitet: set[str] = set()
        self.keine_tickets, self.kaputt = keine_tickets, kaputt

    # --- Kern-Schnittstelle (Task 13)
    def vorspulen(self, bis):
        if bis > self.uhr.jetzt():
            self.uhr.stellen(bis)
        return []

    def _z(self, art, text, vid=None):
        return self.protokoll.schreiben(art, text, vid)

    def einliefern(self, sig):
        if self.kaputt:
            raise RuntimeError("Kern kaputt")
        if sig.id in self.verarbeitet:
            return [self._z("EINGANG", f"{sig.absender}: (bereits verarbeitet)")]
        self.verarbeitet.add(sig.id)
        self.signale.append(sig)
        zeilen = [self._z("EINGANG", f"{sig.absender}: {sig.text}")]
        vs = sig.vorverstanden
        v = self.vorgaenge.get(sig.vorgang_id) if sig.vorgang_id else next(
            (o for o in self.vorgaenge.values() if o.status == "offen" and o.fallart == vs.fallart
             and o.wohnung_ids == [sig.wohnung_id]), None)
        if v is None:
            vid = len(self.vorgaenge) + 1
            v = Vorgang(vid, vs.fallart, vs.symptom, [sig.wohnung_id], _WELT.wohnung(sig.wohnung_id).haus,
                        self.uhr.jetzt())
            self.vorgaenge[vid] = v
            zeilen.append(self._z("ZUORDNEN", f"neuer Vorgang V{vid}", vid))
        for m in vs.meldungen:
            bezug = m.bezug or v.wohnung_ids[0]
            e = TagebuchEintrag(len(v.tagebuch) + 1, m.fakt, m.wert, bezug, sig.rolle, sig.absender, sig.id,
                                self.uhr.jetzt(), self.uhr.jetzt())
            v.tagebuch.append(e)
            v.stand[(m.fakt, bezug)] = m.wert
            v.geltend[(m.fakt, bezug)] = e
            zeilen.append(self._z("FAKT", f"{m.fakt} = {m.wert}", v.id))
        defekt = v.wert("defekt", v.wohnung_ids[0])
        if defekt == "ja" and not v.tickets and not self.keine_tickets:
            zeilen += self._oeffnen(v, sig)
        elif defekt == "nein" and v.status == "offen":
            zeilen += self._schliessen(v)
        return zeilen

    def _oeffnen(self, v, sig):
        jetzt = self.uhr.jetzt()
        v.dringlichkeit = Dringlichkeit("hoch", "hoch", "Gast heute da", True, sig.reservierung_id, None, False, [])
        weg = Weg("reparatur_spaeter", "kein Ausweich nötig", "objektbetreuung", "handwerker",
                  (("Anfahrt", 180.0),))
        v.weg, v.karte = weg, [weg, Weg("storno", "Restnächte", "gaesteservice", "handwerker", (("Erstattung", 120.0),))]
        v.tagebuch.append(TagebuchEintrag(len(v.tagebuch) + 1, "weg", "reparatur_spaeter", "", "system", "system",
                                          "sys", jetzt, jetzt))
        neu = [
            SollTicket("handwerker/auftrag#1", "handwerker", "auftrag", "Defekt beheben",
                       frist=jetzt + timedelta(hours=2), details=(("an", "Techniker Test"),)),
            SollTicket("finanzen/obligo#1", "finanzen", "buchung", "Obligo Anfahrt", eltern="handwerker/auftrag#1",
                       betrag_eur=180.0, details=(("buchungsart", "obligo"),)),
            SollTicket(f"gaestekommunikation/gast_info/{sig.reservierung_id}#1", "gaestekommunikation", "nachricht",
                       "Gast informieren", endgueltig=True,
                       details=(("res", sig.reservierung_id), ("text", "Ein Techniker kommt heute."))),
        ]
        zeilen = []
        for s in neu:
            t = AbteilungsTicket(f"V{v.id}/{s.schluessel}", v.id, s, status="ausgefuehrt")
            if s.aktion == "nachricht":
                t.status = "erledigt"
                self.aw.gast_nachrichten.setdefault(sig.reservierung_id, []).append(
                    {"ticket": t.id, "text": s.detail("text"), "stand": {}, "zeit": jetzt})
            if s.aktion == "buchung":
                self.finanzbuch.buchen(v.id, t.id, "obligo", 180.0, jetzt, "Anfahrt")
            v.tickets[s.schluessel] = t
            z = self._z("NEU", s.schluessel, v.id)
            t.letzte_zeile, t.letzte_art = z.nr, "NEU"
            zeilen.append(z)
        return zeilen

    def _schliessen(self, v):
        zeilen = []
        for t in v.tickets.values():
            if t.soll.aktion == "auftrag" and t.status not in ("erledigt", "zurueckgezogen"):
                t.status = "zurueckgezogen"
                zeilen.append(self._z("ZURÜCK", f"{t.soll.schluessel}, weil Gast meldet behoben", v.id))
            if t.soll.aktion == "buchung" and t.status != "zurueckgezogen":
                b = next(b for b in self.finanzbuch.alle() if b.ticket_id == t.id and b.art == "obligo")
                self.finanzbuch.stornieren(b.id, self.uhr.jetzt(), "Auftrag zurückgezogen")
                t.status = "erledigt"
        v.status = "erledigt"
        zeilen.append(self._z("ABSCHLUSS", f"V{v.id} erledigt", v.id))
        return zeilen

    def erledigt(self, ticket_id, text="", absender=""):
        for v in self.vorgaenge.values():
            for t in v.tickets.values():
                if t.id == ticket_id:
                    t.status = "erledigt"
                    return [self._z("ERLEDIGT", f"{t.soll.schluessel} ({absender})", v.id)]
        raise KeyError(ticket_id)

    def freigeben(self, ticket_id, absender=""):
        return []

    def ablehnen(self, ticket_id, grund, absender=""):
        return []


@pytest.fixture
def pipeline_an(monkeypatch, spy):
    """PIPELINE=an mit der Attrappe als einziger Pipeline. Gibt (echt, fake) zurück."""
    monkeypatch.setenv("PIPELINE", "an")
    fake = FakePipeline()
    echt = Echt(p=fake, fabrik=FakePipeline)
    bruecke.setze_echt(echt)
    yield echt, fake
    bruecke.setze_echt(None)
    monkeypatch.setenv("PIPELINE", "aus")
    bruecke.setze_echt(None)


def _hoffmann(at) -> CallContext:
    at(S06_NOW)
    ctx = CallContext(channel="phone", caller_number=HOFFMANN_PHONE)
    run(tools.prepare_call(ctx))
    return ctx


def _okafor(at) -> CallContext:
    at(S02_NOW)
    ctx = CallContext(channel="phone", caller_number=OKAFOR_PHONE)
    run(tools.prepare_call(ctx))
    return ctx


def _job(ctx, kind="repair", title="Replace smoke detector in the kids room", priority="high", details="beeping"):
    return run(tools.dispatch("create_job", {"kind": kind, "title": title, "priority": priority, "details": details},
                              ctx))


# ------------------------------------------------------------------------------------------------ Hinweg

def test_hinweg_baut_vorverstandenes_signal(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    out = _job(ctx)
    assert "error" not in out
    sig = fake.signale[-1]
    assert (sig.quelle, sig.rolle) == ("voice", "gast")
    assert sig.reservierung_id == HOFFMANN and sig.wohnung_id == ctx.unit_id
    assert sig.absender == ctx.guest_name
    vs = sig.vorverstanden
    assert vs.klar and vs.fallart == "defekt"
    assert vs.symptom in {"rauchmelder", "geraet_defekt"}  # F4-Symptom erst, wenn das Backend es kennt
    assert [(m.fakt, m.wert) for m in vs.meldungen] == [("defekt", "ja")]
    assert sig.id.startswith(f"voice-{ctx.call_id}-")


def test_tool_ergebnis_kommt_aus_der_pipeline(pipeline_an, at):
    ctx = _hoffmann(at)
    out = _job(ctx)
    assert out["plan"]["weg"] == "reparatur_spaeter"
    assert out["plan"]["naechster_schritt"] == "Ein Techniker kommt heute."
    assert out["plan"]["bis"] == (clock.now() + timedelta(hours=2)).strftime("%H:%M")
    say = out["say"].lower()
    for verboten in ("lege", "anleg", "creat", "ticket an", "open a case"):
        assert verboten not in say


def test_eine_uhr(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    _job(ctx)
    assert fake.uhr.jetzt() == clock.now()


# ------------------------------------------------------------------------------------------------ Rückweg

def test_rueckweg_vorgang_wird_fall(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    out = _job(ctx)
    assert out["case_id"] in ctx.case_ids
    case = cases.get_case(out["case_id"])
    assert case["priority"] == "high"              # dringlichkeit.reparatur hoch -> high
    assert case["team"] == "handwerker"            # führende Abteilung
    assert case["type"] == "defekt"
    assert "Weg: reparatur_spaeter" in case["summary"]
    kinds = {a["target"]: (a["kind"], a["status"]) for a in case["actions"]}
    assert kinds["handwerker: Techniker Test"] == ("job", "done")      # ausgefuehrt -> done
    assert kinds["finanzen"] == ("note", "done")                       # Buchung -> note
    assert kinds["gaestekommunikation"] == ("sms", "confirmed")                # erledigt -> confirmed
    assert not [a for a in case["actions"] if "priority" in a["text"]]  # kein Doppel-Job auf dem alten Weg


def test_spiegel_ist_idempotent(pipeline_an, at):
    echt, fake = pipeline_an
    _job(_hoffmann(at))
    vorher = len(cases.recent_events())
    assert echt.spiegeln() == []
    echt.spiegeln()
    assert len(cases.recent_events()) == vorher


def test_rueckzug_bleibt_sichtbar(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    out = _job(ctx)
    echt.melden(ctx, {"fallart": "defekt", "meldungen": [["defekt", "nein"]], "_vorgang": 1}, "geht wieder")
    case = cases.get_case(out["case_id"])
    auftrag = next(a for a in case["actions"] if a["kind"] == "job")
    assert auftrag["status"] == "failed"
    assert auftrag["result"] == "zurückgezogen: Gast meldet behoben"
    assert case["status"] == "closed"  # Vorgang erledigt


def test_uebernimmt_den_offenen_fall_des_anrufs(pipeline_an, at):
    """S02: erst SMS (alter Fall 'lockout'), dann der Batterie-Job über die Pipeline -> ein Fall, nicht zwei."""
    echt, fake = pipeline_an
    ctx = _okafor(at)
    sms = run(tools.dispatch("send_access_instructions_sms", {"what": "backup_key"}, ctx))
    assert sms["sent"]
    _job(ctx, kind="repair", title="Repair keypad Studio 11", priority="high", details="keypad blinks red")
    assert len(ctx.case_ids) == 1
    case = cases.get_case(ctx.case_ids[0])
    texts = " ".join(f"{a['kind']} {a['target']} {a['text']}" for a in case["actions"])
    assert "Kein Zugang" in texts  # deutscher Titel aus dem Symptom
    assert "sms" in texts and "key_return" not in fake.signale[-1].text
    # Schlüssel-Rückgabe ist vor Fassung 4 nicht abbildbar: alter Job auf demselben Fall
    assert [a for a in case["actions"] if a["kind"] == "job" and "key box" in a["text"].lower()]


# ------------------------------------------------------------------------------------------------ alter Weg

def test_pipeline_aus_ist_der_alte_weg(monkeypatch, spy, at):
    monkeypatch.setenv("PIPELINE", "aus")
    fake = FakePipeline()
    bruecke.setze_echt(Echt(p=fake))
    try:
        ctx = _hoffmann(at)
        out = _job(ctx)
        assert fake.signale == []
        case = cases.get_case(out["case_id"])
        assert [a for a in case["actions"] if a["kind"] == "job" and "priority high" in a["text"]]
    finally:
        bruecke.setze_echt(None)


def test_kein_ticket_heisst_alter_weg(monkeypatch, spy, at):
    monkeypatch.setenv("PIPELINE", "an")
    bruecke.setze_echt(Echt(p=FakePipeline(keine_tickets=True)))
    try:
        ctx = _hoffmann(at)
        out = _job(ctx)
        case = cases.get_case(out["case_id"])
        assert [a for a in case["actions"] if a["kind"] == "job" and "priority high" in a["text"]]
    finally:
        bruecke.setze_echt(None)


def test_fehler_der_bruecke_bricht_kein_tool(monkeypatch, spy, at):
    monkeypatch.setenv("PIPELINE", "an")
    bruecke.setze_echt(Echt(p=FakePipeline(kaputt=True)))
    try:
        out = _job(_hoffmann(at))
        assert "error" not in out and out["job_id"]
    finally:
        bruecke.setze_echt(None)


def test_abschluss_schliesst_gespiegelten_fall_nicht(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    out = _job(ctx)
    n = len(fake.signale)
    res = run(tools.dispatch("confirm_resolution", {"fix_confirmed": True, "guest_confirmed": True,
                                                    "summary": "Battery out, beeping stopped"}, ctx))
    assert len(fake.signale) == n + 1  # Auftrag noch offen: nur symptom_beendet, kein defekt=nein vom Gast
    assert [(m.fakt, m.wert) for m in fake.signale[-1].vorverstanden.meldungen] == [("symptom_beendet", "ja")]
    assert fake.signale[-1].vorgang_id == 1
    assert cases.get_case(out["case_id"])["status"] != "closed"
    assert res["cases"][0]["status"] != "closed"


def test_notfall_meldet_gefahr(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    out = run(tools.dispatch("handle_emergency", {"what": "Water coming from the ceiling", "trade": "plumbing",
                                                  "danger_to_life": True}, ctx))
    vs = fake.signale[-1].vorverstanden
    assert vs.symptom == "wasserschaden" and "notfall" in vs.merkmale
    assert ("gefahr", "ja") in [(m.fakt, m.wert) for m in vs.meldungen]
    assert out["plan"]["weg"] == "reparatur_spaeter"


# ------------------------------------------------------------------------------------------------ JSON + Router

def test_vorgang_json_hat_die_vertragsform(pipeline_an, at):
    echt, fake = pipeline_an
    _job(_hoffmann(at))
    vd = vorgang_dict(fake.vorgaenge[1], fake)
    assert vd["wohnung"]["id"] == fake.vorgaenge[1].wohnung_ids[0]
    assert vd["gast"]["reservierung_id"] == HOFFMANN
    assert vd["weg"]["aktuell"] == "reparatur_spaeter"
    assert [k["weg"] for k in vd["weg"]["kostenkarte"]] == ["reparatur_spaeter", "storno_angebot"]
    assert vd["weg"]["kostenkarte"][0]["gewaehlt"] is True
    auftrag = vd["tickets"][0]
    assert auftrag["id"] == "V1/handwerker/auftrag#1" and auftrag["an"] == "Techniker Test"
    assert [k["id"] for k in auftrag["kinder"]] == ["V1/finanzen/obligo#1"]
    assert vd["finanzen"]["zugesagt_eur"] == 180
    assert vd["dringlichkeit"]["quelle"] == "regel"
    assert [z.split()[1] for z in vd["protokoll"][:2]] == ["EINGANG", "ZUORDNEN"]  # EINGANG gehört zum Vorgang


def test_router_im_echtmodus(pipeline_an, at):
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    out = _job(ctx)
    app = FastAPI()
    app.include_router(bruecke.router)
    c = TestClient(app)
    assert c.get("/api/pipeline").json()["modus"] == "echt"
    liste = c.get("/api/pipeline/vorgaenge").json()
    assert liste[0]["weg"] == {"aktuell": "reparatur_spaeter"} and liste[0]["offene_tickets"] == 2
    g = c.get(f"/api/pipeline/gast/{HOFFMANN}").json()
    assert g["nachrichten"][0]["text"] == "Ein Techniker kommt heute."
    r = c.post("/api/pipeline/ticket/erledigt", json={"id": "V1/handwerker/auftrag#1", "absender": "Techniker Test"})
    assert r.status_code == 200 and r.json()["zeilen"][-1]["art"] == "ERLEDIGT"
    auftrag = next(a for a in cases.get_case(out["case_id"])["actions"] if a["kind"] == "job")
    assert auftrag["status"] == "confirmed"
    assert c.post("/api/pipeline/ticket/erledigt", json={"id": "V9/x#1"}).status_code == 404
    p = c.get("/api/pipeline/protokoll", params={"seit": 1}).json()
    assert p["zeilen"][0]["nr"] == 1 and p["naechste"] == len(fake.protokoll.zeilen) + 1


def test_umzug_meldet_die_pipeline(pipeline_an, at):
    """relocate_guest: offener Defekt-Vorgang des Anrufs bekommt umzug_zustimmung und umgezogen."""
    echt, fake = pipeline_an
    ctx = _hoffmann(at)
    _job(ctx, kind="repair", title="Shower broken", details="no water")
    n = len(fake.signale)
    bruecke.umzug(ctx, "unt-neu")
    assert len(fake.signale) == n + 1
    sig = fake.signale[-1]
    assert sig.vorgang_id == 1
    assert [(m.fakt, m.wert, m.bezug) for m in sig.vorverstanden.meldungen] == [
        ("umzug_zustimmung", "ja", "unt-neu"), ("umgezogen", "ja", HOFFMANN)]
