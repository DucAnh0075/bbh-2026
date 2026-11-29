"""Task 4: Kalender, Finanzbuch, Lager (Spec §7, R3, R4, R27, R34)."""
from datetime import date

import pytest

from pipeline.einstellungen import REPO
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import HoldKonflikt, Kalender
from pipeline.lager import Lager, laden, preise_laden
from pipeline.modell import Reservierung
from tests.conftest import M2, R3, t

BEISPIEL = REPO / "beispieldaten"
ZEIT = t("2026-12-03T09:00")


def res(id, wohnung, anreise, abreise, aktiv=True, **extra) -> Reservierung:
    return Reservierung(
        id=id, wohnung_id=wohnung, anreise=anreise, abreise=abreise,
        gast_name="Test", sprache="de", erwachsene=1, kinder=0, babys=0,
        haustiere=0, notizen="", aktiv=aktiv, **extra,
    )


def d(tag: int) -> date:
    return date(2026, 12, tag)


@pytest.fixture
def kal() -> Kalender:
    return Kalender([res("RA", "A", d(5), d(8)), res("RB", "B", d(1), d(4))])


# --- Kalender -----------------------------------------------------------

def test_frei_und_grund(kal):
    assert kal.belegung("A", d(3), d(6)) == "belegt ab 05.12."
    assert kal.belegung("B", d(3), d(6)) == "belegt bis 04.12."
    assert kal.belegung("A", d(3), d(5)) is None
    assert kal.frei("A", d(3), d(5))
    assert not kal.frei("A", d(3), d(6))


def test_arbeitet_auf_kopien():
    original = res("RA", "A", d(5), d(8))
    kal = Kalender([original])
    kal.verkuerzen("RA", d(6))
    kal.stornieren("RA")
    assert original.abreise == d(8) and original.aktiv


def test_storno_gibt_frei(kal):
    kal.stornieren("RA")
    assert kal.belegung("A", d(3), d(9)) is None
    assert kal.reservierung("RA").aktiv is False


def test_inaktive_zaehlen_nicht():
    kal = Kalender([res("RX", "A", d(5), d(8), aktiv=False)])
    assert kal.frei("A", d(1), d(10))
    assert kal.reservierung_am("A", d(6)) is None
    assert kal.naechste_anreise("A", d(1)) is None


def test_hold(kal):
    hid = kal.hold("A", d(3), d(5), 7)
    assert hid == "H1"
    assert kal.belegung("A", d(3), d(5)) == "Hold V7"
    assert kal.belegung("A", d(3), d(5), ausser_vorgang=7) is None
    kal.hold_aufheben(hid)
    assert kal.belegung("A", d(3), d(5)) is None


def test_hold_sperrt_alle_kanaele(kal):
    """Mentoren 28.11.: eingehende Buchung auf eine Wohnung mit Hold wird abgelehnt."""
    kal.hold("A", d(3), d(5), 7)
    with pytest.raises(HoldKonflikt) as info:
        kal.buchen("A", d(4), d(5), "R-EXT")
    assert info.value.vorgang_id == 7
    assert "weil Hold V7" in str(info.value)
    with pytest.raises(KeyError):
        kal.reservierung("R-EXT")
    # der haltende Vorgang selbst darf buchen; ohne Überschneidung geht es auch
    assert kal.buchen("A", d(1), d(3)) == "NEU-1"
    assert kal.buchen("A", d(3), d(5), ausser_vorgang=7) == "NEU-2"


def test_buchen_ohne_id(kal):
    assert kal.buchen("C", d(1), d(2)) == "NEU-1"
    assert kal.buchen("C", d(3), d(4)) == "NEU-2"
    assert kal.buchen("C", d(5), d(6), "R99") == "R99"
    assert kal.belegung("C", d(1), d(2)) == "belegt bis 02.12."
    assert kal.wohnung_von("R99") == "C"


def test_umbuchen(kal):
    alt = kal.umbuchen("RB", "A")
    assert alt == "B"
    assert kal.wohnung_von("RB") == "A"
    assert kal.reservierung("RB").wohnung_id == "A"
    assert kal.frei("B", d(1), d(4))


def test_verkuerzen_und_sperre(kal):
    assert kal.verkuerzen("RA", d(6)) == date(2026, 12, 8)
    assert kal.belegung("A", d(6), d(8)) is None
    sid = kal.sperren("A", d(6), d(8), 3)
    assert sid == "SP1"
    assert kal.belegung("A", d(6), d(8)) == "gesperrt (V3)"
    kal.entsperren(sid)
    assert kal.frei("A", d(6), d(8))


def test_verkuerzen_nicht_verlaengern(kal):
    with pytest.raises(ValueError):
        kal.verkuerzen("RA", d(9))


def test_abreise_setzen(kal):
    """R3: ohne Richtungsprüfung, gibt die alte Abreise zurück."""
    kal.verkuerzen("RA", d(6))
    assert kal.abreise_setzen("RA", d(8)) == d(6)
    assert kal.reservierung("RA").abreise == d(8)
    assert kal.abreise_setzen("RA", d(10)) == d(8)


def test_naechste_anreise(kal):
    assert kal.naechste_anreise("A", d(3)) == date(2026, 12, 5)
    assert kal.naechste_anreise("A", d(9)) is None


def test_reservierung_am(kal):
    assert kal.reservierung_am("A", d(5)).id == "RA"
    assert kal.reservierung_am("A", d(7)).id == "RA"
    assert kal.reservierung_am("A", d(8)) is None


