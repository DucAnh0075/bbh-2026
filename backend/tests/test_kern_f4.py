"""Task 25: Kern Fassung 4 (Spec §17, §18, §20, §21). Alles auf der Miniwelt.

Workflows der Tasks 26–39 (zusage, wissenskonflikt, verlaengerung …) gibt es noch nicht:
Tests prüfen hier nur, dass der Vorgang mit der richtigen Fallart entsteht.
"""
from datetime import datetime

import pytest

from pipeline import eingang, praedikat, szenario, waechter
from pipeline.kern import bauen
from tests.conftest import M1, M2, N1, R1, R8, R17, R19, SN1, t

DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


def neu(start="2026-12-03T08:55"):
    return bauen("mini", t(start), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


def arten(zeilen, art):
    return [z for z in zeilen if z.art == art]


# ---------- Quellen ----------

def test_verlauf_signal():
    sz = {"name": "probe", "beschreibung": "", "start": "2026-11-28T10:00", "stufe2": False,
          "schritte": [{"verlauf": {"situation": "S12", "index": 1},
                        "verstanden": {"zusagen": [{"art": "rueckmeldung",
                                                    "abteilung": "gaesteservice"}]}}]}
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    zusage = vorgaenge(p, "zusage")
    assert len(zusage) == 1
    v = zusage[0]
    assert v.geschichte == R17 and v.wohnung_ids == [M1]
    assert v.wert("zusage", f"rueckmeldung/{R17}") is not None
    assert arten(p.protokoll.zeilen, "ZUSAGE")
    assert vorgaenge(p, "sonstiges") == []          # keine Fallart → kein eigenes Problem


def test_geraet_signal():
    p = neu("2026-11-28T10:00")
    p.vorspulen(t("2026-11-28T16:00"))
    p.einliefern(eingang.geraet(t("2026-11-28T16:00"), "code_ohne_schloss", SN1, p.welt))
    zugang = vorgaenge(p, "zugang")
    assert len(zugang) == 1
    v = zugang[0]
    assert v.objekt == "zugang:apartment_door"
    assert v.symptom == "zugang_fehlgeschlagen"
    assert v.wohnung_ids == [N1]
    assert v.geschichte == R8                       # R8 ist in N1 anwesend
    assert v.wert("defekt", "zugang:apartment_door") == "ja"


def test_geraet_akku_ueber_schwelle_ist_nur_stand():
    p = neu("2026-11-28T10:00")
    zeilen = p.einliefern(eingang.geraet(t("2026-11-28T11:00"), "akku", SN1, p.welt, prozent=55))
    assert vorgaenge(p, "zugang") == []
    assert arten(zeilen, "IGNORIERT")
    assert p.welt.schloesser[SN1]["batteryLevel"] == 55
    zeilen = p.einliefern(eingang.geraet(t("2026-11-28T11:05"), "akku", SN1, p.welt, prozent=8))
    assert vorgaenge(p, "zugang")[0].symptom == "schloss_akku"


def test_automatik_sendet_guide():
    p = neu("2026-11-28T10:00")
    zeilen = p.vorspulen(t("2026-11-29T10:01"))
    nachrichten = p.aw.gast_nachrichten[R19]
    assert len(nachrichten) == 1
    assert "{geheim:" in nachrichten[0]["text"]
    assert p.aw.eingesetzt >= 1
    assert any("Guide an " + R19 in z.text for z in arten(zeilen, "NACHRICHT"))
    p.vorspulen(t("2026-11-29T12:00"))              # kein zweiter Versand
    assert len(p.aw.gast_nachrichten[R19]) == 1


def test_automatik_ausgesetzt():
    p = neu("2026-11-28T10:00")
    p.automatik.aussetzen(R19)
    zeilen = p.vorspulen(t("2026-11-29T10:01"))
    assert R19 not in p.aw.gast_nachrichten
    assert any(R19 in z.text and "(ausgesetzt)" in z.text for z in arten(zeilen, "IGNORIERT"))


def test_waechter_im_vorspulen(monkeypatch):
    aufrufe: list[datetime] = []

    def regel(p, jetzt):
        aufrufe.append(jetzt)
        return [eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "Wächter-Probe",
                                  p.welt, reservierung=R1,
                                  verstanden={"fallart": "kein_vorgang"})]

    monkeypatch.setattr(waechter, "REGELN", [regel])
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    vorher = len(aufrufe)
    assert vorher >= 1                              # nach dem Signal
    zeilen = p.vorspulen(t("2026-12-03T09:31"))
    ereignisse = len(arten(zeilen, "FRIST"))
    assert ereignisse >= 1
    assert len(aufrufe) - vorher == ereignisse      # genau einmal je Ereignis
    # Das Wächter-Signal kam nur einmal durch (stabile ID).
    assert sum("Wächter-Probe" in z.text for z in arten(p.protokoll.zeilen, "EINGANG")) == 1


