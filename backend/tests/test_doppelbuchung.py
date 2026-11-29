"""Task 31: Doppelbuchung und Vorab-Umzug (Spec §24). Miniwelt: R5 und R13 überschneiden sich
in M3 (05.–08.12. und 06.–09.12.); R13 wurde später angelegt (26.11. 22:14) und zieht um (A1).

Das Signal hat die Form des Wächters W1 (Task 26): Fallart `doppelbuchung`, Wohnung M3,
Fakt `doppelbuchung` mit JSON `{bleibt, zieht_um, reservierungen}`. Nach R55 zählen Fristen ab
`eroeffnet_um` (Zeitpunkt der Entdeckung); die Tests liefern das Signal deshalb zur Startzeit.
"""
import json

from pipeline import eingang
from pipeline.kern import bauen
from pipeline.modell import Meldung, Problem, Signal, Verstaendnis
from tests.conftest import M1, M3, R5, R13, t

HOLD = f"zentrale_planung/hold/{R13}#1"
ANGEBOT = f"gaestekommunikation/umzug_angebot/{R13}#1"
AUSSETZEN = f"automatik/aussetzen/{R13}#1"
UMBUCHUNG = f"zentrale_planung/umbuchung/{R13}#1"
ANLEGEN = f"reinigung/anlegen/{R13}#1"
CODES = f"zentrale_planung/code_umziehen/{R13}#1"
GUIDE = f"gaestekommunikation/guide/{R13}#1"
ERSTATTUNG = f"gaesteservice/erstattung/{R13}#1"
STORNO = f"zentrale_planung/storno/{R13}#1"


def waechter_signal(zeit):
    """Form wie `pipeline/waechter/doppelbuchung.py` (Task 26)."""
    daten = {"bleibt": R5, "zieht_um": R13, "reservierungen": sorted([R5, R13])}
    m = Meldung("doppelbuchung", json.dumps(daten, sort_keys=True))
    vs = Verstaendnis(klar=True, fallart="doppelbuchung", wohnung_ids=[M3],
                      probleme=[Problem("doppelbuchung", None, "wohnung", (m,))])
    return Signal(id=f"waechter-doppelbuchung-{R5}-{R13}", zeit=zeit, quelle="waechter",
                  absender="Wächter doppelbuchung", rolle="system", text="Doppelbuchung",
                  wohnung_id=M3, reservierung_id=R13, daten=daten, vorverstanden=vs)


def start(zeit="2026-11-28T10:00"):
    p = bauen("mini", t(zeit), stufe2=False)
    p.einliefern(waechter_signal(t(zeit)))
    treffer = [v for v in p.vorgaenge.values() if v.fallart == "doppelbuchung"]
    assert len(treffer) == 1
    return p, treffer[0]


def zustimmen(p, v, wert):
    return p.fakt(v.id, "umzug_zustimmung", wert, bezug=R13, rolle="gast")


def test_spaetere_zieht_um():
    p, v = start()
    hold = v.tickets[HOLD]
    assert hold.status == "ausgefuehrt"
    assert (hold.soll.detail("wohnung"), hold.soll.detail("von"), hold.soll.detail("bis")) == (
        M1, "2026-12-06", "2026-12-09")
    assert not p.kalender.frei(M1, t("2026-12-06").date(), t("2026-12-09").date())
    assert v.tickets[ANGEBOT].status == "erledigt"
    assert v.tickets[ANGEBOT].soll.detail("res") == R13
    assert not any(f"/{R5}" in k for k in v.tickets if "umzug" in k or "hold" in k)


def test_frist_vor_48h():
    _, v = start()
    assert v.tickets[ANGEBOT].soll.frist == t("2026-11-29T10:00")      # eröffnet + 24 Std.
    _, v = start("2026-12-03T10:00")
    assert v.tickets[ANGEBOT].soll.frist == t("2026-12-04T09:00")      # Guide 04.12. 10:00 − 1 Std.


def test_schweigen_nachfassen_per_telefon():
    p, v = start()
    p.vorspulen(t("2026-11-29T10:05"))
    nach = v.tickets[f"gaestekommunikation/nachfassen_umzug/{R13}#1"]
    assert nach.status == "ausgefuehrt" and "anrufen" in nach.soll.ergebnis


def test_guide_ausgesetzt_und_neu():
    p, v = start()
    assert v.tickets[AUSSETZEN].status == "erledigt"
    assert p.automatik.ist_ausgesetzt(R13)
    zustimmen(p, v, "ja")
    guide = v.tickets[GUIDE]
    assert guide.status == "erledigt"
    text = guide.soll.detail("text")
    assert p.welt.wohnung(M1).name in text and p.welt.wohnung(M3).name not in text
    assert any(n["ticket"] == guide.id for n in p.aw.gast_nachrichten[R13])
    zeilen = p.vorspulen(t("2026-12-04T10:30"))         # Termin der Automatik: kein zweiter Guide
    assert any(z.art == "IGNORIERT" and R13 in z.text and "ausgesetzt" in z.text for z in zeilen)
    assert sum(1 for n in p.aw.gast_nachrichten[R13] if "Willkommen" in n["text"]) == 1


