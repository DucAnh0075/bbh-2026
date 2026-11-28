"""Task 9a: Wegwahl, Buchungskette, Kostenkarte (Spec §4.2, §4.3; R9, R24, R25, R34)."""
from datetime import date
from types import SimpleNamespace

import pytest

from pipeline import regeln
from pipeline.kalender import Kalender
from pipeline.modell import Dringlichkeit, TagebuchEintrag, Vorgang
from pipeline.wegwahl import karte, kette, waehlen
from tests.conftest import M1, M2, N3, R1, R10, R12, t

JETZT = t("2026-12-03T09:00")
PREISE = {"anfahrt": 180.0, "zuschlag": 120.0}


@pytest.fixture
def k(welt):
    # Duck-Typ für den Kontext aus Task 9: nur die Attribute, die wegwahl liest.
    return SimpleNamespace(welt=welt, kalender=Kalender(welt.reservierungen), preise=PREISE)


def vorgang(welt, wohnung=M1, symptom="dusche_defekt", stufe_seit=JETZT, **stand):
    v = Vorgang(id=1, fallart="defekt", symptom=symptom, wohnung_ids=[wohnung],
                haus_id=welt.wohnung(wohnung).haus, eroeffnet_um=JETZT)
    v.stand[("defekt", wohnung)] = "ja"
    v.seit[("defekt", wohnung)] = JETZT
    v.stufe_seit = stufe_seit
    for fakt, wert in stand.items():
        v.stand[(fakt, "")] = wert
    return v


def dring(reparatur="dringend", gast_da=True, res=R1, ausweich=None, umzug=False):
    return Dringlichkeit(reparatur=reparatur, gast="hoch" if gast_da else "normal", grund="",
                         gast_da=gast_da, reservierung_id=res if gast_da else None,
                         ausweich_id=ausweich, umzug_anbieten=umzug, geprueft=[])


def test_umzug(welt, k):
    w = waehlen(vorgang(welt), dring(reparatur="mittel", ausweich=M2, umzug=True), k)
    assert w.name == "umzug"
    assert w.entscheider == "zentrale_planung"
    assert w.grund == "gleichwertige Wohnung frei: Musterhof 2"
    assert w.kosten == (("Hold blockiert Musterhof 2: 3 Nächte", 450.0), ("2 Reinigungen", 140.0))


def test_umzug_abgelehnt_kein_umzug(welt, k):
    # R25: abgelehnt → kein Umzug mehr, sondern Reparatur
    v = vorgang(welt)
    v.stand[("umzug_zustimmung", M2)] = "nein"
    w = waehlen(v, dring(reparatur="hoch", ausweich=M2, umzug=True), k)
    assert w.name == "reparatur_jetzt"


def test_reparatur_jetzt(welt, k):
    w = waehlen(vorgang(welt), dring(), k)
    assert w.name == "reparatur_jetzt"
    assert w.kosten == (("Anfahrt", 180.0),)
    assert w.entscheider == "objektbetreuung"
    assert w.wer == "handwerker"
    assert w.grund == "kein Ausweich, Reparatur heute möglich"


def test_reparatur_jetzt_mit_eta(welt, k):
    w = waehlen(vorgang(welt, techniker_eta_h="2"), dring(reparatur="hoch"), k)
    assert w.name == "reparatur_jetzt"
    assert w.grund == "Behebung in 2 Std., Gast bleibt"


def test_storno_weil_teil_spaet(welt, k):
    w = waehlen(vorgang(welt, reparatur_fruehestens="2026-12-08"), dring(), k)
    assert w.name == "storno"
    assert w.kosten == (("Erstattung Restnächte: 3", 360.0),)
    assert w.entscheider == "gaesteservice"
    assert w.grund == "kein Ausweich, Reparatur frühestens 08.12."


def test_storno_weil_niemand_erreichbar(welt, k):
    w = waehlen(vorgang(welt, stufe_seit=t("2026-12-05T14:00")), dring(), k)
    assert w.name == "storno"
    assert w.kosten == (("Erstattung Restnächte: 1", 120.0),)
    assert w.grund == "kein Ausweich, Handwerker nicht erreichbar"


def test_notdienst_ist_erreichbar(welt, k, monkeypatch):
    # Heizung über das Gewerk (R42): der Nordstadt-Betrieb hat Wochenend-Notdienst.
    monkeypatch.setitem(regeln.GEWERK, "keine_heizung", "heizung")
    v = vorgang(welt, wohnung=N3, symptom="keine_heizung", stufe_seit=t("2026-11-28T10:00"))
    w = waehlen(v, dring(res=R10), k)
    assert w.name == "reparatur_jetzt"
    assert w.kosten == (("Anfahrt", 180.0), ("Zuschlag", 120.0))