# ---------- Probleme ----------

def test_behauptung_erzeugt_wissenskonflikt():
    p = neu("2026-11-28T08:00")
    sag(p, "2026-11-28T08:56", "auto_reply", "Ja, es gibt eine.",
        {"behauptungen": [{"quelle": "auto_reply", "gegenstand": "Washing machine",
                           "aussage": "vorhanden"}]}, absender="Auto-reply", reservierung=R1)
    konflikt = vorgaenge(p, "wissenskonflikt")
    assert len(konflikt) == 1
    assert konflikt[0].objekt == "geraet:Washing machine"
    assert konflikt[0].wert("behauptung", "Washing machine") is not None
    assert arten(p.protokoll.zeilen, "WISSEN")


def test_behauptung_ohne_widerspruch():
    p = neu("2026-11-28T08:00")
    sag(p, "2026-11-28T08:56", "auto_reply", "Ja.",
        {"behauptungen": [{"quelle": "auto_reply", "gegenstand": "Dryer",
                           "aussage": "vorhanden"}]}, absender="Auto-reply", reservierung=R1)
    assert vorgaenge(p, "wissenskonflikt") == []


def test_zusage_erzeugt_vorgang():
    p = neu()
    sag(p, "2026-12-03T09:00", "team", "Spät-Checkout 12:30 ist in Ordnung.",
        {"zusagen": [{"art": "spaet_checkout", "wert": "12:30",
                      "faellig": "2026-12-06T12:30", "abteilung": "gaestekommunikation"}]},
        absender="Team", reservierung=R1)
    sag(p, "2026-12-03T09:05", "team", "Wir melden uns.",
        {"zusagen": [{"art": "rueckruf"}]}, absender="Team", reservierung=R1)
    zusage = vorgaenge(p, "zusage")
    assert len(zusage) == 1                         # eine Gastgeschichte, ein Vorgang
    assert zusage[0].wert("zusage", f"spaet_checkout/{R1}") is not None
    assert zusage[0].wert("zusage", f"rueckruf/{R1}") is not None


def test_anliegen_fallart():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Können wir zwei Nächte länger bleiben?",
        {"anliegen": [{"art": "verlaengerung", "wert": "2"}]}, reservierung=R1)
    v = vorgaenge(p, "verlaengerung")
    assert len(v) == 1 and v[0].wohnung_ids == [M1] and v[0].geschichte == R1
    sag(p, "2026-12-03T09:10", "gast", "Wir brauchen noch Handtücher.",
        {"anliegen": [{"art": "waesche"}]}, reservierung=R1)
    assert len(vorgaenge(p, "wunsch")) == 1


def test_anliegen_storno_an_bestehenden_vorgang():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    sag(p, "2026-12-03T09:20", "gast", "Dann stornieren wir lieber.",
        {"anliegen": [{"art": "storno"}]}, reservierung=R1)
    assert p.vorgaenge[1].wert("anliegen", "storno") is not None
    assert len(p.vorgaenge) == 1