def test_zustimmung_umbuchung_reinigung_codes():
    p, v = start()
    # Ein Code für R13 an einem (erfundenen) Schloss in M3: er zieht mit um.
    p.zugangscodes._codes.append({"schloss": "sml-test-m3", "res": R13, "wohnung": M3,
                                  "von": t("2026-12-06T15:00"), "bis": t("2026-12-09T10:00"),
                                  "status": "scheduled"})
    zustimmen(p, v, "ja")
    assert v.tickets[UMBUCHUNG].status == "erledigt"
    assert p.kalender.reservierung(R13).wohnung_id == M1
    assert p.kalender.reservierung(R5).wohnung_id == M3
    anlegen = v.tickets[ANLEGEN]
    assert anlegen.status == "erledigt"
    job = p.reinigungsplan.job(anlegen.beleg)
    assert (job["wohnung"], job["res"], job["geplant"]) == (M1, R13, t("2026-12-09T10:00"))
    assert v.tickets[CODES].status == "erledigt"
    assert [c["wohnung"] for c in p.zugangscodes.fuer(R13)] == [M1]
    assert v.tickets[HOLD].status == "erledigt"
    assert v.wert("umgezogen", R13) == "ja"
    # Bezugsbereitschaft am neuen Ort, dann ist der Vorgang abgeschlossen.
    check = v.tickets[f"reinigung/bezugscheck/{R13}#1"]
    assert check.soll.frist == t("2026-12-06T13:00")
    p.erledigt(check.id)
    assert v.status == "erledigt"


def test_ablehnung_storno_volle_erstattung():
    p, v = start()
    zustimmen(p, v, "nein")
    erst = v.tickets[ERSTATTUNG]
    assert erst.status == "wartet_freigabe" and erst.soll.betrag_eur == 300
    assert v.tickets[STORNO].status == "ausgefuehrt"
    assert v.tickets[HOLD].status == "zurueckgezogen"
    assert p.kalender.frei(M1, t("2026-12-06").date(), t("2026-12-09").date())
    zeilen = [text for weg in v.karte for text, _ in weg.kosten]
    assert any(z.startswith("Plattform-Strafe") for z in zeilen)
    assert v.weg.name == "storno"


def test_gepaeck_vor_anreise():
    p, v = start()
    anliegen = Meldung("anliegen", json.dumps({"art": "gepaeck", "gegenstand": "", "wert": "",
                                               "res": R5}), "gepaeck")
    p.einliefern(Signal(id="chat-r5-gepaeck", zeit=t("2026-11-28T11:00"), quelle="chat",
                        absender="Gast R5", rolle="gast", text="Gepäck vorher abstellen?",
                        wohnung_id=M3, reservierung_id=R5, vorgang_id=v.id,
                        vorverstanden=Verstaendnis(klar=True, fallart="doppelbuchung",
                                                   meldungen=[anliegen])))
    ja = f"gaestekommunikation/info/{R5}/gepaeck_ja#1"
    assert ja not in v.tickets
    assert v.tickets[f"gaestekommunikation/info/{R5}/gepaeck_spaeter#1"].status == "erledigt"
    p.einliefern(eingang.plan(t("2026-11-28T12:00"), "reinigung_fertig", p.welt, wohnung=M3))
    assert v.tickets[ja].status == "erledigt"
    assert any(n["ticket"] == v.tickets[ja].id for n in p.aw.gast_nachrichten[R5])


def test_a1_entscheidet_der_workflow():
    """Auch ohne `zieht_um` im Fakt zieht die später angelegte Buchung um (A1)."""
    p = bauen("mini", t("2026-11-28T10:00"), stufe2=False)
    m = Meldung("doppelbuchung", json.dumps({"reservierungen": [R13, R5]}))
    vs = Verstaendnis(klar=True, fallart="doppelbuchung", wohnung_ids=[M3], meldungen=[m])
    p.einliefern(Signal(id="waechter-doppelbuchung-x", zeit=t("2026-11-28T10:00"),
                        quelle="waechter", absender="Wächter", rolle="system", wohnung_id=M3,
                        vorverstanden=vs))
    v = next(v for v in p.vorgaenge.values() if v.fallart == "doppelbuchung")
    assert HOLD in v.tickets and f"zentrale_planung/hold/{R5}#1" not in v.tickets
