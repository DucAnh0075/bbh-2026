"""Task 26: zehn Wächter (Spec §18), Miniwelt ab Sa 28.11. 10:00 mit Vorlauf ohne Text.

Workflows anderer Tasks (zugang, doppelbuchung, zahlung, information, wissenskonflikt,
ursache) entstehen parallel: Hier wird geprüft, dass der Wächter den Vorgang mit der
richtigen Fallart und den richtigen Daten anlegt. Tickets, die der Wächter selbst fordert
(antworten, nachtdienst, Eskalation), kommen aus dem Workflow `hinweis`.
"""
import json

import pytest

from pipeline import eingang, sichten, waechter
from pipeline.ki import FesteKI
from pipeline.kern import bauen
from pipeline.modell import Verstaendnis
from pipeline.vorlauf import vorlauf
from tests.conftest import (K2, M2, M3, MAIL2, N1, N2, N3, R1, R2, R3, R5, R13, R15, R17, SN1,
                            t)

START = "2026-11-28T10:00"


def neu(ki=None):
    p = bauen("mini", t(START), ki=ki, stufe2=False)
    vorlauf(p, text=False)
    return p


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


def ticket(p, schluessel):
    for v in p.vorgaenge.values():
        if schluessel in v.tickets:
            return v, v.tickets[schluessel]
    raise AssertionError(f"Ticket {schluessel} fehlt")


def arten(zeilen, art):
    return [z for z in zeilen if z.art == art]


def test_regeln_vollstaendig():
    namen = [r.__name__.rsplit(".", 1)[-1] for r in waechter.REGELN]
    assert namen == ["doppelbuchung", "akku", "unbeantwortet", "zusagen", "offene_betraege",
                     "fruehere", "postfach", "reinigung", "nachtankunft", "wissen_veraltet",
                     "stoerungen"]   # K2: Störungs-Sperre aus wissenskonflikt (T29)


def test_ohne_vorlauf_still():
    p = bauen("mini", t(START), stufe2=False)
    p.einliefern(eingang.nachricht(t(START), "gast", "Gast", "Hallo", p.welt, reservierung=R2,
                                   verstanden={"fallart": "kein_vorgang"}))
    assert p.vorgaenge == {} and not arten(p.protokoll.zeilen, "WAECHTER")
    assert sichten.waechter_daten(p) == []


def test_doppelbuchung_gefunden():
    p = neu()
    [v] = vorgaenge(p, "doppelbuchung")
    assert v.wohnung_ids == [M3] and v.geschichte == R13
    daten = json.loads(v.wert("doppelbuchung"))
    assert daten["bleibt"] == R5 and daten["zieht_um"] == R13
    assert daten["reservierungen"] == [R5, R13]
    assert v.tagebuch[0].gemeldet_um == t("2026-11-26T22:14")
    assert v.eroeffnet_um == t("2026-11-28T10:00")      # R55: Entdeckung im Vorlauf


def test_akku_vor_anreise():
    p = neu()
    [v] = vorgaenge(p, "zugang")
    assert v.wohnung_ids == [N1] and v.objekt == "zugang:apartment_door"
    assert v.symptom == "schloss_akku"
    assert v.wert("akku_prozent", SN1) == "9"
    assert v.tagebuch[0].signal_id == f"waechter-akku-{SN1}"


def test_akku_vor_anreise_ticket():
    """Das Batterie-Ticket baut der Workflow `zugang` (Task 30)."""
    pytest.importorskip("pipeline.workflows.zugang")
    p = neu()
    _, tk = ticket(p, f"objektbetreuung/batterien/{SN1}#1")
    assert tk.soll.vor_ort
    assert tk.soll.frist == t("2026-11-28T21:30")


def test_unbeantwortet_nacht():
    p = neu()
    v, tk = ticket(p, f"gaestekommunikation/antworten/{R3}#1")
    assert tk.soll.frist == t("2026-11-28T07:15")
    assert tk.soll.abteilung == "gaestekommunikation"
    assert v.geschichte == R3 and v.wohnung_ids == [M2]
    assert v.tagebuch[0].gemeldet_um == t("2026-11-28T03:12")   # erste Gastnachricht


def test_unbeantwortet_tag():
    p = neu()
    p.welt.gespraeche.setdefault(R2, []).append(
        {"zeit": t("2026-11-28T11:00"), "rolle": "gast", "absender": "Gast", "text": "Frage"})
    p.uhr.stellen(t("2026-11-28T11:00"))
    p._waechter(p.uhr.jetzt())
    v, tk = ticket(p, f"gaestekommunikation/antworten/{R2}#1")
    assert tk.soll.frist == t("2026-11-28T11:15")
    # Ein Mensch antwortet: der Wächter meldet das Ticket erledigt.
    p.welt.gespraeche[R2].append(
        {"zeit": t("2026-11-28T11:05"), "rolle": "team", "absender": "guest_comm_de_at",
         "text": "Antwort"})
    p.uhr.stellen(t("2026-11-28T11:06"))
    p._waechter(p.uhr.jetzt())
    assert tk.status == "erledigt"
    assert v.status == "erledigt"


