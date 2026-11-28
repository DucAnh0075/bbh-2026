"""Task 38: Runde (Spec §31). Eine Anfahrt für alle Vor-Ort-Aufgaben einer Anlage.

Die Aufgaben mit `vor_ort` liefern die Workflows der Gruppen G1/G2 (Zugang, Sonderweg …).
Hier steht ein kleiner Probe-Workflow `probe_vor_ort` an ihrer Stelle: Batterien in N1,
Heizlüfter in N3. Ruft der Kern `runde.planen` noch nicht selbst (Haken aus Task 25),
rufen die Tests es mit `planen(p)` auf; `test_kern_ruft_planen` prüft den Haken.
"""
import inspect
import json
import sys
import types

import pytest

from pipeline import kern, runde, sichten
from pipeline.kern import bauen
from pipeline.modell import Meldung, SollTicket, Signal, Verstaendnis
from tests.conftest import M1, N1, N3, t

START = "2026-11-28T10:00"
FALLART = "probe_vor_ort"
KERN_RUFT = '"planen"' in inspect.getsource(kern) or "runde.planen" in inspect.getsource(kern)


# ---------- Probe-Workflow: Aufgaben mit vor_ort ----------

def _probe_modul() -> types.ModuleType:
    m = types.ModuleType(f"pipeline.workflows.{FALLART}")
    m.FAKTEN = {"aufgabe", "entfaellt"}

    def soll(v, k):
        liste = []
        for (fakt, bezug), wert in sorted(v.stand.items()):
            if fakt != "aufgabe" or v.wert("entfaellt", bezug) == "ja":
                continue
            d = json.loads(wert)
            liste.append(SollTicket(
                schluessel=f"objektbetreuung/{bezug}/{v.wohnung_ids[0]}#{v.runde}",
                abteilung="objektbetreuung", aktion="auftrag", ergebnis=d["text"],
                frist=t(d["frist"]), nachweis="erledigt", vor_ort=True,
                details=(("wohnung", v.wohnung_ids[0]), ("mitnehmen", d.get("mitnehmen", "")))))
        return liste

    m.soll = soll
    m.erledigt = lambda v, k: {key for (fakt, key), w in v.stand.items()
                               if fakt == "erledigt" and w == "ja"}
    m.meldet = lambda v, key, text: []
    m.folgen = lambda v, k: []
    m.abgeschlossen = lambda v, k: all(t_.status == "erledigt" for t_ in v.tickets.values())
    return m


@pytest.fixture(autouse=True)
def probe_workflow(monkeypatch):
    monkeypatch.setitem(sys.modules, f"pipeline.workflows.{FALLART}", _probe_modul())


def neu():
    return bauen("mini", t(START), stufe2=False)


def planen(p):
    """Wo der Kern `planen` noch nicht ruft, ruft der Test es (ehrlich, gleiche Logik)."""
    if not KERN_RUFT:
        runde.planen(p, p.uhr.jetzt())


def aufgabe(p, wohnung, name, text, frist, mitnehmen=""):
    wert = json.dumps({"text": text, "frist": frist, "mitnehmen": mitnehmen})
    sig = Signal(id=f"probe-{wohnung}-{name}", zeit=p.uhr.jetzt(), quelle="klick",
                 absender="Planung", rolle="objektbetreuung", text=text, wohnung_id=wohnung,
                 vorverstanden=Verstaendnis(klar=True, fallart=FALLART, wohnung_ids=[wohnung],
                                            meldungen=[Meldung("aufgabe", wert, name)]))
    p.einliefern(sig)
    planen(p)


def nordstadt(p):
    aufgabe(p, N1, "batterien", "Batterien im Schloss tauschen", "2026-11-28T13:00", "Batterien")
    aufgabe(p, N3, "heizluefter", "Heizlüfter aufstellen", "2026-11-28T16:00", "Heizlüfter")


def runden(p):
    return [v for v in p.vorgaenge.values() if v.fallart == "runde"]


def stopps(v):
    return json.loads(v.tickets[_key(v)].soll.detail("stopps"))


def _key(v):
    return "objektbetreuung/runde/8002.8103#1"


def aufgaben_ticket(p, name):
    for v in p.vorgaenge.values():
        for key, tk in v.tickets.items():
            if key.startswith(f"objektbetreuung/{name}/"):
                return tk
    raise KeyError(name)


# ---------- Tests ----------

def test_buendelt_anlage():
    p = neu()
    nordstadt(p)
    assert len(runden(p)) == 1
    v = runden(p)[0]
    assert v.fallart == "runde"
    ticket = v.tickets["objektbetreuung/runde/8002.8103#1"]
    assert ticket.id == f"V{v.id}/objektbetreuung/runde/8002.8103#1"
    assert len(stopps(v)) == 2
    assert {s["wohnung"] for s in stopps(v)} == {N1, N3}
    assert ticket.soll.frist == t("2026-11-28T13:00")          # früheste Frist
    assert ticket.soll.detail("mitnehmen") == "Batterien; Heizlüfter"
    assert ticket.status in ("ausgefuehrt", "offen")
    assert p.aw.posteingang["objektbetreuung"][-1]["ticket"] == ticket.id
    assert v.wohnung_ids == []                                  # blockiert keine Wohnung als Ausweich
    assert any(z.art == "RUNDE" for z in p.protokoll.zeilen)