def test_gilt_fuer_information_und_haus_kinder(welt):
    haus = welt.wohnung(N1).haus
    p = neu("2026-11-30T09:00")
    sag(p, "2026-11-30T09:00", "hausverwaltung", "Wartung",
        {"gilt_fuer": {"ebene": "haus", "id": haus, "art": "wartung",
                       "von": "2026-12-01T08:00", "bis": "2026-12-01T18:00"}},
        absender="Hausverwaltung", quelle="mail")
    info = vorgaenge(p, "information")
    assert len(info) == 1 and N1 in info[0].wohnung_ids
    hv = [v for v in p.vorgaenge.values() if v.umfang == "haus"]
    assert len(hv) == 1 and hv[0].wert("umfang_bestaetigt") == "ja"
    assert p.postfach and N1 in p.postfach[0]["wohnungen"]
    # R19 zieht in der Geltungszeit ein → Kind des Haus-Vorgangs
    p.vorspulen(t("2026-12-01T15:00"))
    p.einliefern(eingang.plan(t("2026-12-01T15:00"), "ankunft", p.welt, res=R19))
    kinder = [v for v in p.vorgaenge.values() if v.ursache == hv[0].id]
    assert len(kinder) == 1 and kinder[0].geschichte == R19
    p.einliefern(eingang.plan(t("2026-12-01T15:01"), "ankunft", p.welt, res=R19))
    assert len([v for v in p.vorgaenge.values() if v.ursache == hv[0].id]) == 1


def test_plan_reinigung_fertig():
    p = neu("2026-11-29T09:00")
    zeilen = p.einliefern(eingang.plan(t("2026-11-29T12:00"), "reinigung_fertig", p.welt,
                                       job="90000008"))
    assert p.reinigungsplan.job("90000008")["status"] == "finished"
    assert arten(zeilen, "RESSOURCE")


# ---------- Geheimnisse ----------

def test_geheim_nie_im_protokoll():
    p = neu("2026-11-28T10:00")
    p.vorspulen(t("2026-11-28T16:00"))
    p.einliefern(eingang.geraet(t("2026-11-28T16:00"), "code_ohne_schloss", SN1, p.welt))
    sag(p, "2026-11-28T16:05", "gast", "Der Code 424242 geht nicht, die Box mit 2222 auch nicht.",
        {"probleme": [{"fallart": "zugang", "symptom": "zugang_fehlgeschlagen",
                       "objekt": "zugang:apartment_door", "meldungen": [["defekt", "ja"]]}]},
        reservierung=R8)
    p.vorspulen(t("2026-11-29T10:01"))              # Guides mit Codes als Platzhalter
    assert p.aw.eingesetzt >= 1
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund
    for v in p.vorgaenge.values():
        assert praedikat.ziffern_verstoesse(str(v.faktenblatt.get("gespraech"))) == []


# ---------- Freigabe, Fixpunkt, Stufen, Rückbau ----------

def test_freigeben_mit_betrag():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt",
        {**DUSCHE, "meldungen": [["defekt", "ja"], ["kosten_eur", "450"]]}, reservierung=R1)
    v = p.vorgaenge[1]
    t1 = v.tickets["handwerker/auftrag#1"]
    assert t1.status == "wartet_freigabe"
    p.freigeben(t1.id, "Lead", betrag=500)
    assert t1.status == "ausgefuehrt"
    assert t1.freigabe is not None and t1.freigabe.betrag == 500
    assert p.freigaben == [t1.freigabe]
    assert v.wert("betrag_entschieden", "handwerker/auftrag#1") == "500"
    eintrag = v.geltend[("betrag_entschieden", "handwerker/auftrag#1")]
    assert eintrag.rolle in ("lead_objektbetreuung", "lead_gaesteservice", "mensch")


def test_ressource_fixpunkt():
    p = neu()
    sag(p, "2026-12-03T08:56", "gast", "Frage", {"fallart": "sonstiges"}, reservierung=R8)
    andere = p.vorgaenge[1]
    andere.abhaengig.add(("kalender", M2))         # liest die Belegung von M2
    gerechnet: list[int] = []
    original = p.durchrechnen

    def spion(v, anlass, _tiefe=0):
        gerechnet.append(v.id)
        return original(v, anlass, _tiefe)

    p.durchrechnen = spion
    zeilen = sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    assert p.kalender.belegung(M2, t("2026-12-03T00:00").date(), t("2026-12-06T00:00").date())
    assert 1 in gerechnet                           # der zweite Vorgang wurde neu gerechnet
    assert any("Musterhof 2" in z.text and "V1 neu gerechnet" in z.text
               for z in arten(zeilen, "RESSOURCE"))


