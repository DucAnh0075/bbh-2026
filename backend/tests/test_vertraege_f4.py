"""Task 24: Verträge Fassung 4 (V8–V10, R45–R48, Spec §17)."""
import dataclasses

from pipeline import protokoll, regeln
from pipeline.ki import FesteKI, KeineKI
from pipeline.modell import (
    BEZUG_STANDARD, SICHERHEITSRELEVANT, SYMPTOME, Meldung, Problem, Signal, SollTicket,
    Verstaendnis, Vorgang, ist_endgueltig, probleme_von,
)
from pipeline.tagebuch import NUR_VON, RANG, ROLLEN, eintragen
from pipeline.workflows.kontext import Kontext
from pipeline.zustaendig import braucht_freigabe, freigeber
from tests.conftest import t


def test_problem_standard():
    m = Meldung("defekt", "ja", "W")
    vs = Verstaendnis(klar=True, fallart="defekt", symptom="dusche_defekt", meldungen=[m])
    probleme = probleme_von(vs)
    assert probleme == [Problem("defekt", "dusche_defekt", "wohnung", (m,))]


def test_problem_liste_bleibt():
    p1 = Problem("defekt", "geraet_defekt", "geraet:Washing machine")
    p2 = Problem("defekt", "kein_zugang", "zugang:garage")
    vs = Verstaendnis(klar=True, fallart="defekt", probleme=[p1, p2])
    assert probleme_von(vs) == [p1, p2]


def test_kein_problem_ohne_fallart():
    assert probleme_von(Verstaendnis(klar=False, fallart="")) == []
    assert probleme_von(Verstaendnis(klar=True, fallart="kein_vorgang")) == []


def test_endgueltig():
    for aktion in ("buchung", "reinigung_streichen", "lagerentnahme", "nachricht", "angebot",
                   "umbuchung", "verkuerzen", "verlaengern", "reinigung_verschieben",
                   "reinigung_anlegen", "code_verlaengern", "code_umziehen", "code_ab",
                   "automatik_aussetzen", "wissen_sperren", "zahlungslink", "abbuchung_stoppen"):
        assert ist_endgueltig(aktion), aktion
    for aktion in ("auftrag", "rueckgabe", "hold", "teilkauf", "sperre", "frage",
                   "erstattung", "entschaedigung", "kauf", "kredit"):
        assert not ist_endgueltig(aktion), aktion


def _melde(v, fakt, wert, rolle, bezug="W"):
    s = Signal(id=f"{fakt}-{rolle}", zeit=t("2026-12-03T10:00"), quelle="chat",
               absender=rolle, rolle=rolle)
    return eintragen(v, Meldung(fakt, wert, bezug), s)


def test_rang_neu():
    v = Vorgang(1, "defekt", "dusche_defekt", ["W"], "H", t("2026-12-03T09:00"))
    assert _melde(v, "gast_bestaetigt", "ja", "gast").art == "uebernommen"
    assert v.wert("gast_bestaetigt", "W") == "ja"
    v2 = Vorgang(2, "defekt", "dusche_defekt", ["W"], "H", t("2026-12-03T09:00"))
    assert _melde(v2, "gast_bestaetigt", "ja", "handwerker").art == "ignoriert"
    assert v2.wert("gast_bestaetigt", "W") is None


def test_rollen_und_raenge_r46():
    for rolle in ("auto_reply", "team", "geraet", "eigentuemer", "plattform", "lead_objektbetreuung",
                  "lead_gaesteservice", "telefonservice_extern", "aussenwelt"):
        assert rolle in ROLLEN
    assert RANG["funktion_ok"] == {"handwerker": 4, "hausverwaltung": 4, "objektbetreuung": 3,
                                   "scan": 3, "reinigung": 2, "gast": 1}
    assert NUR_VON["code_bestaetigt"] == {"lead_objektbetreuung", "mensch"}
    assert NUR_VON["gast_bestaetigt"] == {"gast"}
    assert NUR_VON["betrag_entschieden"] == {"lead_gaesteservice", "lead_objektbetreuung", "mensch"}


def test_freigabe_kredit():
    kredit = SollTicket("gaesteservice/kredit#1", "gaesteservice", "kredit", "Kredit", betrag_eur=20)
    storno = SollTicket("gaesteservice/storno_kulanz#1", "gaesteservice", "storno_kulanz", "Kulanz")
    assert braucht_freigabe(kredit, 300) == "kredit"
    assert braucht_freigabe(storno, 300) == "storno_kulanz"
    assert freigeber("kredit", "X", None, t("2026-12-05T10:00")) == "lead_gaesteservice"
    assert freigeber("storno_kulanz", "X", None, t("2026-12-05T10:00")) == "lead_gaesteservice"
    assert freigeber("reparatur", "X", None, t("2026-12-05T10:00")) == "lead_objektbetreuung"
    assert freigeber("gast_geld", "X", None, t("2026-12-05T10:00")) == "lead_gaesteservice"