def test_planen_ist_idempotent():
    p = neu()
    nordstadt(p)
    anzahl = len(p.protokoll.zeilen)
    vorgaenge = len(p.vorgaenge)
    runde.planen(p, p.uhr.jetzt())
    runde.planen(p, p.uhr.jetzt())
    assert len(p.protokoll.zeilen) == anzahl
    assert len(p.vorgaenge) == vorgaenge


def test_andere_anlage_und_ferne_frist_bilden_keine_runde():
    p = neu()
    aufgabe(p, N1, "batterien", "Batterien tauschen", "2026-11-28T13:00")
    aufgabe(p, M1, "heizluefter", "Heizlüfter aufstellen", "2026-11-28T14:00")   # andere Anlage
    aufgabe(p, N3, "filter", "Filter prüfen", "2026-11-30T12:00")                 # weiter als 12 Std.
    assert runden(p) == []


def test_rueckzug_aendert_runde():
    p = neu()
    nordstadt(p)
    v = runden(p)[0]
    v3 = next(o for o in p.vorgaenge.values() if o.wohnung_ids == [N3])
    start = len(p.protokoll.zeilen)
    p.fakt(v3.id, "entfaellt", "ja", "heizluefter")
    planen(p)
    runde.planen(p, p.uhr.jetzt())
    zeilen = p.protokoll.zeilen[start:]
    assert any(z.art == "GEÄNDERT" and z.vorgang_id == v.id for z in zeilen)
    assert len(stopps(v)) == 1
    assert stopps(v)[0]["wohnung"] == N1
    assert v.tickets["objektbetreuung/runde/8002.8103#1"].soll.frist == t("2026-11-28T13:00")
    assert v.tickets["objektbetreuung/runde/8002.8103#1"].status != "zurueckgezogen"


def test_runde_erledigt_wenn_alle():
    p = neu()
    nordstadt(p)
    v = runden(p)[0]
    key = "objektbetreuung/runde/8002.8103#1"
    p.erledigt(aufgaben_ticket(p, "batterien").id, "Batterien getauscht")
    planen(p)
    runde.planen(p, p.uhr.jetzt())
    assert v.status == "offen" and v.tickets[key].status != "erledigt"
    assert len(stopps(v)) == 1
    p.erledigt(aufgaben_ticket(p, "heizluefter").id, "Heizlüfter steht")
    planen(p)
    runde.planen(p, p.uhr.jetzt())
    assert v.tickets[key].status == "erledigt"
    assert v.status == "erledigt"


def test_neue_aufgabe_nach_abschluss_ist_neue_runde():
    p = neu()
    nordstadt(p)
    p.erledigt(aufgaben_ticket(p, "batterien").id)
    p.erledigt(aufgaben_ticket(p, "heizluefter").id)
    planen(p)
    runde.planen(p, p.uhr.jetzt())
    aufgabe(p, N1, "klingel", "Klingel prüfen", "2026-11-28T17:00")
    aufgabe(p, N3, "rauchmelder", "Rauchmelder prüfen", "2026-11-28T18:00")
    erste, zweite = runden(p)
    assert erste.status == "erledigt" and zweite.status == "offen"
    assert len(stopps(zweite)) == 2


def test_eine_anfahrt_in_kostenkarte():
    p = neu()
    nordstadt(p)
    v = runden(p)[0]
    anfahrt = float(p.preise["anfahrt"])
    assert len(v.karte) == 1
    assert v.weg is v.karte[0] and v.weg.name == "runde"
    assert v.weg.kosten == (("Anfahrt (eine für 2 Stopps)", anfahrt),)
    assert sum(b for _, b in v.weg.kosten) == anfahrt          # eine Anfahrt statt zwei
    assert "statt 2 Einzelfahrten" in v.weg.grund
    karte = sichten.vorgang_daten(p, v.id)["weg"]["kostenkarte"]
    assert karte[0]["betrag_eur"] == anfahrt


@pytest.mark.skipif(not KERN_RUFT, reason="Kern-Haken (Session 1)")
def test_kern_ruft_planen(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(runde, "planen", lambda p, jetzt: aufrufe.append(jetzt))
    p = neu()
    sig = Signal(id="haken", zeit=p.uhr.jetzt(), quelle="klick", absender="Planung",
                 rolle="objektbetreuung", wohnung_id=N1,
                 vorverstanden=Verstaendnis(klar=True, fallart=FALLART, wohnung_ids=[N1],
                                            meldungen=[Meldung("aufgabe", json.dumps(
                                                {"text": "x", "frist": "2026-11-28T13:00"}), "x")]))
    p.einliefern(sig)
    assert aufrufe
