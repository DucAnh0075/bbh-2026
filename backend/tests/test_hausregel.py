"""Task 34: Hausregeln, Lärm und Haustiere (Spec §28, A8, A10). Alles auf der Miniwelt.

MAIL3 (30.11. 09:41, Lärm Bahnblick) betrifft M4, dort ist R6 (29.11.–03.12.) anwesend.
Stufe 0 ersetzt `verstanden`. `frist_genannt` (ISO) steht zusätzlich als Meldung im Problem,
bis der Kern sie selbst überträgt (KERN-BEDARF im Bericht).
"""
import json

import pytest

from pipeline import eingang
from pipeline.aussenwelt import Aussenwelt
from pipeline.kern import bauen
from pipeline.workflows import hausregel
from tests.conftest import K3, M2, M4, MAIL3, N2, R3, R6, R15, t

WARNUNG = f"gaestekommunikation/info/{R6}/hausregel_warnung#1"


def neu(start="2026-11-30T09:00"):
    return bauen("mini", t(start), stufe2=False)


def beschwerde(p, zeit, wohnung, symptom, meldungen=(), text="Beschwerde", absender="Hausverwaltung Süd"):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), "hausverwaltung", absender, text, p.welt, wohnung=wohnung,
                          quelle="mail",
                          verstanden={"probleme": [{"fallart": "hausregel", "symptom": symptom,
                                                    "objekt": "wohnung",
                                                    "meldungen": [list(m) for m in meldungen]}]})
    return p.einliefern(s)


def mail3(p):
    m = next(m for m in p.welt.mails if m["id"] == MAIL3)
    return beschwerde(p, "2026-11-30T09:41", M4, "laerm",
                      [("beschwerde_nr", "3", MAIL3), ("frist_genannt", "2026-12-02")],
                      text=f"{m['subject']}\n{m['body']}", absender=m["from"]["name"])


def vorgang(p, wohnung=M4):
    vs = [v for v in p.vorgaenge.values() if v.fallart == "hausregel" and wohnung in v.wohnung_ids]
    assert len(vs) == 1
    return vs[0]


@pytest.fixture
def storno_aktion(monkeypatch):
    """Stand-in für den KERN-BEDARF in `aussenwelt.ausfuehren` (Aktion `storno_kulanz`)."""
    alt = Aussenwelt.ausfuehren

    def ausfuehren(self, tk, jetzt):
        if tk.soll.aktion == "storno_kulanz":
            beleg = hausregel.storno_ausfuehren(self, tk)
            self.belege[tk.id] = beleg
            return beleg
        return alt(self, tk, jetzt)

    monkeypatch.setattr(Aussenwelt, "ausfuehren", ausfuehren)


def test_beschwerde_warnung_vor_ruhezeit():
    p = neu()
    mail3(p)
    v = vorgang(p)
    assert v.symptom == "laerm"
    tk = v.tickets[WARNUNG]
    assert tk.soll.frist == t("2026-11-30T20:00")          # Ruhezeit 22:00 − 2 Std.
    assert tk.status == "erledigt" and tk.ausgefuehrt_um <= tk.soll.frist
    texte = [n["text"] for n in p.aw.gast_nachrichten[R6]]
    assert any("22:00" in x and "06:00" in x and "2 Personen" in x for x in texte)


def test_ruhezeit_aus_hausregeln_der_anlage():
    """K3 hängt an Musterhof: dort kommt die Ruhezeit aus dem Wissenseintrag."""
    p = neu()
    beschwerde(p, "2026-11-30T21:00", M2, "laerm")
    v = vorgang(p, M2)
    tk = v.tickets[f"gaestekommunikation/info/{R3}/hausregel_warnung#1"]
    assert tk.soll.detail("ruhezeit_quelle") == K3
    assert tk.soll.frist == t("2026-11-30T21:00")          # schon nach 20:00: sofort


def test_eigentuemer_nur_ueber_ob():
    p = neu()
    mail3(p)
    v = vorgang(p)
    tk = v.tickets["objektbetreuung/eigentuemer_info#1"]
    assert tk.soll.abteilung == "objektbetreuung" and tk.soll.aktion == "auftrag"
    assert tk.soll.detail("beschwerde_nr") == "3"
    assert v.wert("beschwerde_nr", MAIL3) == "3"
    for x in v.tickets.values():
        assert x.soll.abteilung != "eigentuemer"
        if x.soll.aktion in ("nachricht", "angebot"):
            assert x.soll.detail("res") == R6
    assert set(p.aw.gast_nachrichten) == {R6}


def test_stellungnahme_frist_aus_mail():
    p = neu()
    mail3(p)
    tk = vorgang(p).tickets["objektbetreuung/stellungnahme#1"]
    assert tk.soll.frist == t("2026-12-02T12:00")          # „bis Mittwoch“, Stufe 0 liefert ISO-Tag → 12:00


def test_eigene_auskunft_in_stellungnahme():
    p = neu()
    p.vorspulen(t("2026-11-29T16:00"))
    b = json.dumps({"quelle": "auto_reply", "aussage": "erlaubt", "zitat": "Besuch jederzeit gern",
                    "grund": "Höchstbelegung 2 Personen", "res": R6})
    p.einliefern(eingang.nachricht(
        t("2026-11-29T16:00"), "auto_reply", "Auto-reply", "Besuch jederzeit gern", p.welt,
        reservierung=R6, verstanden={"probleme": [{"fallart": "wissenskonflikt", "objekt": "wohnung",
                                                   "meldungen": [["behauptung", b, "besuch"]]}]}))
    wk = next(v for v in p.vorgaenge.values() if v.fallart == "wissenskonflikt")
    mail3(p)
    detail = vorgang(p).tickets["objektbetreuung/stellungnahme#1"].soll.detail("eigene_auskuenfte")
    assert f"V{wk.id}" in detail and "Besuch jederzeit gern" in detail
    fakten = vorgang(p).tickets["objektbetreuung/stellungnahme#1"].soll.detail("fakten")
    assert "beschwerde_nr=3" in fakten and "hausverwaltung" in fakten