def test_extern(welt, k):
    w = waehlen(vorgang(welt, ursache_extern="anbieter"), dring(), k)
    assert w.name == "extern"
    assert w.kosten == ()
    assert w.entscheider == "objektbetreuung"
    assert w.grund == "Ursache liegt bei: anbieter"
    v = vorgang(welt)
    v.ursache = 5
    w = waehlen(v, dring(), k)
    assert w.name == "extern"
    assert "Haus-Vorgang V5" in w.grund


def test_selbsthilfe(welt, k):
    v = vorgang(welt, auslage_eur="150")
    v.stand[("gast_selbsthilfe", R1)] = "hotel"
    w = waehlen(v, dring(reparatur="niedrig", gast_da=False), k)
    assert w.name == "entschaedigen"
    assert w.kosten == (("Auslage des Gastes", 150.0),)
    assert w.entscheider == "gaesteservice"
    assert w.grund == "Gast hat sich selbst geholfen (hotel)"


def test_spaeter(welt, k):
    w = waehlen(vorgang(welt, symptom="geraet_defekt"), dring(reparatur="niedrig"), k)
    assert w.name == "reparatur_spaeter"
    assert "09.12." in w.grund
    assert w.kosten == (("Anfahrt", 180.0),)


def test_gefahr_ohne_gast_nicht_spaeter(welt, k):
    # R25: Gefahr ist immer dringend, auch wenn die Wohnung leer ist.
    w = waehlen(vorgang(welt, symptom="gasgeruch"), dring(gast_da=False), k)
    assert w.name == "reparatur_jetzt"


def test_reinigung_ohne_kosten(welt, k):
    w = waehlen(vorgang(welt, symptom="abfluss_verstopft"), dring(reparatur="niedrig"), k)
    assert w.name == "reparatur_spaeter"
    assert w.wer == "reinigung"
    assert w.kosten == ()


def test_mensch_uebersteuert(welt, k):
    v = vorgang(welt)
    v.stand[("weg", "")] = "reparatur_jetzt"
    v.geltend[("weg", "")] = TagebuchEintrag(
        nr=1, fakt="weg", wert="reparatur_jetzt", bezug="", rolle="mensch", absender="Pult",
        signal_id="s1", gemeldet_um=JETZT, gilt_ab=JETZT)
    w = waehlen(v, dring(reparatur="mittel", ausweich=M2, umzug=True), k)
    assert w.name == "reparatur_jetzt"
    assert w.grund == "von einem Menschen entschieden"
    assert w.kosten == (("Anfahrt", 180.0),)


def test_storno_bleibt_nach_zustimmung(welt, k):
    # R9: nach der Zustimmung ändert sich der Weg nicht mehr.
    v = vorgang(welt, reparatur_fruehestens="2026-12-08")
    v.weg = waehlen(v, dring(), k)
    assert v.weg.name == "storno"
    v.stand[("storno_zustimmung", R1)] = "ja"
    w = waehlen(v, dring(reparatur="niedrig", gast_da=False), k)
    assert w == v.weg
    assert w.name == "storno"
    assert w.kosten == (("Erstattung Restnächte: 3", 360.0),)


def test_kette(welt, k):
    v = vorgang(welt)
    kt = kette(v, dring(), k)
    assert kt.gast_bis == date(2026, 12, 6)
    assert kt.naechste_anreise == date(2026, 12, 9)
    assert kt.naechste_res == R12
    assert kt.luecke_tage == 3
    assert kt.reparatur_fruehestens is None
    assert kt.gefaehrdet is False
    v.stand[("reparatur_fruehestens", "")] = "2026-12-08"
    kt = kette(v, dring(), k)
    assert kt.reparatur_fruehestens == date(2026, 12, 8)
    assert kt.gefaehrdet is True


def test_karte(welt, k):
    v = vorgang(welt)
    d = dring(reparatur="mittel", ausweich=M2, umzug=True)
    wege = karte(v, d, k)
    assert [w.name for w in wege] == ["umzug", "reparatur_jetzt", "storno"]
    assert wege[0].grund == "gleichwertige Wohnung frei: Musterhof 2"
    assert all(w.grund == "möglich" for w in wege[1:])
    assert wege[1].kosten == (("Anfahrt", 180.0),)
    assert wege[2].kosten == (("Erstattung Restnächte: 3", 360.0),)


def test_karte_extern_ohne_reparatur(welt, k):
    wege = karte(vorgang(welt, ursache_extern="hausverwaltung"), dring(), k)
    assert [w.name for w in wege] == ["extern", "storno"]