def test_wechseltag():
    """R34: R3 (M2, Abreise 01.12. 10:00), R18 (M2, Anreise 01.12. 15:00)."""
    r18 = "rsv-mini00000018"
    kal = Kalender([
        res(R3, M2, date(2026, 11, 28), d(1), abreise_zeit="10:00"),
        res(r18, M2, d(1), d(4), anreise_zeit="15:00", abreise_zeit="10:00"),
    ])
    assert kal.anwesend(M2, t("2026-12-01T09:00")).id == R3
    assert kal.anwesend(M2, t("2026-12-01T12:00")) is None
    assert kal.anwesend(M2, t("2026-12-01T16:00")).id == r18
    # mitten im Aufenthalt, 09:00
    assert kal.anwesend(M2, t("2026-11-29T09:00")).id == R3


def test_wechseltag_tatsaechlich():
    """Fakten eingezogen/ausgezogen verschieben die Anwesenheit nach vorn."""
    r18 = "rsv-mini00000018"
    kal = Kalender([
        res(R3, M2, date(2026, 11, 28), d(1), abreise_zeit="10:00"),
        res(r18, M2, d(1), d(4), anreise_zeit="15:00"),
    ])
    kal.ausgezogen(R3, t("2026-12-01T08:00"))
    kal.eingezogen(r18, t("2026-12-01T13:00"))
    assert kal.anwesend(M2, t("2026-12-01T09:00")) is None
    assert kal.anwesend(M2, t("2026-12-01T13:30")).id == r18


# --- Finanzbuch ---------------------------------------------------------

def test_storno_statt_loeschen():
    fb = Finanzbuch()
    b = fb.buchen(1, "V1/finanzen/ausgabe#1", "ausgabe", 95, ZEIT, "Teilkauf")
    assert b.id == "B1"
    s = fb.stornieren("B1", ZEIT, "zurück")
    assert len(fb.alle()) == 2
    assert fb.gebucht(1) == 0
    assert s.art == "storno" and s.betrag == -95 and s.bezug == "B1"
    with pytest.raises(ValueError):
        fb.stornieren("B1", ZEIT, "nochmal")
    assert not hasattr(fb, "loeschen")


def test_zwei_spalten():
    fb = Finanzbuch()
    fb.buchen(1, "V1/finanzen/obligo#1", "obligo", 180, ZEIT, "Auftrag")
    ausgabe = fb.buchen(1, "V1/finanzen/ausgabe#1", "ausgabe", 95, ZEIT, "Teil")
    fb.buchen(1, "V1/finanzen/verrechnung#1", "verrechnung", 95, ZEIT, "Lager")
    fb.buchen(1, "V1/finanzen/gutschrift#1", "gutschrift", -95, ZEIT, "Rückgabe",
              bezug=ausgabe.id)
    assert fb.zugesagt(1) == 180
    assert fb.gebucht(1) == 95
    assert fb.ohne_original() == []
    assert fb.zugesagt(2) == 0 and fb.gebucht(2) == 0


def test_obligo_storno_zaehlt_zugesagt():
    fb = Finanzbuch()
    o = fb.buchen(1, "x", "obligo", 180, ZEIT, "Auftrag")
    fb.stornieren(o.id, ZEIT, "zurückgezogen")
    assert fb.zugesagt(1) == 0 and fb.gebucht(1) == 0


def test_gutschrift_braucht_bezug():
    fb = Finanzbuch()
    with pytest.raises(ValueError):
        fb.buchen(1, "x", "gutschrift", -95, ZEIT, "ohne Bezug")
    with pytest.raises(ValueError):
        fb.buchen(1, "x", "gutschrift", -95, ZEIT, "falscher Bezug", bezug="B9")
    a = fb.buchen(1, "x", "ausgabe", 95, ZEIT, "Teil")
    with pytest.raises(ValueError):
        fb.buchen(1, "x", "gutschrift", 95, ZEIT, "positiv", bezug=a.id)
    with pytest.raises(ValueError):
        fb.buchen(1, "x", "quatsch", 1, ZEIT, "unbekannte Art")
    with pytest.raises(ValueError):
        fb.buchen(1, "x", "ausgabe", None, ZEIT, "ohne Betrag")


# --- Lager --------------------------------------------------------------

def test_lager():
    lager = Lager({"Mischbatterie": 2})
    bid = lager.entnehmen("Mischbatterie", 1, "V1/lager/entnahme#1", ZEIT)
    assert bid == "L1"
    assert lager.bestand("Mischbatterie") == 1
    assert lager.rueckbuchen(bid, ZEIT) == "L2"
    assert lager.bestand("Mischbatterie") == 2
    with pytest.raises(ValueError):
        lager.entnehmen("Mischbatterie", 3, "x", ZEIT)
    with pytest.raises(ValueError):
        lager.rueckbuchen(bid, ZEIT)
    assert [b["art"] for b in lager.bewegungen()] == ["entnahme", "rueckbuchung"]
    assert laden(BEISPIEL / "lager.json").bestand("Mischbatterie") == 2


def test_lager_bestaende_und_preise():
    lager = laden(BEISPIEL / "lager.json")
    bestaende = lager.bestaende()
    assert bestaende == {"Mischbatterie": 2, "Fernseher": 1, "Heizlüfter": 3}
    bestaende["Mischbatterie"] = 99
    assert lager.bestand("Mischbatterie") == 2
    assert lager.bestand("Unbekannt") == 0
    preise = preise_laden(BEISPIEL / "preise.json")
    assert preise == {"anfahrt": 180, "zuschlag": 120, "Mischbatterie": 95,
                      "Fernseher": 450, "Heizlüfter": 40, "hotel_nacht": 160, "High chair": 35,
                      "spaet_checkout_stunde": 15, "waesche_service": 25}
