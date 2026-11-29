"""K3: Kern-Patch Rest (KERN-BEDARF aus T25, T31, T32, T34, T35, T39, K2). Miniwelt."""
import json
from datetime import date
from types import SimpleNamespace

import pytest

from pipeline import eingang, gemini, ki_kontext, sichten, szenario, tagebuch
from pipeline.aussenwelt import Aussenwelt
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import Kalender
from pipeline.kern import bauen
from pipeline.lager import Lager
from pipeline.modell import (AbteilungsTicket, Meldung, Reservierung, Ressource, SollTicket,
                             TagebuchEintrag, Vorgang)
from pipeline.workflows import defekt
from tests.conftest import M1, M2, N1, R1, R12, t

JETZT = t("2026-12-03T09:00")
DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


def neu(start="2026-12-03T08:55"):
    return bauen("mini", t(start), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def arten(zeilen, art):
    return [z for z in zeilen if z.art == art]


# ---------- Außenwelt (1–3) ----------

@pytest.fixture
def aw() -> Aussenwelt:
    r = Reservierung(id="R", wohnung_id="A", anreise=date(2026, 12, 1),
                     abreise=date(2026, 12, 6), gast_name="Test", sprache="de", erwachsene=1,
                     kinder=0, babys=0, haustiere=0, notizen="", aktiv=True)
    return Aussenwelt(Kalender([r]), Finanzbuch(), Lager({}))


def ticket(schluessel, aktion, **details):
    soll = SollTicket(schluessel=schluessel, abteilung=schluessel.split("/")[0], aktion=aktion,
                      ergebnis="Ergebnis", details=tuple(details.items()))
    return AbteilungsTicket(f"V1/{schluessel}", 1, soll)


def test_storno_kulanz_ausfuehren_ohne_gegenzug(aw):
    tk = ticket("gaesteservice/storno_kulanz/R#1", "storno_kulanz", res="R")
    assert aw.ausfuehren(tk, JETZT) == "R"
    assert aw.kalender.reservierung("R").aktiv is False
    assert aw.ressourcen[-1] == Ressource("kalender", "A", t("2026-12-01T00:00"),
                                          t("2026-12-06T00:00"))
    erg = aw.gegenzug(tk, JETZT)
    assert erg.ok is False and erg.text == "Gast hat die Bestätigung"


def test_kredit_fester_posteingang(aw):
    tk = ticket("gaesteservice/verlaengerung_freigabe/R#1", "kredit", res="R")
    aw.ausfuehren(tk, JETZT)
    assert aw.posteingang["finanzen"][0]["art"] == "kredit"
    assert aw.gegenzug(tk, JETZT).ok
    assert aw.posteingang["finanzen"][1]["art"] == "zurueckgezogen"


def test_automatik_fortsetzen_und_gegenzug(aw):
    aw.automatik.aussetzen("R")
    tk = ticket("automatik/fortsetzen/R#1", "automatik_fortsetzen", res="R")
    assert aw.ausfuehren(tk, JETZT) == "R"
    assert not aw.automatik.ist_ausgesetzt("R")
    assert aw.gegenzug(tk, JETZT).ok
    assert aw.automatik.ist_ausgesetzt("R")


# ---------- frist_genannt (4) ----------

def test_frist_genannt_an_jedem_problem():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche und Licht kaputt, bitte bis Freitag.",
        {"frist_genannt": "2026-12-04",
         "probleme": [{"fallart": "defekt", "symptom": "dusche_defekt", "objekt": "wohnung",
                       "meldungen": [["defekt", "ja"]]},
                      {"fallart": "nicht_sauber", "symptom": None, "objekt": "wohnung",
                       "meldungen": []}]},
        reservierung=R1)
    assert len(p.vorgaenge) == 2
    for v in p.vorgaenge.values():
        assert [e.wert for e in v.tagebuch if e.fakt == "frist_genannt"] == ["2026-12-04"]