def test_kaution_null_plattform():
    p = neu()
    mail3(p)
    v = vorgang(p)
    p.vorspulen(t("2026-12-03T11:30"))
    p.fakt(v.id, "schaden", "Tischplatte zerkratzt", rolle="reinigung")
    meldung = v.tickets[f"gaesteservice/schadensmeldung/{R6}#1"]
    assert meldung.soll.frist == t("2026-12-17T23:59")      # Abreise 03.12. + 14 Tage (A10)
    assert meldung.soll.detail("traeger") == "gast"
    sonder = v.tickets["reinigung/sonderreinigung#1"]
    assert sonder.soll.frist == t("2026-12-04T15:00")       # nächste Anreise R7
    assert "objektbetreuung/beweissicherung#1" in v.tickets


def _haustier_anfrage(p):
    p.vorspulen(t("2026-11-29T10:00"))
    b = json.dumps({"quelle": "inserat", "aussage": "erlaubt", "zitat": "Haustiere erlaubt",
                    "grund": "", "res": R15})
    p.einliefern(eingang.nachricht(
        t("2026-11-29T10:00"), "gast", "Gast", "Darf mein Hund mit? Im Inserat steht ja.", p.welt,
        reservierung=R15,
        verstanden={"probleme": [{"fallart": "hausregel", "objekt": "wohnung",
                                  "meldungen": [["behauptung", b, "haustiere"]]}],
                    "anliegen": [{"art": "haustier", "gegenstand": "Hund", "wert": "1"}],
                    "behauptungen": [{"quelle": "inserat", "gegenstand": "haustiere",
                                      "aussage": "erlaubt", "zitat": "Haustiere erlaubt"}]}))
    return vorgang(p, N2)


def test_haustier_anfrage_inserat_falsch():
    p = neu("2026-11-28T10:00")
    v = _haustier_anfrage(p)
    antwort = v.tickets[f"gaestekommunikation/info/{R15}/haustier#1"]
    assert antwort.status == "erledigt" and "nicht erlaubt" in antwort.soll.detail("text")
    angebot = v.tickets[f"gaestekommunikation/storno_angebot/{R15}#1"]
    assert angebot.soll.aktion == "angebot" and angebot.status == "erledigt"
    assert any("zentrale_planung/inserat_korrektur#1" in o.tickets
               for o in p.vorgaenge.values() if N2 in o.wohnung_ids)
    assert not any(k.startswith("gaesteservice/storno_kulanz/") for k in v.tickets)


def test_storno_ohne_gebuehr_freigabe(storno_aktion):
    p = neu("2026-11-28T10:00")
    v = _haustier_anfrage(p)
    p.vorspulen(t("2026-11-29T11:00"))
    p.fakt(v.id, "storno_zustimmung", "ja", bezug=R15, rolle="gast")
    kulanz = v.tickets[f"gaesteservice/storno_kulanz/{R15}#1"]
    assert kulanz.status == "wartet_freigabe" and kulanz.freigabe_bei == "lead_gaesteservice"
    assert p.kalender.reservierung(R15).aktiv
    p.freigeben(kulanz.id, absender="lead_gaesteservice")
    assert not p.kalender.reservierung(R15).aktiv
    assert v.tickets[f"finanzen/abbuchung_stoppen/{R15}#1"].status == "erledigt"
    assert not any("/erstattung/" in k for k in v.tickets)


def test_haustier_verstoss():
    p = neu()
    beschwerde(p, "2026-11-30T11:00", M4, "haustier_verstoss", text="Hund gesehen")
    v = vorgang(p)
    tk = v.tickets[WARNUNG]
    assert "Haustiere" in tk.soll.detail("text")
    assert "objektbetreuung/eigentuemer_info#1" in v.tickets
    st = v.tickets["objektbetreuung/stellungnahme#1"]
    assert st.soll.frist == t("2026-12-02T11:00")           # ohne genannte Frist: 48 Std.
    assert not any("storno_angebot" in k or "/haustier#" in k for k in v.tickets)


def test_angebot_ohne_antwort_schliesst_anfrage():
    p = neu("2026-11-28T10:00")
    v = _haustier_anfrage(p)
    p.vorspulen(t("2026-11-30T11:00"))                       # Angebotsfrist 30.11. 10:00 vorbei
    assert v.wert("frist_abgelaufen", f"gaestekommunikation/storno_angebot/{R15}#1") == "ja"
    # Seit K2 (Stammdaten im Faktenblatt) kann die Inserat-Korrektur am Wissenskonflikt-Vorgang hängen.
    for o in list(p.vorgaenge.values()):
        tk = o.tickets.get("zentrale_planung/inserat_korrektur#1")
        if tk is not None and tk.status not in ("erledigt", "zurueckgezogen"):
            p.erledigt(tk.id, absender="Planung")
    assert v.status in ("geloest", "erledigt")
    assert not any(k.startswith("gaesteservice/storno_kulanz/") for k in v.tickets)


def test_frist_nicht_iso_gilt_als_nicht_genannt():
    p = neu()
    beschwerde(p, "2026-11-30T09:41", M4, "laerm", [("frist_genannt", "Mittwoch")])
    st = vorgang(p).tickets["objektbetreuung/stellungnahme#1"]
    assert st.soll.frist == t("2026-12-02T09:41")            # Standard 48 Std.
    assert st.soll.detail("frist_quelle") == "standard"
