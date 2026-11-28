"""Task 20: Sonderweg aus festem Katalog (Spec §5.2). Alle Werte erfunden (Miniwelt).

Abweichungen vom Plan-Text:
- Teil B: der Katalog hat sieben Aktionen (`waesche_service` kommt dazu), `hotel_nacht` hat den
  Kostenträger `arbio`.
- `test_kern_sonderweg` wird übersprungen, bis der Kern den Haken `sonderweg.ergaenzen` ruft (Task 25).
"""
import inspect
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline import abgleich, eingang, kern
from pipeline.aussenwelt import Aussenwelt
from pipeline.einstellungen import MINIWELT
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import Kalender
from pipeline.katalog import KATALOG
from pipeline.ki import FesteKI, KeineKI
from pipeline.kern import bauen
from pipeline.lager import Lager, preise_laden
from pipeline.modell import Meldung, Vorgang
from pipeline.protokoll import Protokoll
from pipeline.uhr import Uhr
from pipeline.welt import Welt
from pipeline.workflows import sonderweg
from tests.conftest import M1, M2, R1, t

PREISE = preise_laden(Path(__file__).resolve().parents[1] / "beispieldaten" / "preise.json")
JETZT = t("2026-12-05T14:00")
HAKEN = "sonderweg" in inspect.getsource(kern.Pipeline.durchrechnen) \
    or "sonderweg" in inspect.getsource(kern.Pipeline._abgleichen)
UEBERBRUECKUNG = "objektbetreuung/ueberbrueckung#1"


def vorgang(sonderweg_fakt: str | None = None, **kw) -> Vorgang:
    v = Vorgang(id=1, fallart="defekt", symptom="keine_heizung", wohnung_ids=[M1], haus_id="H",
                eroeffnet_um=JETZT, **kw)
    if sonderweg_fakt is not None:
        v.stand[("sonderweg", "")] = sonderweg_fakt
    v.stand[("weg", "")] = "storno"
    return v


def kontext():
    return SimpleNamespace(preise=PREISE, welt=Welt(MINIWELT))


def pipe(ki):
    return SimpleNamespace(ki=ki)


def soll_mit_ueberbrueckung():
    from pipeline.modell import SollTicket
    return [SollTicket(UEBERBRUECKUNG, "objektbetreuung", "auftrag", "Überbrückung")]


# ---------------------------------------------------------------- Katalog und Tickets

def test_katalog():
    assert set(KATALOG) == {"ersatzgeraet_bringen", "techniker_zuschlag", "hotel_nacht",
                            "reststornierung_anbieten", "engmaschig_informieren",
                            "eigentuemer_fragen", "waesche_service"}
    assert len(KATALOG) == 7
    assert KATALOG["hotel_nacht"].geld is True and KATALOG["hotel_nacht"].traeger == "arbio"
    assert KATALOG["waesche_service"].abteilung == "reinigung" and KATALOG["waesche_service"].geld
    assert not KATALOG["ersatzgeraet_bringen"].geld
    assert all(a.preis in PREISE or a.preis in (None, "anfahrt+zuschlag") for a in KATALOG.values())


def test_tickets_aus_fakt():
    v = vorgang('["ersatzgeraet_bringen", "techniker_zuschlag", "quatsch"]')
    soll = sonderweg.tickets(v, kontext())
    schluessel = [s.schluessel for s in soll]
    assert schluessel == ["objektbetreuung/sonderweg/ersatzgeraet_bringen#1",
                          "handwerker/sonderweg/techniker_zuschlag#1",
                          "finanzen/obligo/techniker_zuschlag#1"]
    assert not any("quatsch" in s for s in schluessel)
    zuschlag, obligo = soll[1], soll[2]
    assert zuschlag.betrag_eur == 300.0 and not zuschlag.betrag_offen
    assert obligo.betrag_eur == 300.0 and obligo.eltern == zuschlag.schluessel
    assert obligo.detail("buchungsart") == "obligo" and obligo.aktion == "buchung"


def test_tickets_ohne_fakt_und_hotel_traeger():
    assert sonderweg.tickets(vorgang(), kontext()) == []
    assert sonderweg.tickets(vorgang("kein json"), kontext()) == []
    soll = sonderweg.tickets(vorgang('["hotel_nacht", "reststornierung_anbieten"]'), kontext())
    hotel, obligo, storno = soll
    assert hotel.betrag_eur == 160.0 and hotel.detail("traeger") == "arbio"
    assert obligo.detail("traeger") == "arbio"
    # Reststorno: Betrag offen, kein Obligo
    assert storno.betrag_offen and storno.betrag_eur is None