def test_zusage_ueberfaellig():
    p = neu()
    zeilen = p.einliefern(eingang.aus_verlauf(p.welt, R17, 1, verstanden={"zusagen": [
        {"art": "entschaedigung_pruefen", "faellig": "2026-11-14T18:00",
         "abteilung": "gaesteservice"}]}))
    waechter_zeilen = arten(zeilen, "WAECHTER")
    assert any("zusagen:" in z.text and "überfällig seit 14.11." in z.text for z in waechter_zeilen)
    [z] = vorgaenge(p, "zusage")
    v, tk = ticket(p, f"lead_gaesteservice/zusage_faellig/entschaedigung_pruefen/{R17}#1")
    assert v.fallart == "hinweis" and v.geschichte == R17
    assert tk.soll.detail("vorgang") == f"V{z.id}"
    assert tk.soll.frist == t("2026-11-28T20:59")          # Bewertungsfrist 23:59 − 3 Std.


def test_offener_betrag_vor_anreise():
    p = neu()
    [v] = vorgaenge(p, "zahlung")
    assert v.geschichte == R3 and v.wohnung_ids == [M2]
    daten = json.loads(v.wert("offener_betrag", R3))
    assert daten["betrag_eur"] == 40.0


def test_kanal_zahlung_schweigt():
    p = neu()
    assert all(v.geschichte != R1 for v in vorgaenge(p, "zahlung"))
    assert all(v.geschichte != R15 for v in vorgaenge(p, "zahlung"))


def test_reinigung_zu_kurz():
    p = neu()
    assert vorgaenge(p, "nicht_sauber") == []               # 11:50 noch nicht erkennbar
    p.vorspulen(t("2026-11-28T11:50"))
    p.einliefern(eingang.plan(t("2026-11-28T11:50"), "reinigung_fertig", p.welt, job="90000003"))
    [v] = vorgaenge(p, "nicht_sauber")
    assert v.symptom == "unsauber_verdacht" and v.wohnung_ids == [M2]
    assert v.eroeffnet_um == t("2026-11-28T11:50")
    assert v.geschichte == R3                               # nächste Anreise


def test_nachtankunft_ohne_dienst():
    p = neu()
    v, tk = ticket(p, "lead_gaesteservice/nachtdienst/2026-12-02#1")
    assert v.geschichte == R15 and v.wohnung_ids == [N2]
    assert tk.soll.abteilung == "lead_gaesteservice"
    assert R15 in tk.soll.detail("ankunft")
    # Sa 28.11. 23:30 (R8) hat das Nacht-Telefon: kein Ticket.
    assert not any("nachtdienst/2026-11-28" in k for v in p.vorgaenge.values() for k in v.tickets)


def test_postfach_ungelesen():
    haus = bauen("mini", t(START)).welt.wohnung(N1).haus
    vs = Verstaendnis(klar=True, fallart="kein_vorgang", gilt_fuer={
        "ebene": "haus", "id": haus, "von": "2026-12-01T00:00", "art": "code_wechsel"})
    ki = FesteKI(verstaendnisse={f"waechter-postfach-{MAIL2}": vs})
    p = neu(ki)
    [v] = vorgaenge(p, "information")
    assert v.wert("gilt_fuer", f"haus:{haus}:code_wechsel") is not None
    assert N1 in v.wohnung_ids and N2 in v.wohnung_ids
    assert any(e.signal_id == f"waechter-postfach-{MAIL2}" for e in v.tagebuch)
    # Mails ohne Verständnis (KeineKI-Verhalten) bleiben ohne Vorgang und werden nicht wiederholt.
    aufrufe = len(ki.aufrufe)
    p._waechter(p.uhr.jetzt())
    assert len(ki.aufrufe) == aufrufe


def test_wissen_veraltet():
    p = neu()
    [v] = vorgaenge(p, "wissenskonflikt")
    assert v.wohnung_ids == [M3] and v.objekt == "geraet:Router"
    daten = json.loads(v.wert("veraltet", K2))
    assert daten["eintrag"] == K2 and daten["wartung_fertig"].startswith("2026-11-15")
    assert v.tagebuch[0].gemeldet_um == t("2026-11-15T10:30")


def test_fruehere_meldungen():
    p = neu()
    p.einliefern(eingang.nachricht(t(START), "gast", "Gast", "Therme aus", p.welt, wohnung=N3,
                                   verstanden={"fallart": "defekt", "symptom": "therme_stoerung",
                                               "meldungen": [["defekt", "ja"]]}))
    [v] = [v for v in vorgaenge(p, "defekt") if v.symptom == "therme_stoerung"]
    assert v.wert("fruehere_meldungen") == "1"              # Wartung Therme 11.11.
    [u] = vorgaenge(p, "ursache")
    assert u.wohnung_ids == [N3]


def test_funde_in_der_sicht():
    p = neu()
    funde = sichten.waechter_daten(p)
    json.dumps(funde)
    doppel = next(f for f in funde if f["art"] == "doppelbuchung")
    assert doppel["wohnung"] == M3
    assert doppel["unentdeckt_seit"] == t("2026-11-26T22:14").isoformat()
    assert doppel["erkannt_um"] == t(START).isoformat()
    assert doppel["vorgang_id"] == vorgaenge(p, "doppelbuchung")[0].id
    assert len(arten(p.protokoll.zeilen, "WAECHTER")) == len(funde)


def test_waechter_idempotent():
    p = neu()
    jetzt = p.uhr.jetzt()
    vorher = len(p.protokoll.zeilen)
    p._waechter(jetzt)
    assert len(p.protokoll.zeilen) == vorher
    zeilen = []
    for s in waechter.pruefen(p, jetzt):
        zeilen += p.einliefern(s)
    assert zeilen
    assert all(z.art == "EINGANG" and z.text.endswith("(bereits verarbeitet)") for z in zeilen)
