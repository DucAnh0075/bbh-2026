"""Task 35: Befall – Sperre, Eigentümer zuerst, Reinigungsroute (Spec §29, A4, A5, A13).

Ausgangslage: Der Gast von R9 meldet am 28.11. um 09:15 Bettwanzen in N2.
"""
from datetime import date

from pipeline import eingang
from pipeline.kern import bauen
from tests.conftest import N2, N3, R9, R15, R16, t

BEFALL = {"fallart": "befall", "symptom": "schaedlinge", "meldungen": [["defekt", "ja"]]}
ANRUF = "objektbetreuung/eigentuemer_anruf#1"
KAMMERJAEGER = "objektbetreuung/schaedlingsbekaempfung#1"
HYGIENE = "reinigung/hygiene#1"
SPERRE = "zentrale_planung/sperre#1"
SPERRE2 = "zentrale_planung/sperre2#1"


def neu():
    return bauen("mini", t("2026-11-28T09:10"), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, **kw):
    p.vorspulen(t(zeit))
    if rolle == "gast":
        kw.setdefault("reservierung", R9)
    s = eingang.nachricht(t(zeit), rolle, rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def gemeldet(p=None):
    p = p or neu()
    sag(p, "2026-11-28T09:15", "gast", "Bettwanzen im Bett!", BEFALL)
    return p


def befall(p):
    return next(v for v in p.vorgaenge.values() if v.fallart == "befall")


def zeilen(p, art):
    return [z for z in p.protokoll.zeilen if z.art == art]


def test_sperre_alle_kanaele():
    p = gemeldet()
    v = befall(p)
    sperre = v.tickets[SPERRE]
    assert sperre.status == "ausgefuehrt"
    assert sperre.soll.detail("wohnung") == N2
    assert sperre.soll.detail("von") == "2026-11-28"
    assert p.kalender.belegung(N2, date(2026, 11, 30), date(2026, 12, 1)) == f"gesperrt (V{v.id})"
    vorher = len(zeilen(p, "IGNORIERT"))
    p.vorspulen(t("2026-11-28T10:00"))
    p.einliefern(eingang.kalender(t("2026-11-28T10:00"), "buchung", wohnung=N2,
                                  von=date(2026, 11, 30), bis=date(2026, 12, 1), welt=p.welt))
    neu_ign = zeilen(p, "IGNORIERT")[vorher:]
    assert any("Sperre" in z.text for z in neu_ign)
    assert not [r for r in p.kalender.reservierungen()
                if r.wohnung_id == N2 and r.anreise == date(2026, 11, 30)]


def test_eigentuemer_zuerst():
    p = gemeldet()
    v = befall(p)
    assert v.tickets[ANRUF].status == "ausgefuehrt"
    auftrag = v.tickets[KAMMERJAEGER]
    assert auftrag.status == "offen"
    assert auftrag.soll.eltern == ANRUF and auftrag.soll.startet == "nach_erledigung"
    assert auftrag.soll.detail("an") == "Kammerjäger Süd"
    p.fakt(v.id, "eigentuemer_anwesend_noetig", "ja")
    assert v.tickets[KAMMERJAEGER].status == "offen"
    p.erledigt(f"V{v.id}/{ANRUF}", "Eigentümer will beim Termin dabei sein")
    auftrag = v.tickets[KAMMERJAEGER]
    assert v.tickets[ANRUF].status == "erledigt"
    assert auftrag.status == "ausgefuehrt"
    assert auftrag.soll.detail("eigentuemer_anwesend_noetig") == "ja"


def test_reinigung_gestrichen_und_hygiene():
    p = gemeldet()
    v = befall(p)
    job = next(j for j in p.reinigungsplan.alle()
               if j["wohnung"] == N2 and j["geplant"].date() == date(2026, 11, 29))
    streichen = v.tickets[f"reinigung/streichen/{job['id']}#1"]
    assert streichen.status == "erledigt"
    assert p.reinigungsplan.job(job["id"])["status"] == "gestrichen"
    hygiene = v.tickets[HYGIENE]
    assert hygiene.status == "ausgefuehrt"
    assert hygiene.soll.detail("an") == "Putzteam Nord"
    assert hygiene.soll.detail("zuletzt_drin") == "Ida Wisch"
    zwischen = next(j for j in p.reinigungsplan.alle()
                    if j["wohnung"] == N3 and j["geplant"].date() == date(2026, 11, 29))
    text = hygiene.soll.ergebnis + " " + hygiene.soll.detail("umplanen")
    assert "Ida Wisch" in text
    assert p.welt.wohnung(N3).name in hygiene.soll.detail("umplanen")
    assert zwischen["name"] in hygiene.soll.detail("umplanen")
    assert "29.11." in hygiene.soll.detail("umplanen")


def test_folgende_anreisen_gefaehrdet():
    p = gemeldet()
    v = befall(p)
    kinder = [o for o in p.vorgaenge.values() if o.ursache == v.id]
    assert [o.fallart for o in kinder] == ["anreise_gefaehrdet"]
    a = kinder[0]
    assert a.wert("betrifft_res") == R15
    assert a.wert("anreise") == "2026-12-02"
    assert a.status == "offen"
    assert any(R15 in key for key in a.tickets)


def test_termin_setzt_sperre():
    p = gemeldet()
    v = befall(p)
    p.fakt(v.id, "termin", "2026-12-02")
    p.fakt(v.id, "termin2", "2026-12-16")
    sperre = v.tickets[SPERRE]
    assert sperre.soll.detail("von") == "2026-11-28"
    assert sperre.soll.detail("bis") == "2026-12-03"
    assert sperre.soll.nachweis == "befall_frei"
    zweite = v.tickets[SPERRE2]
    assert zweite.status == "ausgefuehrt"
    assert (zweite.soll.detail("von"), zweite.soll.detail("bis")) == ("2026-12-16", "2026-12-17")
    assert p.kalender.belegung(N2, date(2026, 12, 16), date(2026, 12, 17)) == f"gesperrt (V{v.id})"
    assert p.kalender.belegung(N2, date(2026, 12, 10), date(2026, 12, 11)) is None
    assert v.tickets[KAMMERJAEGER].soll.detail("termin") == "2026-12-02"
    # Freigabe der Firma: Sperre und Auftrag erledigt (R10)
    p.erledigt(f"V{v.id}/{ANRUF}", "ok")
    p.fakt(v.id, "befall_frei", "ja", rolle="handwerker")
    assert v.tickets[SPERRE].status == "erledigt"
    assert v.tickets[KAMMERJAEGER].status == "erledigt"


def test_selbsthilfe_auslage_und_restnacht():
    p = gemeldet()
    sag(p, "2026-11-28T10:30", "gast", "Wir sind ins Hotel gegangen, 140 Euro.",
        {"meldungen": [["gast_selbsthilfe", "hotel"], ["auslage_eur", "140"]]}, vorgang=1)
    v = befall(p)
    auslage = v.tickets[f"gaesteservice/erstattung/{R9}#1"]
    rest = v.tickets[f"gaesteservice/erstattung_restnaechte/{R9}#1"]
    assert auslage.soll.betrag_eur == 140
    assert auslage.status == "wartet_freigabe"
    assert rest.soll.betrag_eur == 100          # 1 Restnacht (28.→29.11.) × 100 €
    assert rest.status == "wartet_freigabe"


def test_fruehere_meldung_im_kopf():
    p = neu()
    frueher = p.welt.gespraeche[R16][0]
    p.archiv.eintragen(N2, frueher["zeit"], "hautreizung", "gast")
    gemeldet(p)
    v = befall(p)
    assert v.wert("fruehere_meldungen") == "1"


def test_ohne_archiv_keine_fruehere_meldung():
    p = gemeldet()
    assert befall(p).wert("fruehere_meldungen") is None
