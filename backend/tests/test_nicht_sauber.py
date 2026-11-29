"""Task 18: Workflow „Nicht sauber“ mit Scan-Bestätigung (Spec §6, R17, R41)."""
from pathlib import Path

from pipeline import eingang
from pipeline.kern import bauen
from tests.conftest import M2, M3, t

DATEN = Path(__file__).resolve().parent.parent / "beispieldaten"
NACH = "reinigung/nacharbeit#1"


def neu():
    return bauen("mini", t("2026-12-05T10:00"))


def scannen(p, datei, wohnung=M2, **kw):
    signale = eingang.scan(DATEN / datei, wohnung, p.uhr.jetzt(), p.welt, **kw)
    for s in signale:
        p.einliefern(s)
    return signale


def test_scan_nacharbeit():
    p = neu()
    scannen(p, "scan_nacharbeit.json")
    vs = [v for v in p.vorgaenge.values() if v.fallart == "nicht_sauber"]
    assert len(vs) == 1
    v = vs[0]
    t1 = v.tickets[NACH]
    assert t1.status == "ausgefuehrt"
    assert dict(t1.soll.details)["an"] == "Putzteam Süd"
    assert t1.soll.frist == t("2026-12-06T12:00")


def test_scan_bereit_schliesst():
    p = neu()
    scannen(p, "scan_nacharbeit.json")
    p.vorspulen(t("2026-12-05T14:00"))
    scannen(p, "scan_bereit.json")
    v = next(v for v in p.vorgaenge.values() if v.fallart == "nicht_sauber")
    assert v.wert("bezugsfertig", M2) == "ja"
    assert v.tickets[NACH].status == "erledigt"
    assert v.status == "erledigt"


def test_bereit_ohne_vorgang_macht_nichts():
    p = neu()
    scannen(p, "scan_bereit.json", wohnung=M3)
    assert not [v for v in p.vorgaenge.values() if v.fallart == "nicht_sauber"]
    assert not p.vorgaenge


def test_unklar_fordert_nach():
    p = neu()
    scannen(p, "scan_unklar.json")
    v = next(v for v in p.vorgaenge.values() if v.fallart == "nicht_sauber")
    assert v.wert("nachscan", "Bad") == "ja"
    t1 = v.tickets["reinigung/nachscan/Bad#1"]
    assert t1.status == "ausgefuehrt"
    d = dict(t1.soll.details)
    assert d["an"] == "Putzteam Süd" and d["wohnung"] == M2 and d["raum"] == "Bad"
    assert t1.soll.frist == t("2026-12-06T12:00")
    assert "Bad" in t1.soll.ergebnis
    # Ein bestätigender Scan nach der Nacharbeit erledigt den Nachscan.
    p.vorspulen(t("2026-12-05T14:00"))
    scannen(p, "scan_bereit.json")
    assert v.tickets["reinigung/nachscan/Bad#1"].status == "erledigt"


def test_alter_scan_zaehlt_nicht():
    p = neu()
    scannen(p, "scan_unklar.json")
    p.vorspulen(t("2026-12-05T12:00"))
    p.einliefern(eingang.plan(t("2026-12-05T12:00"), "reinigung_fertig", p.welt, wohnung=M2))
    p.vorspulen(t("2026-12-05T14:00"))
    start = len(p.protokoll.zeilen)
    scannen(p, "scan_bereit.json", aufgenommen_um=t("2026-12-05T11:00"))
    v = next(v for v in p.vorgaenge.values() if v.fallart == "nicht_sauber")
    assert any(z.art == "IGNORIERT" and "veraltet" in z.text for z in p.protokoll.zeilen[start:])
    assert v.wert("bezugsfertig", M2) != "ja"
    assert v.tickets["reinigung/nachscan/Bad#1"].status != "erledigt"
    assert v.status == "offen"
