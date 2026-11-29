"""Task 32: Verlängerung (Spec §25, §24, §31; A6, A7). Start Sa 28.11. 10:00.

Abweichungen vom Brief-Text (im Bericht begründet):
- `test_frei_direkt` nimmt R12 statt R5: R5 (M3, bis 08.12.) überschneidet sich in der
  Miniwelt mit R13 (M3, 06.–09.12., Doppelbuchung V7); jede Verlängerung von R5 ist blockiert.
- Kanalbuchungen (A7): den Nachtpreis entscheidet die Zentrale Planung (Fakt `nachtpreis_eur`).
- `aussenwelt` kennt die Aktion `kredit` noch nicht (KERN-BEDARF): nach der Freigabe wird
  der Status des Kredit-Tickets hier nicht geprüft, nur dass die Bestätigung folgt.
- Die neue Buchung auf M2 berührt den Vorgang noch nicht von selbst (KERN-BEDARF `liest`);
  der Test rechnet ihn danach einmal von Hand durch.
"""
from datetime import date

from pipeline import aussenwelt, eingang
from pipeline.kern import bauen
from pipeline.reinigungsplan import GESTRICHEN
from pipeline.workflows import verlaengerung
from tests.conftest import M1, M2, M4, R1, R6, R7, R12, t


def neu():
    return bauen("mini", t("2026-11-28T10:00"), stufe2=False)


def anfrage(p, res, bis, zeit="2026-11-28T10:05", frist=None):
    p.vorspulen(t(zeit))
    verstanden = {"anliegen": [{"art": "verlaengerung", "wert": bis}]}
    if frist:
        verstanden["probleme"] = [{"fallart": "verlaengerung",
                                   "meldungen": [["frist_genannt", frist]]}]
    p.einliefern(eingang.nachricht(t(zeit), "gast", "Gast", "Können wir verlängern?", p.welt,
                                   reservierung=res, verstanden=verstanden))
    return vorgang(p)


def vorgang(p):
    return next(v for v in p.vorgaenge.values() if v.fallart == "verlaengerung")


def status(v, key):
    t_ = v.tickets.get(key)
    return t_.status if t_ else None


def kredit_freigeben(p, v, res=R6):
    p.freigeben(v.tickets[f"gaesteservice/verlaengerung_freigabe/{res}#1"].id, "Lead")


def test_frei_direkt():
    p = neu()
    v = anfrage(p, R12, "2026-12-13")
    assert v.wert("weg") == "direkt"
    hold = v.tickets[f"zentrale_planung/hold/{R12}#1"]
    assert hold.status == "ausgefuehrt"
    assert p.kalender.belegung(M1, date(2026, 12, 11), date(2026, 12, 13)) == f"Hold V{v.id}"
    info = v.tickets[f"gaestekommunikation/info/{R12}/verlaengerung_vorgemerkt#1"]
    assert info.status == "erledigt"
    assert "vorgemerkt" in info.soll.detail("text")
    # Kanalbuchung: Preis entscheidet die Zentrale Planung (A7), Bestätigung erst danach.
    assert status(v, f"zentrale_planung/preis/{R12}#1") == "ausgefuehrt"
    assert f"zentrale_planung/verlaengern/{R12}#1" not in v.tickets
    p.fakt(v.id, "nachtpreis_eur", "110", bezug=R12, rolle="zentrale_planung")
    assert status(v, f"zentrale_planung/verlaengern/{R12}#1") == "erledigt"
    assert p.kalender.reservierung(R12).abreise == date(2026, 12, 13)
    assert status(v, f"zentrale_planung/hold/{R12}#1") == "erledigt"
    assert v.tickets[f"finanzen/forderung/{R12}#1"].soll.betrag_eur == 220


def test_blockiert_vorab_umzug_anderer_gast():
    p = neu()
    v = anfrage(p, R6, "2026-12-06")
    assert v.wert("weg") == "vorab_umzug"
    kredit_freigeben(p, v)
    hold = v.tickets[f"zentrale_planung/hold/{R7}#1"]
    assert hold.soll.detail("wohnung") == M2 and hold.status == "ausgefuehrt"
    angebot = v.tickets[f"gaestekommunikation/vorab_umzug/{R7}#1"]
    assert angebot.status == "erledigt"
    # min(Freigabe + 24 Std., Anreise − 50 Std., Guide-Termin − 1 Std.)
    assert angebot.soll.frist == t("2026-11-29T10:05")
    assert f"zentrale_planung/verlaengern/{R6}#1" not in v.tickets

    p.vorspulen(t("2026-11-28T12:00"))
    p.einliefern(eingang.nachricht(t("2026-11-28T12:00"), "gast", "Gast 2", "Ja, gern", p.welt,
                                   reservierung=R7, vorgang=v.id,
                                   verstanden={"meldungen": [["umzug_zustimmung", "ja", R7]]}))
    assert status(v, f"zentrale_planung/umbuchung/{R7}#1") == "erledigt"
    assert p.kalender.reservierung(R7).wohnung_id == M2
    assert status(v, f"zentrale_planung/verlaengern/{R6}#1") == "erledigt"
    assert p.kalender.reservierung(R6).abreise == date(2026, 12, 6)
    assert v.wert("weg") == "vorab_umzug"
    assert status(v, f"zentrale_planung/hold/{R7}#1") == "erledigt"