def test_frist_genannt_prompt_und_kontext(welt):
    s = eingang.nachricht(JETZT, "gast", "G", "bis Mittwoch", welt, reservierung=R1)
    assert ki_kontext.verstehen(s, welt)["zeit"] == JETZT.isoformat()
    assert "ISO" in gemini.PROMPT_VERSTEHEN and "`zeit`" in gemini.PROMPT_VERSTEHEN
    assert gemini.PROMPT_VERSION == "v2"      # Schema unverändert: Aufzeichnungen gelten weiter


# ---------- liest (5) ----------

def test_workflow_liest_erweitert_abhaengig(monkeypatch):
    monkeypatch.setattr(defekt, "liest", lambda v, k: {("code", "schloss-x")}, raising=False)
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    assert ("code", "schloss-x") in p.vorgaenge[1].abhaengig


# ---------- befall, Folge-Vorgänge je Anreise (6) ----------

def test_befall_ist_fallart_fuer_gemini():
    assert "befall" in ki_kontext.FALLARTEN
    assert "befall" in gemini.SCHEMA_VERSTEHEN["properties"]["fallart"]["enum"]


def _anreisen(*res_ids):
    def folgevorgaenge(v, k):
        return [{"fallart": "anreise_gefaehrdet", "meldungen": [
            Meldung("betrifft_res", r), Meldung("anreise", "2026-12-09"),
            Meldung("reparatur_fruehestens", "2026-12-10")]} for r in res_ids]
    return folgevorgaenge


def test_folgevorgang_je_anreise(monkeypatch):
    monkeypatch.setattr(defekt, "folgevorgaenge", _anreisen(R12, R1), raising=False)
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    p.durchrechnen(p.vorgaenge[1], t("2026-12-03T09:01"))
    kinder = [v for v in p.vorgaenge.values() if v.fallart == "anreise_gefaehrdet"]
    assert sorted(v.wert("betrifft_res") for v in kinder) == sorted([R12, R1])


# ---------- Hold, Wegwahl, Teilkauf (7) ----------

def test_hold_konflikt_fakt_am_holder():
    assert "buchung_abgelehnt" in tagebuch.IMMER_GUELTIG
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt.", DUSCHE, reservierung=R1)
    v1 = p.vorgaenge[1]
    assert v1.weg.name == "umzug"
    p.einliefern(eingang.kalender(t("2026-12-03T09:05"), "buchung", wohnung=M2,
                                  von=date(2026, 12, 4), bis=date(2026, 12, 6), welt=p.welt))
    assert v1.wert("buchung_abgelehnt", M2) == "2026-12-04/2026-12-06"
    assert any(text.startswith("Entgangener Umsatz") for text, _ in v1.karte[0].kosten)


def test_wegwahl_fuer_anreise_gefaehrdet(monkeypatch):
    monkeypatch.setattr(defekt, "folgevorgaenge", _anreisen(R12), raising=False)
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    kind = next(v for v in p.vorgaenge.values() if v.fallart == "anreise_gefaehrdet")
    assert kind.karte and kind.karte[0].name in ("vorab_umzug", "storno")
    assert kind.wert("weg") == kind.karte[0].name
    assert any(z.vorgang_id == kind.id for z in arten(p.protokoll.zeilen, "WEG"))


def test_teilkauf_frist_bis_ladenschluss():
    sz = szenario.laden("dusche")
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    v = p.vorgaenge[1]
    kauf = next(tk for key, tk in v.tickets.items() if key.startswith("handwerker/teilkauf/"))
    seit = v.seit[("teil_noetig", "")]
    assert kauf.soll.frist == seit.replace(hour=20, minute=0, second=0, microsecond=0)
    assert kauf.soll.betrag_eur == 95.0                 # Dusche-Werte unverändert