def test_protokoll_arten_r45():
    for art in "WAECHTER ZUSAGE WISSEN RUNDE SZENARIO GELÖST RESSOURCE KOSTEN".split():
        assert art in protokoll.ARTEN
    assert len(protokoll.ARTEN) == len(set(protokoll.ARTEN))


def test_symptome_und_fakten_v9():
    for s in ("schaedlinge", "hautreizung", "rauchmelder", "zugang_fehlgeschlagen", "schloss_akku",
              "laerm", "haustier_verstoss", "schaden_gast", "unsauber_verdacht"):
        assert s in SYMPTOME
    assert SYMPTOME[:7] == ("dusche_defekt", "kein_warmwasser", "keine_heizung", "kein_strom",
                            "kein_wc", "kein_zugang", "therme_stoerung")
    assert "rauchmelder" in SICHERHEITSRELEVANT
    for fakt in ("symptom_beendet", "funktion_ok", "nachweis", "gast_bestaetigt", "eingezogen",
                 "akku_prozent", "code_bestaetigt", "zusage", "behauptung", "wissen_gesperrt",
                 "betrag_entschieden", "bewertung_bis", "befall_frei", "termin2", "rueckbau_geklaert",
                 "gutschrift_beleg", "ausgezahlt", "ergebnis", "angebot_eur", "fruehere_meldungen"):
        assert fakt in BEZUG_STANDARD, fakt
    assert BEZUG_STANDARD["eingezogen"] == "res"
    assert BEZUG_STANDARD["reinigung_ende"] == "wohnung"


def test_familie_v9():
    assert regeln.FAMILIE["heizung"] == {"therme_stoerung", "keine_heizung", "kein_warmwasser"}
    assert regeln.FAMILIE["schaedlinge"] == {"schaedlinge", "hautreizung"}
    assert regeln.FAMILIE["schimmel"] == {"schimmel"}
    assert regeln.FAMILIE["internet"] == {"kein_internet"}


def test_konstanten():
    assert regeln.AKKU_SCHWELLE == 20
    assert regeln.LADENSCHLUSS == {"DE": {6}, "AT": {6}}
    assert regeln.LANGZEIT == {"AT": 30}
    assert regeln.BEWERTUNGSFRIST_TAGE == 14
    assert regeln.THEMA_GERAET == {"wifi": "Router"}
    assert regeln.PLAUSIBEL_ANTEIL == 0.4
    assert {"rauchmelder", "schimmel", "schaedlinge", "reinigung", "zugang", "heizung"} <= set(regeln.NACHWEIS)


def test_kontext_r48():
    felder = {f.name: f for f in dataclasses.fields(Kontext)}
    for name in ("reinigungsplan", "zugangscodes", "wissen", "automatik", "tresor", "archiv"):
        assert felder[name].default is None
    k = Kontext(welt=None, kalender=None, preise={}, jetzt=t("2026-12-03T09:00"), vorgaenge={})
    assert k.wissen is None


def test_ki_neue_methoden():
    keine = KeineKI()
    assert keine.formulieren("angebot", "de", {}) is None
    assert keine.pruefen({"wohnung": "W"}) == []
    assert keine.sonderweg({"symptom": "keine_heizung"}) == []
    feste = FesteKI(formulierungen={("angebot", "it"): "Ciao", "info": "Hallo"},
                    pruefungen={"W": [{"thema": "wlan"}]},
                    sonderwege={"keine_heizung": [("ersatzgeraet_bringen", "Heizlüfter")]})
    assert feste.formulieren("angebot", "it", {}) == "Ciao"
    assert feste.formulieren("angebot", "de", {}) is None
    assert feste.formulieren("info", "en", {}) == "Hallo"
    assert feste.pruefen({"wohnung": "W"}) == [{"thema": "wlan"}]
    assert feste.pruefen({"wohnung": "X"}) == []
    assert feste.sonderweg({"symptom": "keine_heizung"}) == [("ersatzgeraet_bringen", "Heizlüfter")]
    assert feste.sonderweg({"symptom": "kein_strom"}) == []
    assert len(feste.aufrufe) == 7