def test_offener_betrag_braucht_freigabe():
    p = neu()
    v = anfrage(p, R6, "2026-12-04", frist="2026-11-28T18:00")
    assert v.wert("weg") == "direkt"
    kredit = v.tickets[f"gaesteservice/verlaengerung_freigabe/{R6}#1"]
    assert kredit.soll.aktion == "kredit"
    assert kredit.status == "wartet_freigabe"
    assert kredit.freigabe_bei == "lead_gaesteservice"
    assert kredit.soll.frist == t("2026-11-28T18:00")
    assert f"zentrale_planung/verlaengern/{R6}#1" not in v.tickets
    assert f"gaestekommunikation/info/{R6}/verlaengerung_bestaetigt#1" not in v.tickets
    kredit_freigeben(p, v)
    assert v.tickets[f"gaesteservice/verlaengerung_freigabe/{R6}#1"].freigabe is not None
    assert status(v, f"zentrale_planung/verlaengern/{R6}#1") == "erledigt"
    assert status(v, f"gaestekommunikation/info/{R6}/verlaengerung_bestaetigt#1") == "erledigt"
    # Rechnung an die Firma (rechnung_an)
    rechnung = v.tickets[f"gaesteservice/rechnung/{R6}#1"]
    assert rechnung.status == "ausgefuehrt"                # Auftrag, keine Geld-Freigabe
    assert rechnung.soll.detail("betrag") == "100"


def test_reinigung_und_codes_folgen():
    p = neu()
    job = p.reinigungsplan.anlegen(M4, t("2026-12-03T11:00"), R6, "Reinigung Süd")
    p.zugangscodes._codes.append({"schloss": "sml-test-m4", "res": R6, "wohnung": M4,
                                  "von": t("2026-11-29T15:00"), "bis": t("2026-12-03T10:00"),
                                  "status": "active"})
    v = anfrage(p, R6, "2026-12-06")
    kredit_freigeben(p, v)
    p.vorspulen(t("2026-11-28T12:00"))
    p.einliefern(eingang.nachricht(t("2026-11-28T12:00"), "gast", "Gast 2", "Ja", p.welt,
                                   reservierung=R7, vorgang=v.id,
                                   verstanden={"meldungen": [["umzug_zustimmung", "ja", R7]]}))
    assert status(v, f"reinigung/streichen/{R6}#1") == "erledigt"
    assert p.reinigungsplan.job(job)["status"] == GESTRICHEN
    neu_job = v.tickets[f"reinigung/anlegen/{R6}#1"]
    assert neu_job.status == "erledigt"
    assert p.reinigungsplan.job(neu_job.beleg)["geplant"] == t("2026-12-06T11:00")
    assert status(v, f"objektbetreuung/code_verlaengern/{R6}#1") == "erledigt"
    assert p.zugangscodes.fuer(R6)[0]["bis"] == t("2026-12-06T10:00")


def test_ohne_codes_kein_code_ticket():
    p = neu()
    v = anfrage(p, R6, "2026-12-04")
    kredit_freigeben(p, v)
    assert f"objektbetreuung/code_verlaengern/{R6}#1" not in v.tickets
    assert f"reinigung/streichen/{R6}#1" not in v.tickets
    assert status(v, f"reinigung/anlegen/{R6}#1") == "erledigt"


def test_lange_aufenthalte_zusatzvertrag():
    p = neu()
    v = anfrage(p, R12, "2027-01-13")                     # 09.12. + 35 Nächte, AT
    assert "objektbetreuung/zusatzvertrag#1" in v.tickets
    p2 = neu()
    v2 = anfrage(p2, R12, "2026-12-23")                   # 14 Nächte
    assert "objektbetreuung/zusatzvertrag#1" not in v2.tickets


