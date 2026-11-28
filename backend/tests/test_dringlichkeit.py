"""Task 6: Dringlichkeit und Ausweich-Prüfung (Spec §4)."""
from datetime import date, timedelta

import pytest

from pipeline.dringlichkeit import (
    ausweich_suchen,
    berechnen,
    frist_fuer,
    ist_nacht,
    strenger,
    zuschlag_faellig,
)
from pipeline.kalender import Kalender
from pipeline.modell import Vorgang
from tests.conftest import M1, M2, M3, M4, R1, R3, R18, t

JETZT = t("2026-12-03T09:00")


@pytest.fixture
def kal(welt):
    return Kalender(welt.reservierungen)


def vorgang(welt, wohnung=M1, symptom="dusche_defekt", **stand):
    v = Vorgang(id=1, fallart="defekt", symptom=symptom, wohnung_ids=[wohnung],
                haus_id=welt.wohnung(wohnung).haus, eroeffnet_um=JETZT)
    v.stand[("defekt", wohnung)] = "ja"
    for (fakt, bezug), wert in stand.items():
        v.stand[(fakt, bezug)] = wert
    return v


def mit(v, fakt, bezug, wert):
    v.stand[(fakt, bezug)] = wert
    return v


def test_ausweich_frei_antwort_fehlt(welt, kal):
    d = berechnen(vorgang(welt), welt, kal, JETZT, {})
    assert d.reparatur == "mittel"
    assert d.gast == "hoch"
    assert d.ausweich_id == M2
    assert d.geprueft == [(M2, "frei bis 06.12.")]
    assert d.umzug_anbieten is True
    assert d.reservierung_id == R1
    assert d.gast_da is True
    assert d.grund == ("mittel, weil: Ausweich frei, Antwort des Gastes fehlt "
                       "(geprüft: Musterhof 2 frei bis 06.12.)")


def test_zugestimmt_niedrig(welt, kal):
    v = mit(vorgang(welt), "umzug_zustimmung", M2, "ja")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.reparatur == "niedrig"
    assert "Gast zieht um nach Musterhof 2" in d.grund
    assert d.umzug_anbieten is True


def test_abgelehnt_hoch(welt, kal):
    v = mit(vorgang(welt), "umzug_zustimmung", M2, "nein")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.reparatur == "hoch"
    assert "Gast hat den Umzug abgelehnt" in d.grund


def test_kein_ausweich_dringend(welt, kal):
    d = berechnen(vorgang(welt), welt, kal, JETZT, {M2: "eigener offener Vorgang V2"})
    assert d.reparatur == "dringend"
    assert d.ausweich_id is None
    assert d.umzug_anbieten is False
    assert d.geprueft == [(M2, "eigener offener Vorgang V2"), (M3, "belegt ab 05.12."),
                          (M4, "belegt ab 04.12.")]
    assert d.grund == (
        "dringend, weil: dusche_defekt ist Grundfunktion, kein Ausweich bis 06.12. "
        "(geprüft: Musterhof 2 eigener offener Vorgang V2; Musterhof 3 belegt ab 05.12.; "
        "Bahnblick Studio belegt ab 04.12.)"
    )


def test_zustimmung_haengt_an_der_wohnung(welt, kal):
    v = mit(vorgang(welt), "umzug_zustimmung", M2, "ja")
    d = berechnen(v, welt, kal, JETZT, {M2: "eigener offener Vorgang V2"})
    assert d.reparatur == "dringend"


def test_schweigen_hoch(welt, kal):
    v = mit(vorgang(welt), "frist_abgelaufen", f"gaestekommunikation/angebot/{R1}#1", "ja")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.reparatur == "hoch"
    assert "Gast antwortet nicht auf das Angebot" in d.grund


def test_schneller_fix(welt, kal):
    v = mit(vorgang(welt), "techniker_eta_h", "", "2")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.reparatur == "hoch"
    assert d.umzug_anbieten is False
    assert d.ausweich_id is None
    assert d.geprueft == []
    assert d.grund == "hoch, weil: Techniker behebt in 2 Std., Gast bleibt"


def test_fernseher_niedrig(welt, kal):
    d = berechnen(vorgang(welt, symptom="geraet_defekt"), welt, kal, JETZT, {})
    assert d.reparatur == "niedrig"
    assert d.gast == "normal"
    assert d.grund == "niedrig, weil: geraet_defekt ist keine Grundfunktion"


def test_gefahr(welt, kal):
    v = mit(vorgang(welt, symptom="geraet_defekt"), "gefahr", M1, "ja")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.reparatur == "dringend"
    assert d.gast == "hoch"
    assert d.grund == "dringend, weil: Gefahr gemeldet"
    assert d.ausweich_id is None
    d = berechnen(vorgang(welt, symptom="wasserschaden"), welt, kal, JETZT, {})
    assert d.reparatur == "dringend"


def test_selbsthilfe_wohnung_leer(welt, kal):
    v = mit(vorgang(welt), "gast_selbsthilfe", R1, "hotel")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.gast_da is False
    assert d.reservierung_id is None
    assert d.reparatur == "niedrig"
    assert d.gast == "normal"


