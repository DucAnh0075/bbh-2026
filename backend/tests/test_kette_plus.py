"""Task 39: Buchungskette+ (Spec §31): Teil-Ausweich, gleiche Lücke doppelt, Hold-Kosten,
Vorab-Umzug für gefährdete Anreisen, WLAN als Grundfunktion, Kauf-Zeitfenster."""
from datetime import date
from types import SimpleNamespace

import pytest

from pipeline import dringlichkeit, eingang
from pipeline.kalender import Kalender
from pipeline.kern import bauen
from pipeline.modell import TagebuchEintrag, Vorgang
from pipeline.wegwahl import karte, waehlen
from tests.conftest import M1, M2, M3, M4, N1, R1, R8, R12, t

JETZT = t("2026-12-03T09:00")
PREISE = {"anfahrt": 180.0, "zuschlag": 120.0}
DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


@pytest.fixture
def kal(welt):
    return Kalender(welt.reservierungen)


@pytest.fixture
def k(welt, kal):
    return SimpleNamespace(welt=welt, kalender=kal, preise=PREISE, vorgaenge={})


def vorgang(welt, wohnung=M1, symptom="dusche_defekt", vid=1, fallart="defekt", **stand):
    v = Vorgang(id=vid, fallart=fallart, symptom=symptom, wohnung_ids=[wohnung],
                haus_id=welt.wohnung(wohnung).haus, eroeffnet_um=JETZT)
    if fallart == "defekt":
        v.stand[("defekt", wohnung)] = "ja"
        v.seit[("defekt", wohnung)] = JETZT
    v.stufe_seit = JETZT
    for fakt, wert in stand.items():
        v.stand[(fakt, "")] = wert
    return v


# --- Teil-Ausweich -------------------------------------------------------

def test_teil_ausweich_rest_storno(welt, kal, k):
    # R1 (M1) bis 06.12.; M2 hat einen eigenen Vorgang, M3 ist nur bis 05.12. frei
    # (R5 ab 05.12.): 2 von 3 Nächten. Reparatur erst am 08.12.
    v = vorgang(welt, reparatur_fruehestens="2026-12-08")
    d = dringlichkeit.berechnen(v, welt, kal, JETZT, {M2: "eigener offener Vorgang V2"})
    assert d.reparatur == "dringend" and d.ausweich_id is None

    assert dringlichkeit.teil_ausweich_suchen(welt, kal, kal.reservierung(R1), JETZT, 1,
                                              d.geprueft) == (M3, date(2026, 12, 5))
    kosten = (("Hold blockiert Musterhof 3: 2 Nächte", 200.0),
              ("2 Reinigungen", 140.0),
              ("Erstattung Restnächte: 1", 120.0))
    # Abweichung (Report): die Karte bietet teil_umzug neben dem Storno an ...
    wege = {x.name: x for x in karte(v, d, k)}
    assert karte(v, d, k)[0].name == "storno"
    assert wege["teil_umzug"].kosten == kosten
    assert wege["teil_umzug"].entscheider == "zentrale_planung"
    # ... und die Zentrale Planung entscheidet: dann ist teil_umzug der Weg.
    v.geltend[("weg", "")] = TagebuchEintrag(1, "weg", "teil_umzug", "", "mensch", "ZP", "s1",
                                            JETZT, JETZT)
    w = waehlen(v, d, k)
    assert w.name == "teil_umzug"
    assert w.entscheider == "zentrale_planung"
    assert w.kosten == kosten
    assert teil_grund(v, d, k) == \
        "Musterhof 3 frei bis 05.12. (2 von 3 Nächten), Rest kostenlos stornieren"


def teil_grund(v, d, k):
    from pipeline.wegwahl import _teil_weg
    return _teil_weg(v, d, k).grund


def test_teil_ausweich_aendert_reparatur_jetzt_nicht(welt, kal, k):
    # Ist die Reparatur heute möglich, bleibt es bei reparatur_jetzt (Dusche, Akt 2).
    v = vorgang(welt)
    d = dringlichkeit.berechnen(v, welt, kal, JETZT, {M2: "eigener offener Vorgang V2"})
    assert waehlen(v, d, k).name == "reparatur_jetzt"
    assert "teil_umzug" in [x.name for x in karte(v, d, k)]


# --- Gleiche Lücke doppelt ----------------------------------------------

def test_gleiche_luecke_konflikt(welt, kal, k):
    # V1 hält M2 (Hold), V2 bräuchte M2 für R1 → nur der Hold blockiert.
    kal.hold(M2, date(2026, 12, 3), date(2026, 12, 6), vorgang_id=1)
    v2 = vorgang(welt, vid=2)
    d = dringlichkeit.berechnen(v2, welt, kal, JETZT, {})
    assert d.ausweich_id is None
    assert (M2, "Hold V1") in d.geprueft
    wege = {x.name: x for x in karte(v2, d, k)}
    assert "umverteilen" in wege
    assert wege["umverteilen"].entscheider == "zentrale_planung"
    assert wege["umverteilen"].grund == "Musterhof 2 nur durch Hold V1 blockiert"


def test_umverteilen_nicht_bei_echter_belegung(welt, kal, k):
    # Eine Buchung (kein Hold) blockiert: keine Umverteilung.
    v = vorgang(welt)
    d = dringlichkeit.berechnen(v, welt, kal, JETZT, {M2: "eigener offener Vorgang V2"})
    assert "umverteilen" not in [x.name for x in karte(v, d, k)]


