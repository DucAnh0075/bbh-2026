"""Task 8: Außenwelt – Ausführen, Gegenzug, Ändern (Spec §7, V3, R3, R12, R36, R38)."""
from datetime import date

import pytest

from pipeline.aussenwelt import Aussenwelt, GegenzugErgebnis
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import Kalender
from pipeline.lager import Lager
from pipeline.modell import AbteilungsTicket, Reservierung, SollTicket
from tests.conftest import t

JETZT = t("2026-12-03T09:00")


def d(tag: int) -> date:
    return date(2026, 12, tag)


@pytest.fixture
def aw() -> Aussenwelt:
    r = Reservierung(
        id="R", wohnung_id="A", anreise=d(1), abreise=d(6), gast_name="Test",
        sprache="de", erwachsene=1, kinder=0, babys=0, haustiere=0, notizen="", aktiv=True,
    )
    return Aussenwelt(Kalender([r]), Finanzbuch(), Lager({"Mischbatterie": 2}))


def ticket(schluessel: str, aktion: str, ergebnis: str = "Ergebnis",
           betrag: float | None = None, **details: str) -> AbteilungsTicket:
    abteilung = schluessel.split("/")[0]
    soll = SollTicket(schluessel=schluessel, abteilung=abteilung, aktion=aktion,
                      ergebnis=ergebnis, betrag_eur=betrag, details=tuple(details.items()))
    return AbteilungsTicket(f"V1/{schluessel}", 1, soll)


def test_auftrag_posteingang_und_rueckzug(aw):
    tk = ticket("handwerker/auftrag/A#1", "auftrag", "Dusche reparieren", an="Firma X")
    beleg = aw.ausfuehren(tk, JETZT)
    assert beleg == "PE-1" and aw.belege[tk.id] == "PE-1"
    eintrag = aw.posteingang["handwerker"][0]
    assert eintrag == {"ticket": tk.id, "art": "auftrag", "text": "Dusche reparieren",
                       "an": "Firma X", "zeit": JETZT}
    erg = aw.gegenzug(tk, JETZT)
    assert erg.ok is True
    assert len(aw.posteingang["handwerker"]) == 2
    assert aw.posteingang["handwerker"][1]["art"] == "zurueckgezogen"


def test_vor_ort_kein_gegenzug(aw):
    tk = ticket("handwerker/auftrag/A#1", "auftrag")
    aw.ausfuehren(tk, JETZT)
    aw.merken(tk.id, "vor_ort")
    erg = aw.gegenzug(tk, JETZT)
    assert erg == GegenzugErgebnis(False, "Handwerker ist schon vor Ort")
    assert len(aw.posteingang["handwerker"]) == 1


def test_buchung_und_storno(aw):
    tk = ticket("finanzen/obligo/A#1", "buchung", "Auftrag Handwerker", 180,
                buchungsart="obligo")
    beleg = aw.ausfuehren(tk, JETZT)
    assert beleg == "B1"
    assert aw.finanzbuch.zugesagt(1) == 180
    assert aw.gegenzug(tk, JETZT).ok is True
    assert aw.finanzbuch.zugesagt(1) == 0
    alle = aw.finanzbuch.alle()
    assert len(alle) == 2
    assert alle[1].art == "storno" and alle[1].grund.startswith("Gegenbuchung: ")


def test_gutschrift_mit_bezug(aw):
    aus = ticket("finanzen/ausgabe/Mischbatterie#1", "buchung", "Teil gekauft", 95,
                 buchungsart="ausgabe")
    gut = ticket("finanzen/gutschrift/Mischbatterie#1", "buchung", "Teil zurück", -95,
                 buchungsart="gutschrift", bezug_ticket="finanzen/ausgabe/Mischbatterie#1")
    aw.ausfuehren(aus, JETZT)
    beleg = aw.ausfuehren(gut, JETZT)
    assert aw.finanzbuch.gebucht(1) == 0
    gutschrift = next(b for b in aw.finanzbuch.alle() if b.id == beleg)
    assert gutschrift.bezug == "B1"