def test_geld_wartet_auf_freigabe():
    """Zuschlag (300 €, Schwelle 300) und Hotel warten, Wäsche (45 €) und Ersatzgerät laufen."""
    v = vorgang('["ersatzgeraet_bringen", "techniker_zuschlag", "hotel_nacht", "waesche_service"]')
    soll = sonderweg.tickets(v, kontext())
    uhr = Uhr(JETZT)
    protokoll = Protokoll(uhr)
    aw = Aussenwelt(Kalender([]), Finanzbuch(), Lager({}))
    abgleich.abgleichen(v, soll, set(), aw, protokoll, uhr.jetzt(), 300.0, 15,
                        lambda art: "lead_objektbetreuung")
    status = {k.split("/sonderweg/")[1][:-2]: tk.status for k, tk in v.tickets.items()
              if "/sonderweg/" in k}
    assert status["techniker_zuschlag"] == "wartet_freigabe"
    assert status["hotel_nacht"] == "wartet_freigabe"
    assert status["ersatzgeraet_bringen"] == "ausgefuehrt"
    assert status["waesche_service"] == "ausgefuehrt"


# ---------------------------------------------------------------- ergaenzen

def test_ergaenzen_fragt_nur_bei_ueberbrueckung():
    ki = FesteKI(sonderwege={"keine_heizung": [("ersatzgeraet_bringen", "Heizlüfter hilft")]})
    v = vorgang()
    assert sonderweg.ergaenzen(pipe(ki), v, kontext(), []) == ([], [], [])
    assert ki.aufrufe == []
    zusatz, meldungen, zeilen = sonderweg.ergaenzen(pipe(ki), v, kontext(), soll_mit_ueberbrueckung())
    assert ki.aufrufe == ["sonderweg:keine_heizung"]
    assert [s.schluessel for s in zusatz] == ["objektbetreuung/sonderweg/ersatzgeraet_bringen#1"]
    assert meldungen == [Meldung("sonderweg", json.dumps(["ersatzgeraet_bringen"]))]
    assert zeilen == [("LAGE", "Sonderweg: ersatzgeraet_bringen: Heizlüfter hilft")]


def test_ergaenzen_ohne_ki_oder_ohne_vorschlag():
    assert sonderweg.ergaenzen(pipe(None), vorgang(), kontext(), soll_mit_ueberbrueckung()) \
        == ([], [], [])
    assert sonderweg.ergaenzen(pipe(KeineKI()), vorgang(), kontext(), soll_mit_ueberbrueckung()) \
        == ([], [], [])


def test_ergaenzen_ignoriert_unbekannte():
    ki = FesteKI(sonderwege={"keine_heizung": [("ersatzgeraet_bringen", "Heizlüfter hilft sofort"),
                                               ("fliegender_teppich", "Zauberei")]})
    zusatz, meldungen, zeilen = sonderweg.ergaenzen(pipe(ki), vorgang(), kontext(),
                                                    soll_mit_ueberbrueckung())
    assert [s.schluessel for s in zusatz] == ["objektbetreuung/sonderweg/ersatzgeraet_bringen#1"]
    assert meldungen == [Meldung("sonderweg", '["ersatzgeraet_bringen"]')]
    assert [a for a, _ in zeilen] == ["LAGE", "IGNORIERT"]
    assert "fliegender_teppich" in zeilen[1][1]


def test_ergaenzen_nur_unbekannte_sperrt_weitere_fragen():
    ki = FesteKI(sonderwege={"keine_heizung": [("fliegender_teppich", "x")]})
    zusatz, meldungen, zeilen = sonderweg.ergaenzen(pipe(ki), vorgang(), kontext(),
                                                    soll_mit_ueberbrueckung())
    assert zusatz == [] and meldungen == [Meldung("sonderweg", "[]")]
    assert [a for a, _ in zeilen] == ["IGNORIERT"]


def test_ergaenzen_fragt_nicht_zweimal():
    ki = FesteKI(sonderwege={"keine_heizung": [("ersatzgeraet_bringen", "x")]})
    v = vorgang('["techniker_zuschlag"]')
    zusatz, meldungen, zeilen = sonderweg.ergaenzen(pipe(ki), v, kontext(), soll_mit_ueberbrueckung())
    assert ki.aufrufe == []
    assert meldungen == [] and zeilen == []
    assert [s.schluessel for s in zusatz] == ["handwerker/sonderweg/techniker_zuschlag#1",
                                              "finanzen/obligo/techniker_zuschlag#1"]