def test_umgezogen_wohnung_leer(welt, kal):
    v = mit(vorgang(welt), "umgezogen", R1, "ja")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.gast_da is False
    assert d.reparatur == "niedrig"


def test_storno_zugestimmt_wohnung_leer(welt, kal):
    """R9: nach angenommenem Storno richtet sich die Reparatur nach der nächsten Anreise."""
    v = mit(vorgang(welt), "storno_zustimmung", R1, "ja")
    d = berechnen(v, welt, kal, JETZT, {})
    assert d.gast_da is False
    assert d.reparatur == "niedrig"


def test_leer(welt, kal):
    d = berechnen(vorgang(welt, wohnung=M2), welt, kal, JETZT, {})
    assert d.reparatur == "niedrig"
    assert d.gast_da is False
    d = berechnen(vorgang(welt, wohnung=M2), welt, kal, t("2026-12-05T09:00"), {})
    assert d.reparatur == "mittel"
    assert d.grund == "mittel, weil: Wohnung leer, nächste Anreise 06.12."


def test_wechseltag_anwesenheit(welt, kal):
    """R34: am Abreisetag ist der Gast bis zur Abreisezeit da, danach nicht."""
    d = berechnen(vorgang(welt, wohnung=M2), welt, kal, t("2026-12-01T09:00"), {})
    assert d.gast_da is True
    assert d.reservierung_id == R3
    d = berechnen(vorgang(welt, wohnung=M2), welt, kal, t("2026-12-01T12:00"), {})
    assert d.gast_da is False


def test_haustier_und_groesse(welt, kal):
    res = kal.reservierung(R3)
    ausweich, geprueft = ausweich_suchen(welt, kal, res, date(2026, 11, 28), 1, {})
    gruende = dict(geprueft)
    assert gruende[M1] == "zu klein (2 < 3)"
    assert gruende[M3] == "Haustier nicht erlaubt"
    assert ausweich is None or ausweich == M4


def test_ungeeignet(welt, kal):
    res = kal.reservierung(R1)
    ausweich, geprueft = ausweich_suchen(welt, kal, res, JETZT, 1, {}, frozenset({M2}))
    assert geprueft[0] == (M2, "ungeeignet laut Lagebeurteilung")
    assert ausweich is None


def test_anwesender_gast_im_kandidaten(welt, kal):
    """R34: ein Kandidat, in dem jetzt noch jemand wohnt, ist nicht frei."""
    res = kal.reservierung(R1)
    # R18 (Miniwelt 2, M2 01.12.–02.12., R53) würde M2 schon tageweise belegen;
    # hier geht es nur um die Anwesenheit nach Uhrzeit.
    kal.stornieren(R18)
    # Am 01.12. um 09:00 wohnt R3 noch in M2 (Abreise 01.12. 10:00).
    _, geprueft = ausweich_suchen(welt, kal, res, t("2026-12-01T09:00"), 1, {})
    assert geprueft[0] == (M2, "belegt bis 01.12.")


def test_hold_des_eigenen_vorgangs_zaehlt_nicht(welt, kal):
    res = kal.reservierung(R1)
    kal.hold(M2, date(2026, 12, 3), date(2026, 12, 6), vorgang_id=1)
    ausweich, _ = ausweich_suchen(welt, kal, res, JETZT, 1, {})
    assert ausweich == M2
    ausweich, geprueft = ausweich_suchen(welt, kal, res, JETZT, 7, {})
    assert geprueft[0] == (M2, "Hold V1")


def test_frist_fuer():
    seit = t("2026-12-03T09:40")
    assert frist_fuer("dringend", seit, None) == t("2026-12-03T09:55")
    assert frist_fuer("hoch", seit, None) == t("2026-12-03T11:40")
    assert frist_fuer("mittel", seit, None) == t("2026-12-03T18:00")
    assert frist_fuer("mittel", t("2026-12-03T19:00"), None) == t("2026-12-04T18:00")
    assert frist_fuer("niedrig", seit, date(2026, 12, 9)) == t("2026-12-09T12:00")
    assert frist_fuer("niedrig", seit, None) == seit + timedelta(hours=24)


def test_strenger():
    assert strenger("mittel", "hoch") == "hoch"
    assert strenger("dringend", "niedrig") == "dringend"
    assert strenger("niedrig", "niedrig") == "niedrig"


def test_nacht_und_zuschlag():
    assert ist_nacht(t("2026-12-03T22:00"))
    assert ist_nacht(t("2026-12-03T06:59"))
    assert not ist_nacht(t("2026-12-03T07:00"))
    assert not zuschlag_faellig("dringend", t("2026-12-03T09:00"))   # Donnerstag, Tag
    assert zuschlag_faellig("dringend", t("2026-12-03T23:00"))
    assert zuschlag_faellig("dringend", t("2026-12-05T12:00"))       # Samstag
    assert not zuschlag_faellig("hoch", t("2026-12-05T12:00"))