def test_preis_bleibt():
    p = neu()
    v = anfrage(p, R6, "2026-12-04")                      # Direktbuchung: laufender Nachtpreis
    assert f"zentrale_planung/preis/{R6}#1" not in v.tickets
    assert v.tickets[f"gaesteservice/verlaengerung_freigabe/{R6}#1"].soll.betrag_eur == 500
    kredit_freigeben(p, v)
    assert p.kalender.reservierung(R6).nachtpreis == 100
    forderung = v.tickets[f"finanzen/forderung/{R6}#1"]
    assert forderung.status == "erledigt" and forderung.soll.betrag_eur == 100
    buchung = p.finanzbuch.alle()[-1]
    assert buchung.art == "forderung" and buchung.betrag == 100


def test_neue_buchung_rechnet_neu():
    p = neu()
    v = anfrage(p, R6, "2026-12-06")
    assert v.wert("weg") == "vorab_umzug"
    assert ("kalender", M2) in verlaengerung.liest(v, p._kontext())
    p.vorspulen(t("2026-11-28T11:00"))
    p.einliefern(eingang.kalender(t("2026-11-28T11:00"), "buchung", wohnung=M2,
                                  von=date(2026, 12, 4), bis=date(2026, 12, 6), welt=p.welt))
    p.durchrechnen(v, p.uhr.jetzt())                      # KERN-BEDARF `liest`
    assert v.wert("weg") == "teilweise"
    assert f"zentrale_planung/hold/{R7}#1" not in v.tickets
    hold = v.tickets[f"zentrale_planung/hold/{R6}#1"]
    assert hold.soll.detail("bis") == "2026-12-04"
    assert p.kalender.belegung(M4, date(2026, 12, 3), date(2026, 12, 4)) == f"Hold V{v.id}"


def test_absage_wenn_nichts_geht():
    p = neu()
    p.einliefern(eingang.kalender(t("2026-11-28T10:01"), "buchung", wohnung=M2,
                                  von=date(2026, 12, 3), bis=date(2026, 12, 6), welt=p.welt))
    p.einliefern(eingang.kalender(t("2026-11-28T10:02"), "buchung", wohnung=M4,
                                  von=date(2026, 12, 3), bis=date(2026, 12, 4), welt=p.welt))
    v = anfrage(p, R6, "2026-12-06")
    assert v.wert("weg") == "absage"
    assert status(v, f"gaestekommunikation/info/{R6}/verlaengerung_abgesagt#1") == "erledigt"
    assert v.status == "erledigt"


def test_kredit_deckt_nur_vollen_betrag(monkeypatch):
    """Fix-Runde 1 (R37, Review Focus 10): eine Freigabe über weniger als Offen + Verlängerung
    lässt nichts durch; erst eine neue Freigabe über den Rest. Die Außenwelt bekommt hier die
    Aktion `kredit` wie im KERN-BEDARF 1 beschrieben (Posteingang Finanzen)."""
    monkeypatch.setitem(aussenwelt.FESTER_POSTEINGANG, "kredit", ("finanzen", "zurueckgezogen"))
    p = neu()
    v = anfrage(p, R1, "2026-12-08")                      # Kanalbuchung, 480 € offen
    kredit_key = f"gaesteservice/verlaengerung_freigabe/{R1}#1"
    assert kredit_key not in v.tickets                    # Preis noch offen → noch kein Kredit
    p.fakt(v.id, "nachtpreis_eur", "100", bezug=R1, rolle="zentrale_planung")
    kredit = v.tickets[kredit_key]
    assert kredit.status == "wartet_freigabe" and kredit.soll.betrag_eur == 680
    p.freigeben(kredit.id, "Lead", betrag=480)
    assert kredit.freigabe.betrag == 480
    assert f"zentrale_planung/verlaengern/{R1}#1" not in v.tickets
    assert f"finanzen/forderung/{R1}#1" not in v.tickets
    assert p.kalender.reservierung(R1).abreise == date(2026, 12, 6)
    nachtrag = v.tickets[kredit_key + "/nachtrag#1"]
    assert nachtrag.status == "wartet_freigabe" and nachtrag.soll.betrag_eur == 200
    p.freigeben(nachtrag.id, "Lead")
    assert kredit.freigabe.betrag == 680
    assert status(v, f"zentrale_planung/verlaengern/{R1}#1") == "erledigt"
    assert v.tickets[f"finanzen/forderung/{R1}#1"].soll.betrag_eur == 200
    assert p.kalender.reservierung(R1).abreise == date(2026, 12, 8)