def test_fixpunkt_grenze(monkeypatch):
    from pipeline import kern
    from pipeline.modell import Ressource

    p = neu()
    sag(p, "2026-12-03T08:56", "gast", "Frage", {"fallart": "sonstiges"}, reservierung=R8)
    v = p.vorgaenge[1]
    original = p.durchrechnen

    def unruhig(o, anlass, _tiefe=0):              # jede Rechnung erzeugt eine neue Ressource
        original(o, anlass, _tiefe)
        o.abhaengig.add(("lager", "X"))
        p.aw.ressourcen.append(Ressource("lager", "X"))

    p.durchrechnen = unruhig
    # ohne Urheber-Buchführung: die Ressource kommt jedes Mal „von außen“
    monkeypatch.setattr(p, "_rechnen", lambda o, anlass: p.durchrechnen(o, anlass))
    p.aw.ressourcen.append(Ressource("lager", "X"))
    v.abhaengig.add(("lager", "X"))
    p._fixpunkt(p.uhr.jetzt())
    blocker = [z for z in arten(p.protokoll.zeilen, "BLOCKER") if "keine stabile Lage" in z.text]
    assert len(blocker) == 1
    assert len(arten(p.protokoll.zeilen, "RESSOURCE")) == kern.MAX_FIXPUNKT
    assert p.aw.posteingang["lead_objektbetreuung"]


def test_geloest_dann_erledigt():
    sz = szenario.laden("dusche")
    p = szenario.pipeline_fuer(sz, "mini")
    stand: list[tuple[str, int]] = []
    szenario.abspielen(sz, p, lambda s, z: stand.append((p.vorgaenge[1].status,
                                                        p.vorgaenge[1].stufe)))
    assert stand[8] == ("geloest", 4)               # Schritt 9, 12:00: Handwerker behebt
    v1 = p.vorgaenge[1]
    assert f"gaestekommunikation/nachfragen/{R1}#1" in v1.tickets
    assert stand[9] == ("erledigt", 5)              # Schritt 10: Gast bestätigt
    assert stand[0][1] == 0


def test_rueckbau_gescheitert_geht_an_lead():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Dusche kaputt", DUSCHE, reservierung=R1)
    v = p.vorgaenge[1]
    v.tickets["handwerker/auftrag#1"].rueckbau = "gescheitert"
    p._kaskade([v], p.uhr.jetzt())
    key = "lead_objektbetreuung/rueckbau/handwerker/auftrag#1"
    assert key in v.tickets and v.tickets[key].status == "ausgefuehrt"
    p.erledigt(v.tickets[key].id, "erledigt", "Lead")
    assert v.wert("rueckbau_geklaert", "handwerker/auftrag#1") == "erledigt"
    assert v.tickets[key].status == "erledigt"


def test_vorlauf_ohne_text():
    p = neu("2026-11-28T10:00")
    zeilen = szenario._vorlauf(p) or p.protokoll.zeilen
    assert any(z.text.startswith("vorlauf:") for z in arten(zeilen, "EINGANG"))
    assert p.archiv.fruehere(M2, "reinigung", t("2026-11-01T00:00"))
    gespraech = [e for e in p.archiv.alle() if e.familie == "gespraech"]
    assert gespraech and all(e.kurz == "" for e in gespraech)
    assert p.geraete[SN1]["akku"] == 9 and p.geraete[SN1]["wohnung"] == N1
    # ohne Text kein Stufe-0-Signal: Vorgänge entstehen nur aus Wächtern (Task 26)
    assert all(v.tagebuch[0].signal_id.startswith("waechter-") for v in p.vorgaenge.values())


@pytest.mark.parametrize("ereignis", ["tor", "haustuer"])
def test_geraet_objekt_je_ereignis(ereignis):
    p = neu("2026-11-28T10:00")
    p.einliefern(eingang.geraet(t("2026-11-28T16:00"), ereignis, SN1, p.welt))
    objekt = {"tor": "zugang:main_gate", "haustuer": "zugang:building_door"}[ereignis]
    assert vorgaenge(p, "zugang")[0].objekt == objekt
