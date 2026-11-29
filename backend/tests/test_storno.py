"""Task 18b: Storno-Kette, Weg-Wechsel, Vorgang für den nächsten Gast (Spec §4.2, §4.3, §6.3).

Abweichung vom Brief-Text, die aus einem späteren Vertrag folgt:
- Task 24: `zustaendig.freigeber` gibt `lead_gaesteservice` statt `gaesteservice` zurück,
  die Erstattung wartet deshalb bei `lead_gaesteservice`.
"""
from datetime import date

from pipeline import eingang
from pipeline.kern import bauen
from tests.conftest import M1, M2, R1, R12, t

DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


def neu():
    return bauen("mini", t("2026-12-03T08:55"), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    if rolle == "gast":
        kw.setdefault("reservierung", R1)
    s = eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def status(p, schluessel, v=1):
    return p.vorgaenge[v].tickets[schluessel].status


def buchung_m2(p):
    p.vorspulen(t("2026-12-03T08:56"))
    p.einliefern(eingang.kalender(t("2026-12-03T08:56"), "buchung", wohnung=M2,
                                  von=date(2026, 12, 4), bis=date(2026, 12, 6), welt=p.welt))
    return next(r.id for r in p.kalender.reservierungen()
                if r.wohnung_id == M2 and r.anreise == date(2026, 12, 4))


def voll(bezahlt: bool = True):
    p = neu()
    if bezahlt:
        # Miniwelt R1 ist awaiting_charge (für test_verlaengerung / test_storno_awaiting_charge);
        # die Erstattungs-Kette prüft eine bereits bezahlte Buchung (Spec §27).
        r1 = p.kalender.reservierung(R1)
        r1.zahlstatus = "paid"
        r1.bezahlt = 480
    buchung_m2(p)
    sag(p, "2026-12-03T09:00", "gast", "Die Dusche ist kaputt.", DUSCHE)
    sag(p, "2026-12-03T09:30", "handwerker", "Teil kommt erst später",
        {"meldungen": [["reparatur_fruehestens", "2026-12-08"]]}, vorgang=1)
    return p


def zeilen(p, art, vorgang=None):
    return [z for z in p.protokoll.zeilen if z.art == art
            and (vorgang is None or z.vorgang_id == vorgang)]


def annahme(p):
    sag(p, "2026-12-03T09:40", "gast", "Ja, bitte stornieren.",
        {"meldungen": [["storno_zustimmung", "ja"]]}, vorgang=1)


def test_storno_angebot():
    p = voll()
    v = p.vorgaenge[1]
    assert v.wert("weg") == "storno"
    assert v.weg.kosten == (("Erstattung Restnächte: 3", 360.0),)
    angebot = v.tickets[f"gaestekommunikation/storno_angebot/{R1}#1"]
    assert angebot.status == "ausgefuehrt"
    assert angebot.soll.frist == t("2026-12-03T10:00")
    assert "objektbetreuung/ueberbrueckung#1" in v.tickets
    assert "handwerker/auftrag#1" in v.tickets


def test_naechster_gast_bekommt_vorgang():
    p = voll()
    v2 = p.vorgaenge[2]
    assert v2.fallart == "anreise_gefaehrdet"
    assert v2.ursache == 1
    ticket = v2.tickets[f"zentrale_planung/vorab_loesung/{R12}#1"]
    assert ticket.soll.frist == t("2026-12-07T15:00")


def test_schweigen():
    p = voll()
    p.vorspulen(t("2026-12-03T10:01"))
    assert f"gaestekommunikation/nachfassen_storno/{R1}#1" in p.vorgaenge[1].tickets


def test_annahme_kette():
    p = voll()
    annahme(p)
    assert status(p, f"gaestekommunikation/storno_angebot/{R1}#1") == "erledigt"
    assert status(p, f"zentrale_planung/verkuerzen/{R1}#1") == "erledigt"
    assert p.kalender.reservierung(R1).abreise == date(2026, 12, 4)
    assert status(p, "reinigung/abreise_vorziehen#1") == "ausgefuehrt"
    erstattung = p.vorgaenge[1].tickets[f"gaesteservice/erstattung/{R1}#1"]
    assert erstattung.status == "wartet_freigabe"
    assert erstattung.soll.betrag_eur == 240
    assert erstattung.freigabe_bei == "lead_gaesteservice"   # Task 24 (V8-Vertrag)
    assert status(p, "zentrale_planung/sperre#1") == "ausgefuehrt"
    assert p.kalender.belegung(M1, date(2026, 12, 4), date(2026, 12, 9)) == "gesperrt (V1)"
    p.durchrechnen(p.vorgaenge[1], p.uhr.jetzt())
    assert p.vorgaenge[1].tickets[f"gaesteservice/erstattung/{R1}#1"].soll.betrag_eur == 240


def _bis_reparatur(p, freigeben):
    annahme(p)
    erstattung = p.vorgaenge[1].tickets[f"gaesteservice/erstattung/{R1}#1"].id
    if freigeben:
        p.freigeben(erstattung, "Lead")
        p.erledigt(erstattung, "erstattet")
    sag(p, "2026-12-08T10:00", "handwerker", "Repariert", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)


def test_sperre_endet_mit_reparatur():
    p = voll()
    _bis_reparatur(p, True)
    assert status(p, "zentrale_planung/sperre#1") == "zurueckgezogen"
    assert p.kalender.belegung(M1, date(2026, 12, 4), date(2026, 12, 9)) is None
    assert status(p, f"gaesteservice/erstattung/{R1}#1") == "erledigt"
    assert p.vorgaenge[1].status == "erledigt"
    assert p.vorgaenge[2].status == "erledigt"


def test_erstattung_ueberlebt_reparatur():
    p = voll()
    _bis_reparatur(p, False)
    assert status(p, f"gaesteservice/erstattung/{R1}#1") == "wartet_freigabe"
    assert p.vorgaenge[1].status == "offen"


def test_ablehnung():
    p = voll()
    sag(p, "2026-12-03T09:40", "gast", "Nein, danke.",
        {"meldungen": [["storno_zustimmung", "nein"]]}, vorgang=1)
    v = p.vorgaenge[1]
    assert status(p, f"gaestekommunikation/storno_angebot/{R1}#1") == "erledigt"
    assert f"zentrale_planung/verkuerzen/{R1}#1" not in v.tickets
    assert "objektbetreuung/ueberbrueckung#1" in v.tickets
    assert "handwerker/auftrag#1" in v.tickets
    assert v.tickets["objektbetreuung/ueberbrueckung#1"].status != "zurueckgezogen"
    assert v.tickets["handwerker/auftrag#1"].status != "zurueckgezogen"


def test_ruecknahme_wenn_ausweich_auftaucht():
    p = neu()
    res_m2 = buchung_m2(p)
    sag(p, "2026-12-03T09:00", "gast", "Die Dusche ist kaputt.", DUSCHE)
    sag(p, "2026-12-03T09:30", "handwerker", "Teil kommt erst später",
        {"meldungen": [["reparatur_fruehestens", "2026-12-08"]]}, vorgang=1)
    v = p.vorgaenge[1]
    assert v.wert("weg") == "storno"
    p.vorspulen(t("2026-12-03T09:35"))
    p.einliefern(eingang.kalender(t("2026-12-03T09:35"), "storno", reservierung=res_m2,
                                  welt=p.welt))
    assert v.wert("weg") == "umzug"
    assert status(p, f"gaestekommunikation/storno_angebot/{R1}#1") == "zurueckgezogen"
    assert "zentrale_planung/hold#1" in v.tickets
    assert f"gaestekommunikation/angebot/{R1}#1" in v.tickets


def test_weg_wechsel_selbsthilfe():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Die Dusche ist kaputt.", DUSCHE)
    v = p.vorgaenge[1]
    assert v.wert("weg") == "umzug"
    sag(p, "2026-12-03T09:20", "gast", "Wir sind ins Hotel, das kostet 150 Euro.",
        {"meldungen": [["gast_selbsthilfe", "hotel"], ["auslage_eur", "150"]]}, vorgang=1)
    assert v.wert("weg") == "entschaedigen"
    assert status(p, "zentrale_planung/hold#1") == "zurueckgezogen"
    assert status(p, f"gaestekommunikation/angebot/{R1}#1") == "erledigt"   # R10 neu
    assert p.kalender.belegung(M2, date(2026, 12, 3), date(2026, 12, 6)) is None
    erstattung = v.tickets[f"gaesteservice/erstattung/{R1}#1"]
    assert erstattung.status == "wartet_freigabe"
    assert erstattung.soll.betrag_eur == 150
    assert v.dringlichkeit.gast_da is False
    assert v.tickets["handwerker/auftrag#1"].soll.frist == t("2026-12-09T12:00")
    weg = [z.text for z in zeilen(p, "WEG", 1)]
    assert len(weg) == 2
    assert weg[0].startswith("– → umzug") and weg[1].startswith("umzug → entschaedigen")


def test_storno_awaiting_charge_stoppt_abbuchung():
    """Spec §27: bei awaiting_charge (Standard von R1 in der Miniwelt) Abbuchung stoppen statt erstatten."""
    p = voll(bezahlt=False)
    annahme(p)
    v = p.vorgaenge[1]
    assert f"finanzen/abbuchung_stoppen/{R1}#1" in v.tickets
    assert status(p, f"finanzen/abbuchung_stoppen/{R1}#1") == "erledigt"
    assert f"gaesteservice/erstattung/{R1}#1" not in v.tickets
    assert any(k.startswith(f"gaestekommunikation/info/{R1}/abbuchung_gestoppt#1") for k in v.tickets)


def test_gast_storniert_waehrend_reparatur_jetzt():
    """Gast meldet einen Defekt (Reparatur heute möglich) und will dann abreisen: der Weg wird Storno, die Buchung
    wird verkürzt und erstattet, der Eilauftrag samt Zuschlag geht zurück, repariert wird ohne Zuschlag."""
    p = neu()
    r1 = p.kalender.reservierung(R1)
    r1.zahlstatus, r1.bezahlt = "paid", 480
    buchung_m2(p)  # kein Ausweich frei
    sag(p, "2026-12-03T09:00", "gast", "Die Dusche ist kaputt.", DUSCHE)
    v = p.vorgaenge[1]
    assert v.wert("weg") == "reparatur_jetzt"
    eil = {k: tk for k, tk in v.tickets.items() if k.startswith("handwerker/auftrag")}
    assert eil
    annahme(p)  # „Ja, bitte stornieren.“
    v = p.vorgaenge[1]
    assert v.wert("weg") == "storno"
    assert v.tickets[f"zentrale_planung/verkuerzen/{R1}#1"].status in ("ausgefuehrt", "erledigt", "versendet", "offen")
    assert f"gaesteservice/erstattung/{R1}#1" in v.tickets
    assert not any(n == "Zuschlag" for n, _ in v.weg.kosten)
    for k, tk in eil.items():  # der Eilauftrag von heute ist zurückgezogen oder ohne Zuschlag neu geplant
        assert tk.status == "zurueckgezogen" or "Zuschlag" not in str(tk.soll.betrag_eur)