def test_teilkauf_gekauft(aw):
    tk = ticket("lager/teilkauf/Mischbatterie#1", "teilkauf", teil="Mischbatterie")
    aw.ausfuehren(tk, JETZT)
    aw.merken(tk.id, "gekauft")
    erg = aw.gegenzug(tk, JETZT)
    assert erg.ok is False and erg.text == "Teil schon gekauft"
    aw.merken(tk.id, "verbaut")
    assert aw.gegenzug(tk, JETZT) == GegenzugErgebnis(False, "Teil schon verbaut")


def test_teilkauf_storniert(aw):
    tk = ticket("lager/teilkauf/Mischbatterie#1", "teilkauf", teil="Mischbatterie")
    aw.ausfuehren(tk, JETZT)
    assert aw.gegenzug(tk, JETZT).ok is True
    assert aw.posteingang["lager"][1]["art"] == "storniert"


def test_lagerentnahme(aw):
    tk = ticket("lager/entnahme/Mischbatterie#1", "lagerentnahme", teil="Mischbatterie")
    beleg = aw.ausfuehren(tk, JETZT)
    assert beleg == "L1"
    assert aw.lager.bestand("Mischbatterie") == 1
    assert aw.gegenzug(tk, JETZT).ok is True
    assert aw.lager.bestand("Mischbatterie") == 2

    tk2 = ticket("lager/entnahme/Mischbatterie#2", "lagerentnahme", teil="Mischbatterie")
    aw.ausfuehren(tk2, JETZT)
    aw.merken(tk2.id, "verbaut")
    assert aw.gegenzug(tk2, JETZT) == GegenzugErgebnis(False, "Teil schon verbaut")
    assert aw.lager.bestand("Mischbatterie") == 1


def test_hold_und_umbuchung(aw):
    kal = aw.kalender
    hold = ticket("objektbetreuung/hold/B#1", "hold", wohnung="B",
                  von=d(3).isoformat(), bis=d(6).isoformat())
    beleg = aw.ausfuehren(hold, JETZT)
    assert beleg == "H1"
    assert kal.belegung("B", d(3), d(6)) == "Hold V1"
    assert aw.gegenzug(hold, JETZT).ok is True
    assert kal.frei("B", d(3), d(6))

    umb = ticket("objektbetreuung/umbuchung/R#1", "umbuchung", res="R", nach="B")
    assert aw.ausfuehren(umb, JETZT) == "A"
    assert kal.wohnung_von("R") == "B"
    assert aw.gegenzug(umb, JETZT).ok is True
    assert kal.wohnung_von("R") == "A"


def test_umbuchung_mit_eigenem_hold(aw):
    hold = ticket("objektbetreuung/hold/B#1", "hold", wohnung="B",
                  von=d(1).isoformat(), bis=d(6).isoformat())
    aw.ausfuehren(hold, JETZT)
    umb = ticket("objektbetreuung/umbuchung/R#1", "umbuchung", res="R", nach="B")
    assert aw.ausfuehren(umb, JETZT) == "A"
    assert aw.kalender.wohnung_von("R") == "B"


def test_umbuchung_auf_fremden_hold_abgelehnt(aw):
    aw.kalender.hold("B", d(1), d(6), vorgang_id=2)
    umb = ticket("objektbetreuung/umbuchung/R#1", "umbuchung", res="R", nach="B")
    with pytest.raises(ValueError, match="Hold V2"):
        aw.ausfuehren(umb, JETZT)
    assert aw.kalender.wohnung_von("R") == "A"
    assert umb.id not in aw.belege


def test_umbuchung_gegenzug_scheitert_sauber(aw):
    umb = ticket("objektbetreuung/umbuchung/R#1", "umbuchung", res="R", nach="B")
    aw.ausfuehren(umb, JETZT)
    aw.kalender.buchen("A", d(2), d(4))
    erg = aw.gegenzug(umb, JETZT)
    assert erg.ok is False and "belegt" in erg.text
    assert aw.kalender.wohnung_von("R") == "B"