def test_teilkauf_ohne_laden_ohne_frist(welt):
    v = SimpleNamespace(wohnung_ids=[M1], seit={("teil_noetig", ""): t("2026-11-29T10:00")},
                        stufe_seit=None)                 # Sonntag
    assert defekt._kauf_frist(v, SimpleNamespace(welt=welt)) is None


# ---------- sichten (8) ----------

def test_sichten_runde_ab_erstem_eintrag():
    v = Vorgang(id=1, fallart="zugang", symptom=None, wohnung_ids=[M1], haus_id="",
                eroeffnet_um=t("2026-11-28T10:00"))
    v.tagebuch.append(TagebuchEintrag(1, "akku_prozent", "10", M1, "geraet", "Schloss", "s1",
                                      t("2026-11-28T09:55"), t("2026-11-28T09:55")))
    assert sichten._runde_seit(v) == t("2026-11-28T09:55")


# ---------- T25-Kleinigkeiten (9) ----------

def test_geltung_nimmt_nur_passenden_haus_vorgang(welt):
    haus = welt.wohnung(N1).haus
    p = neu("2026-11-30T09:00")

    def melden(zeit, art):
        sag(p, zeit, "hausverwaltung", art,
            {"gilt_fuer": {"ebene": "haus", "id": haus, "art": art,
                           "von": "2026-12-01T08:00", "bis": "2026-12-01T18:00"}},
            absender="Hausverwaltung", quelle="mail")

    melden("2026-11-30T09:00", "wartung")
    melden("2026-11-30T09:10", "stoerung")
    assert len([v for v in p.vorgaenge.values() if v.umfang == "haus"]) == 2
    melden("2026-11-30T09:20", "wartung")             # gleiche Geltung: derselbe Haus-Vorgang
    assert len([v for v in p.vorgaenge.values() if v.umfang == "haus"]) == 2


def test_zusagen_gleicher_art_ueberschreiben_nicht():
    p = neu()
    for zeit, faellig in (("2026-12-03T09:00", "2026-12-03T12:00"),
                          ("2026-12-03T09:05", "2026-12-04T12:00"),
                          ("2026-12-03T09:06", "2026-12-04T12:00")):   # Wiederholung
        sag(p, zeit, "team", "Wir rufen zurück.",
            {"zusagen": [{"art": "rueckruf", "faellig": faellig}]}, absender="Team",
            reservierung=R1)
    v = next(v for v in p.vorgaenge.values() if v.fallart == "zusage")
    erste = json.loads(v.wert("zusage", f"rueckruf/{R1}"))
    zweite = json.loads(v.wert("zusage", f"rueckruf/{R1}/2"))
    assert erste["faellig"].startswith("2026-12-03") and zweite["faellig"].startswith("2026-12-04")
    assert v.wert("zusage", f"rueckruf/{R1}/3") is None
    assert len([k for k in v.tickets if "/zusage/rueckruf/" in k]) == 2


def test_blocker_je_ressourcen_menge_einmal(monkeypatch):
    p = neu()
    sag(p, "2026-12-03T08:56", "gast", "Frage", {"fallart": "sonstiges"}, reservierung=R1)
    v = p.vorgaenge[1]
    original = p.durchrechnen

    def unruhig(o, anlass, _tiefe=0):
        original(o, anlass, _tiefe)
        o.abhaengig.add(("lager", "X"))
        p.aw.ressourcen.append(Ressource("lager", "X"))

    p.durchrechnen = unruhig
    monkeypatch.setattr(p, "_rechnen", lambda o, anlass: p.durchrechnen(o, anlass))
    v.abhaengig.add(("lager", "X"))
    for _ in range(2):
        p.aw.ressourcen.append(Ressource("lager", "X"))
        p._fixpunkt(p.uhr.jetzt())
    blocker = [z for z in arten(p.protokoll.zeilen, "BLOCKER") if "keine stabile Lage" in z.text]
    assert len(blocker) == 1
    assert len(p.aw.posteingang["lead_objektbetreuung"]) == 1