# --- Hold lehnt Buchung ab ----------------------------------------------

def test_hold_lehnt_buchung_ab_kosten():
    p = bauen("mini", t("2026-12-03T08:55"), stufe2=False)
    p.vorspulen(t("2026-12-03T09:00"))
    p.einliefern(eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "Dusche kaputt.",
                                   p.welt, verstanden=DUSCHE, reservierung=R1))
    v1 = p.vorgaenge[1]
    assert v1.weg.name == "umzug"
    assert p.kalender.belegung(M2, date(2026, 12, 4), date(2026, 12, 6), ausser_vorgang=99) \
        == "Hold V1"

    zeilen = p.einliefern(eingang.kalender(t("2026-12-03T09:05"), "buchung", wohnung=M2,
                                           von=date(2026, 12, 4), bis=date(2026, 12, 6),
                                           welt=p.welt))
    ignoriert = [z for z in zeilen if z.art == "IGNORIERT"]
    assert ignoriert and "weil Hold V1" in ignoriert[0].text and ignoriert[0].vorgang_id == 1

    assert p.kalender.belegung(M2, date(2026, 12, 4), date(2026, 12, 6),
                               ausser_vorgang=1) is None   # Buchung kam nicht an

    # KERN-BEDARF (siehe Report): der Kern trägt die Ablehnung als Fakt
    # `buchung_abgelehnt` (Bezug = gehaltene Wohnung) am Holder ein und rechnet ihn neu.
    # Bis dahin setzt der Test den Stand direkt und rechnet die Karte nach.
    v1.stand[("buchung_abgelehnt", M2)] = "2026-12-04/2026-12-06"
    umzug = karte(v1, v1.dringlichkeit, p._kontext())[0]
    assert umzug.name == "umzug"
    assert ("Entgangener Umsatz Musterhof 2: 2 Nächte", 300.0) in umzug.kosten


# --- Anreise gefährdet → Vorab-Umzug ------------------------------------

def test_anreise_gefaehrdet_vorab_umzug(welt, kal, k):
    # R12 (M1, 09.–11.12.) ist noch nicht angereist; M3 ist ab 09.12. frei.
    v = vorgang(welt, symptom=None, fallart="anreise_gefaehrdet", betrifft_res=R12,
                anreise="2026-12-09", reparatur_fruehestens="2026-12-10")
    d = dringlichkeit.Dringlichkeit("niedrig", "normal", "kein Defekt-Vorgang", False, None,
                                    None, False, [])
    w = waehlen(v, d, k)
    assert w.name == "vorab_umzug"
    assert w.entscheider == "zentrale_planung"
    assert w.grund == "Anreise am 09.12. gefährdet, Musterhof 3 frei bis 11.12."
    assert w.kosten == (("Hold blockiert Musterhof 3: 2 Nächte", 200.0),)
    assert [x.name for x in karte(v, d, k)] == ["vorab_umzug", "storno"]


def test_anreise_gefaehrdet_ohne_ausweich_storno(welt, kal, k):
    kal.hold(M3, date(2026, 12, 9), date(2026, 12, 11), vorgang_id=5)
    kal.hold(M2, date(2026, 12, 9), date(2026, 12, 11), vorgang_id=5)
    kal.hold(M4, date(2026, 12, 9), date(2026, 12, 11), vorgang_id=5)
    v = vorgang(welt, symptom=None, fallart="anreise_gefaehrdet", betrifft_res=R12,
                anreise="2026-12-09")
    d = dringlichkeit.Dringlichkeit("niedrig", "normal", "", False, None, None, False, [])
    w = waehlen(v, d, k)
    assert w.name == "storno"
    assert w.kosten == (("Erstattung Restnächte: 2", 200.0),)


# --- WLAN als Grundfunktion ---------------------------------------------

def test_wlan_grundfunktion_geschaeftsreise(welt, kal):
    res = kal.reservierung(R8)
    assert res.zweck == "business" and (res.abreise - res.anreise).days == 3
    v = vorgang(welt, wohnung=N1, symptom="kein_internet")
    d = dringlichkeit.berechnen(v, welt, kal, t("2026-11-29T12:00"), {})
    assert d.gast == "hoch"
    assert "keine Grundfunktion" not in d.grund
    assert dringlichkeit.ist_grundfunktion("kein_internet", res)


def test_wlan_urlaub_keine_grundfunktion(welt, kal):
    res = kal.reservierung(R1)   # leisure
    assert not dringlichkeit.ist_grundfunktion("kein_internet", res)
    v = vorgang(welt, symptom="kein_internet")
    d = dringlichkeit.berechnen(v, welt, kal, JETZT, {})
    assert d.gast == "normal" and d.reparatur == "niedrig"


# --- Kauf-Zeitfenster ---------------------------------------------------

def test_kauf_zeitfenster():
    # Sa 28.11. → Läden bis 20:00; So 29.11. → nur Lager (None).
    assert dringlichkeit.kauf_frist(t("2026-11-28T10:00"), "DE") == t("2026-11-28T20:00")
    assert dringlichkeit.kauf_frist(t("2026-11-29T10:00"), "DE") is None
    assert dringlichkeit.kauf_frist(t("2026-11-29T10:00"), "AT") is None
    # Nach Ladenschluss hat heute kein Laden mehr offen: nur Lager.
    assert dringlichkeit.kauf_frist(t("2026-11-28T21:00"), "DE") is None
    assert dringlichkeit.kauf_frist(t("2026-11-30T08:00"), "AT") == t("2026-11-30T20:00")