def test_verkuerzen_und_sperre(aw):
    kal = aw.kalender
    ver = ticket("objektbetreuung/verkuerzen/R#1", "verkuerzen", res="R",
                 abreise=d(4).isoformat())
    assert aw.ausfuehren(ver, JETZT) == "2026-12-06"
    assert kal.reservierung("R").abreise == d(4)
    assert aw.gegenzug(ver, JETZT).ok is True
    assert kal.reservierung("R").abreise == d(6)

    sp = ticket("objektbetreuung/sperre/C#1", "sperre", wohnung="C",
                von=d(3).isoformat(), bis=d(5).isoformat())
    assert aw.ausfuehren(sp, JETZT) == "SP1"
    assert kal.belegung("C", d(3), d(5)).startswith("gesperrt")
    assert aw.gegenzug(sp, JETZT).ok is True
    assert kal.frei("C", d(3), d(5))


def test_verkuerzen_gegenzug_scheitert_sauber(aw):
    ver = ticket("objektbetreuung/verkuerzen/R#1", "verkuerzen", res="R",
                 abreise=d(4).isoformat())
    aw.ausfuehren(ver, JETZT)
    aw.kalender.buchen("A", d(4), d(8))
    erg = aw.gegenzug(ver, JETZT)
    assert erg.ok is False
    assert aw.kalender.reservierung("R").abreise == d(4)


def test_nachricht_beim_gast(aw):
    tk = ticket("gaestekommunikation/info/R/code#1", "nachricht", res="R", text="Hallo",
                stand='{"dauer": "13:00"}')
    assert aw.ausfuehren(tk, JETZT) == "N-1"
    nachricht = aw.gast_nachrichten["R"][0]
    assert nachricht["text"] == "Hallo"
    assert nachricht["stand"] == {"dauer": "13:00"}
    erg = aw.gegenzug(tk, JETZT)
    assert erg.ok is True and erg.text == "zurückgenommen"
    assert len(aw.gast_nachrichten["R"]) == 1


def test_nachricht_ohne_stand(aw):
    tk = ticket("gaestekommunikation/angebot/R#1", "angebot", res="R", text="Angebot")
    aw.ausfuehren(tk, JETZT)
    assert aw.gast_nachrichten["R"][0]["stand"] == {}


def test_aendern_betrag(aw):
    alt = ticket("finanzen/obligo/A#1", "buchung", "Auftrag", 180, buchungsart="obligo")
    aw.ausfuehren(alt, JETZT)
    neu = ticket("finanzen/obligo/A#1", "buchung", "Auftrag", 300, buchungsart="obligo")
    beleg = aw.aendern(neu, alt.soll, JETZT)
    assert beleg == "B3" and aw.belege[neu.id] == "B3"
    assert aw.finanzbuch.zugesagt(1) == 300
    assert len(aw.finanzbuch.alle()) == 3


def test_aendern_gleicher_betrag_ok(aw):
    alt = ticket("finanzen/obligo/A#1", "buchung", "Auftrag", 180, buchungsart="obligo")
    aw.ausfuehren(alt, JETZT)
    neu = ticket("finanzen/obligo/A#1", "buchung", "Auftrag neu", 180, buchungsart="obligo")
    assert aw.aendern(neu, alt.soll, JETZT) == "ok"
    assert len(aw.finanzbuch.alle()) == 1


def test_aendern_posteingang_und_hold(aw):
    alt = ticket("handwerker/auftrag/A#1", "auftrag", "alt")
    aw.ausfuehren(alt, JETZT)
    neu = ticket("handwerker/auftrag/A#1", "auftrag", "neu")
    assert aw.aendern(neu, alt.soll, JETZT) == "ok"
    assert aw.posteingang["handwerker"][1]["art"] == "aenderung"
    assert aw.posteingang["handwerker"][1]["text"] == "neu"

    h_alt = ticket("objektbetreuung/hold/B#1", "hold", wohnung="B",
                   von=d(3).isoformat(), bis=d(6).isoformat())
    aw.ausfuehren(h_alt, JETZT)
    h_neu = ticket("objektbetreuung/hold/B#1", "hold", wohnung="B",
                   von=d(3).isoformat(), bis=d(8).isoformat())
    beleg = aw.aendern(h_neu, h_alt.soll, JETZT)
    assert beleg == "H2" and aw.belege[h_neu.id] == "H2"
    assert aw.kalender.belegung("B", d(6), d(8)) == "Hold V1"


def test_unbekannte_aktion(aw):
    with pytest.raises(ValueError):
        aw.ausfuehren(ticket("x/y#1", "zaubern"), JETZT)