def test_kontext_ohne_codes():
    gesehen = []

    class Spaeh(FesteKI):
        def sonderweg(self, kontext):
            gesehen.append(kontext)
            return []

    v = vorgang()
    sonderweg.ergaenzen(pipe(Spaeh()), v, kontext(), soll_mit_ueberbrueckung())
    k = gesehen[0]
    assert k["symptom"] == "keine_heizung" and k["weg"] == "storno" and k["fallart"] == "defekt"
    assert k["wohnung"] and "katalog" in k


# ---------------------------------------------------------------- Gemini

def test_gemini_sonderweg(tmp_path, monkeypatch):
    pytest.importorskip("google.genai")
    from pipeline import gemini
    from pipeline.einstellungen import Einstellungen
    from pipeline.gemini import GeminiKI

    monkeypatch.setattr(gemini, "REPO", tmp_path)
    antwort = {"schritte": [{"aktion": "ersatzgeraet_bringen", "begruendung": "Heizlüfter"}]}

    class Client:
        def __init__(self):
            self.models = self
            self.n = 0

        def generate_content(self, model, contents, config):
            self.n += 1
            return SimpleNamespace(text=json.dumps(antwort),
                                   candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))])

    client = Client()
    einst = Einstellungen(pack_dir=None, privat_dir=None, gemini_key="test", gemini_modell="m",
                          gemini_ausweich="a", gemini_modus="aufnehmen")
    ki = GeminiKI(einst, Welt(MINIWELT), client=client)
    assert ki.sonderweg({"symptom": "keine_heizung"}) == [("ersatzgeraet_bringen", "Heizlüfter")]
    assert ki.sonderweg({"symptom": "keine_heizung"}) == [("ersatzgeraet_bringen", "Heizlüfter")]
    assert client.n == 1          # zweiter Aufruf aus der Aufzeichnung
    abspielen = GeminiKI(Einstellungen(pack_dir=None, privat_dir=None, gemini_key="t", gemini_modell="m",
                                       gemini_ausweich="a", gemini_modus="abspielen"),
                         Welt(MINIWELT))
    assert abspielen.sonderweg({"symptom": "ganz_anders"}) == []   # keine Aufzeichnung: leer


# ---------------------------------------------------------------- Kern

@pytest.mark.skipif(not HAKEN, reason="Kern-Haken kommt mit Task 25 (Session 1)")
def test_kern_sonderweg():
    ki = FesteKI(sonderwege={"keine_heizung": [("ersatzgeraet_bringen", "Heizlüfter hilft sofort"),
                                               ("fliegender_teppich", "…")]})
    p = bauen("mini", t("2026-12-05T13:00"), ki=ki, stufe2=False)
    p.vorspulen(t("2026-12-05T13:30"))
    p.einliefern(eingang.kalender(t("2026-12-05T13:30"), "buchung", wohnung=M2,
                                  von=date(2026, 12, 5), bis=date(2026, 12, 6), welt=p.welt))
    p.vorspulen(t("2026-12-05T14:00"))
    s = eingang.nachricht(t("2026-12-05T14:00"), "gast", "Gast", "Die Heizung ist aus.", p.welt,
                          verstanden={"fallart": "defekt", "symptom": "keine_heizung",
                                      "meldungen": [["defekt", "ja"]]}, reservierung=R1)
    p.einliefern(s)
    # Der Handwerker kann erst später: Weg `storno`, Überbrückung wird gebraucht
    p.vorspulen(t("2026-12-05T14:10"))
    p.einliefern(eingang.nachricht(t("2026-12-05T14:10"), "handwerker", "Handwerker",
                                   "Teil kommt erst später", p.welt, vorgang=1,
                                   verstanden={"meldungen": [["reparatur_fruehestens", "2026-12-08"]]}))
    v = p.vorgaenge[1]
    assert v.tickets["objektbetreuung/sonderweg/ersatzgeraet_bringen#1"].status == "ausgefuehrt"
    assert len([z for z in p.protokoll.zeilen if z.art == "IGNORIERT"]) == 1
    assert UEBERBRUECKUNG in v.tickets
    assert v.tickets[UEBERBRUECKUNG].status != "zurueckgezogen"
    aufrufe = len(ki.aufrufe)
    p.durchrechnen(v, t("2026-12-05T14:05"))
    assert [a for a in ki.aufrufe[aufrufe:] if a.startswith("sonderweg")] == []
