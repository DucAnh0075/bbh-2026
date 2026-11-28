"""Task 10: Abgleich Soll gegen Ist (Spec §3.5, §3.7, §17.6–17.8; R5, R10 neu, R12, R26, R37, R38)."""
from dataclasses import replace
from datetime import date, timedelta

import pytest

from pipeline import abgleich
from pipeline.aussenwelt import Aussenwelt
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import Kalender
from pipeline.lager import Lager
from pipeline.modell import Dringlichkeit, Reservierung, SollTicket, Vorgang
from pipeline.protokoll import Protokoll
from pipeline.uhr import Uhr
from tests.conftest import t

JETZT = t("2026-12-03T09:00")
SCHWELLE = 300.0
BERUHIGUNG = 15

AUFTRAG = "handwerker/auftrag#1"
OBLIGO = "finanzen/obligo#1"
TEILKAUF = "handwerker/teilkauf/Mischbatterie#1"
AUSGABE = "finanzen/ausgabe/Mischbatterie#1"
RUECKGABE = "handwerker/rueckgabe/Mischbatterie#1"
GUTSCHRIFT = "finanzen/gutschrift/Mischbatterie#1"

auftrag = SollTicket(AUFTRAG, "handwerker", "auftrag", "Dusche reparieren", betrag_eur=180,
                     frist=t("2026-12-03T18:00"))
obligo = SollTicket(OBLIGO, "finanzen", "buchung", "Obligo Handwerker", eltern=AUFTRAG,
                    betrag_eur=180, details=(("buchungsart", "obligo"),))
teilkauf = SollTicket(TEILKAUF, "handwerker", "teilkauf", "Mischbatterie kaufen", eltern=AUFTRAG,
                      betrag_eur=95, teuer=True, details=(("teil", "Mischbatterie"),))
ausgabe = SollTicket(AUSGABE, "finanzen", "buchung", "Ausgabe Mischbatterie", eltern=TEILKAUF,
                     betrag_eur=95, details=(("buchungsart", "ausgabe"),))
rueckgabe = SollTicket(RUECKGABE, "handwerker", "rueckgabe", "Mischbatterie zurückgeben",
                       eltern=TEILKAUF, details=(("teil", "Mischbatterie"),))
gutschrift = SollTicket(GUTSCHRIFT, "finanzen", "buchung", "Gutschrift Mischbatterie",
                        eltern=RUECKGABE, startet="nach_erledigung", betrag_eur=-95,
                        details=(("buchungsart", "gutschrift"), ("bezug_ticket", AUSGABE)))


def vorgang(reparatur: str = "dringend") -> Vorgang:
    v = Vorgang(id=1, fallart="defekt", symptom="dusche_defekt", wohnung_ids=["A"],
                haus_id="H", eroeffnet_um=JETZT)
    v.dringlichkeit = Dringlichkeit(reparatur=reparatur, gast="normal", grund="", gast_da=True,
                                    reservierung_id=None, ausweich_id=None,
                                    umzug_anbieten=False, geprueft=[])
    return v


class Welt:
    """Alles, was ein Abgleich braucht, an einem Ort."""

    def __init__(self, reparatur: str = "dringend", kalender: Kalender | None = None):
        self.uhr = Uhr(JETZT)
        self.protokoll = Protokoll(self.uhr)
        self.aw = Aussenwelt(kalender or Kalender([]), Finanzbuch(), Lager({"Mischbatterie": 2}))
        self.v = vorgang(reparatur)

    @property
    def fb(self) -> Finanzbuch:
        return self.aw.finanzbuch

    def ab(self, soll, erledigt=()):
        return abgleich.abgleichen(self.v, list(soll), set(erledigt), self.aw, self.protokoll,
                                   self.uhr.jetzt(), SCHWELLE, BERUHIGUNG,
                                   lambda art: "objektbetreuung")

    def status(self, schluessel: str) -> str:
        return self.v.tickets[schluessel].status

    def weiter(self, minuten: int) -> None:
        self.uhr.stellen(self.uhr.jetzt() + timedelta(minutes=minuten))

    def opts(self):
        return {"schwelle": SCHWELLE, "beruhigung_min": BERUHIGUNG,
                "freigeber": lambda art: "objektbetreuung"}


@pytest.fixture
def w() -> Welt:
    return Welt()


def test_neu_mit_kind(w):
    assert w.ab([auftrag, obligo]) == ["NEU", "BUCHUNG"]
    assert w.status(AUFTRAG) == "ausgefuehrt" and w.status(OBLIGO) == "ausgefuehrt"
    assert w.fb.zugesagt(1) == 180
    tk = w.v.tickets[AUFTRAG]
    assert tk.id == "V1/" + AUFTRAG and tk.ausgefuehrt_um == JETZT
    # R12: Beleg am Ticket und in der Außenwelt gleich
    assert tk.beleg == w.aw.belege[tk.id] == "PE-1"
    assert w.v.tickets[OBLIGO].beleg == w.aw.belege["V1/" + OBLIGO]
    # letzte Zeile zeigt auf die geschriebene Protokollzeile
    assert w.v.tickets[OBLIGO].letzte_zeile == 2 and w.v.tickets[OBLIGO].letzte_art == "BUCHUNG"
    assert [z.vorgang_id for z in w.protokoll.zeilen] == [1, 1]


def test_idempotent(w):
    w.ab([auftrag, obligo])
    assert w.ab([auftrag, obligo]) == []
    assert len(w.fb.alle()) == 1


def test_baum_von_unten(w):
    w.ab([auftrag, obligo, teilkauf, ausgabe])
    assert w.fb.gebucht(1) == 95
    vorher = len(w.protokoll.zeilen)
    assert w.ab([]) == ["GEGENZUG"] * 4
    reihe = [z.text.split(":")[0] for z in w.protokoll.zeilen[vorher:]]
    assert reihe[0] == "V1/" + AUSGABE
    assert set(reihe[1:3]) == {"V1/" + TEILKAUF, "V1/" + OBLIGO}
    assert reihe[3] == "V1/" + AUFTRAG
    assert all(w.status(k) == "zurueckgezogen" for k in (AUFTRAG, OBLIGO, TEILKAUF, AUSGABE))
    assert w.fb.zugesagt(1) == 0 and w.fb.gebucht(1) == 0
    buchungen = w.fb.alle()
    assert len(buchungen) == 4 and sum(b.art == "storno" for b in buchungen) == 2
    assert w.fb.ohne_original() == []


def test_endgueltiges_kind_wird_mit_eltern_zurueckgenommen(w):
    """R51: Eltern-Ticket zurückgezogen → erledigte Buchung darunter wird storniert."""
    obligo_fest = replace(obligo, endgueltig=True)
    w.ab([auftrag, obligo_fest])
    assert w.status(OBLIGO) == "erledigt" and w.fb.zugesagt(1) == 180
    original = w.v.tickets[OBLIGO].beleg
    assert w.ab([]) == ["GEGENZUG", "GEGENZUG"]
    assert w.status(AUFTRAG) == "zurueckgezogen" and w.status(OBLIGO) == "zurueckgezogen"
    assert w.fb.zugesagt(1) == 0
    storno = [b for b in w.fb.alle() if b.art == "storno"]
    assert len(storno) == 1 and storno[0].bezug == original
    assert w.ab([]) == []


def test_baum_von_unten_endgueltig(w):
    """Wie test_baum_von_unten, aber Buchungen endgültig, wie Task 9 sie ausgibt."""
    o, a = replace(obligo, endgueltig=True), replace(ausgabe, endgueltig=True)
    w.ab([auftrag, o, teilkauf, a])
    assert w.status(OBLIGO) == "erledigt" and w.status(AUSGABE) == "erledigt"
    assert w.ab([]) == ["GEGENZUG"] * 4
    assert all(w.status(k) == "zurueckgezogen" for k in (AUFTRAG, OBLIGO, TEILKAUF, AUSGABE))
    assert w.fb.zugesagt(1) == 0 and w.fb.gebucht(1) == 0
    buchungen = w.fb.alle()
    assert len(buchungen) == 4 and sum(b.art == "storno" for b in buchungen) == 2
    assert w.fb.ohne_original() == []
    # Kind erst nach dem Eltern-Ticket
    reihe = [z.text.split(":")[0] for z in w.protokoll.zeilen[-4:]]
    assert reihe.index("V1/" + AUSGABE) == reihe.index("V1/" + TEILKAUF) + 1
    assert reihe.index("V1/" + OBLIGO) == reihe.index("V1/" + AUFTRAG) + 1


def test_endgueltiges_kind_bleibt_wenn_eltern_rueckbau_scheitert(w):
    obligo_fest = replace(obligo, endgueltig=True)
    w.ab([auftrag, obligo_fest])
    w.aw.merken("V1/" + AUFTRAG, "vor_ort")
    assert w.ab([]) == ["BLOCKER"]
    assert w.status(OBLIGO) == "erledigt" and w.fb.zugesagt(1) == 180


def test_nachricht_wird_nie_zurueckgenommen(w):
    info = SollTicket("gaestekommunikation/nachricht/info#1", "gaestekommunikation",
                      "nachricht", "Gast informieren", eltern=AUFTRAG, endgueltig=True,
                      details=(("res", "R"), ("text", "Hallo")))
    w.ab([auftrag, info])
    assert w.ab([]) == ["GEGENZUG"]
    assert w.status(info.schluessel) == "erledigt"


def test_beruhigung_verhindert_kauf():
    w = Welt("hoch")
    assert w.ab([auftrag, obligo, teilkauf, ausgabe]) == ["NEU", "BUCHUNG", "WARTET"]
    tk = w.v.tickets[TEILKAUF]
    assert tk.status == "wartet_beruhigung" and tk.wartet_bis == JETZT + timedelta(minutes=15)
    assert w.status(AUSGABE) == "offen"
    assert w.ab([auftrag, obligo]) == ["ZURÜCK", "ZURÜCK"]
    assert w.status(TEILKAUF) == "zurueckgezogen" and w.status(AUSGABE) == "zurueckgezogen"
    assert w.fb.gebucht(1) == 0
    assert not any(b.ticket_id == "V1/" + AUSGABE for b in w.fb.alle())
    assert not any(e["ticket"] == "V1/" + TEILKAUF
                   for e in w.aw.posteingang.get("handwerker", []))


def test_beruhigung_laeuft_ab():
    w = Welt("hoch")
    w.ab([auftrag, obligo, teilkauf, ausgabe])
    w.weiter(14)
    assert abgleich.beruhigung_pruefen(w.v, w.aw, w.protokoll, w.uhr.jetzt(), **w.opts()) == []
    w.weiter(1)
    arten = abgleich.beruhigung_pruefen(w.v, w.aw, w.protokoll, w.uhr.jetzt(), **w.opts())
    assert arten == ["NEU", "BUCHUNG"]
    assert w.status(TEILKAUF) == "ausgefuehrt" and w.status(AUSGABE) == "ausgefuehrt"
    assert w.fb.gebucht(1) == 95
    assert w.ab([auftrag, obligo, teilkauf, ausgabe]) == []


def test_dringend_ohne_beruhigung(w):
    assert w.ab([auftrag, obligo, teilkauf, ausgabe]) == ["NEU", "BUCHUNG", "NEU", "BUCHUNG"]
    assert w.status(TEILKAUF) == "ausgefuehrt" and w.v.tickets[TEILKAUF].wartet_bis is None
    assert w.fb.gebucht(1) == 95


def test_freigabe(w):
    teuer = replace(auftrag, betrag_eur=300)
    assert w.ab([teuer, obligo]) == ["FREIGABE"]
    tk = w.v.tickets[AUFTRAG]
    assert tk.status == "wartet_freigabe" and tk.freigabe_bei == "objektbetreuung"
    assert w.status(OBLIGO) == "offen"
    assert w.ab([teuer, obligo]) == []
    arten = abgleich.freigeben(w.v, AUFTRAG, w.aw, w.protokoll, w.uhr.jetzt(), **w.opts())
    assert arten == ["NEU", "BUCHUNG"]
    assert w.status(AUFTRAG) == "ausgefuehrt" and w.status(OBLIGO) == "ausgefuehrt"
    f = tk.freigabe
    assert f.ticket_id == tk.id and f.betrag == 300 and f.umfang == "Dusche reparieren"
    assert f.soll_hash == abgleich.soll_hash(teuer)
    # derselbe Klick zweimal: nichts Doppeltes
    assert abgleich.freigeben(w.v, AUFTRAG, w.aw, w.protokoll, w.uhr.jetzt(), **w.opts()) == []
    assert len(w.aw.posteingang["handwerker"]) == 1


def test_ablehnen(w):
    w.ab([replace(auftrag, betrag_eur=300), obligo])
    assert abgleich.ablehnen(w.v, AUFTRAG, "zu teuer", w.protokoll) == ["BLOCKER"]
    assert w.status(AUFTRAG) == "blockiert" and w.status(OBLIGO) == "offen"
    assert "zu teuer" in w.protokoll.zeilen[-1].text
    assert w.aw.posteingang == {}


def test_geaendert_eigener_teil_bleibt(w):
    w.ab([auftrag])
    tk = w.v.tickets[AUFTRAG]
    tk.notizen.append("Schlüssel beim Nachbarn")
    tk.arbeitsstand = "Termin vereinbart"
    neu = replace(auftrag, frist=t("2026-12-03T09:55"))
    assert w.ab([neu]) == ["GEÄNDERT"]
    assert "Frist 18:00 → 09:55" in w.protokoll.zeilen[-1].text
    assert tk.soll == neu and tk.status == "ausgefuehrt"
    assert tk.notizen == ["Schlüssel beim Nachbarn"] and tk.arbeitsstand == "Termin vereinbart"
    assert tk.letzte_art == "GEÄNDERT" and tk.letzte_zeile == len(w.protokoll.zeilen)
    assert [e["art"] for e in w.aw.posteingang["handwerker"]] == ["auftrag", "aenderung"]
    assert w.ab([neu]) == []


def test_geaenderte_buchung_bekommt_neuen_beleg(w):
    w.ab([auftrag, obligo])
    alt_beleg = w.v.tickets[OBLIGO].beleg
    assert w.ab([auftrag, replace(obligo, betrag_eur=200)]) == ["GEÄNDERT"]
    tk = w.v.tickets[OBLIGO]
    assert tk.beleg != alt_beleg and tk.beleg == w.aw.belege[tk.id]
    assert w.fb.zugesagt(1) == 200


def test_erledigt_ist_endgueltig(w):
    obligo_fest = replace(obligo, endgueltig=True)
    w.ab([auftrag, obligo_fest, teilkauf])
    assert w.status(OBLIGO) == "erledigt"            # endgültig: Buchung ist der Nachweis
    assert w.ab([auftrag, obligo_fest, teilkauf], erledigt={AUFTRAG}) == ["ERLEDIGT"]
    assert w.status(AUFTRAG) == "erledigt"
    assert w.status(TEILKAUF) == "ausgefuehrt"        # R10: kein Ticket erledigt ein anderes
    # erledigte Tickets fallen aus dem Soll: nichts passiert
    assert w.ab([teilkauf]) == []
    assert w.status(AUFTRAG) == "erledigt" and w.status(OBLIGO) == "erledigt"
    assert not any(b.art == "storno" for b in w.fb.alle())
    assert w.fb.zugesagt(1) == 180


def test_nach_erledigung(w):
    soll = [auftrag, obligo, teilkauf, ausgabe, rueckgabe, gutschrift]
    w.ab(soll)
    assert w.status(RUECKGABE) == "ausgefuehrt"
    assert w.status(GUTSCHRIFT) == "offen"
    assert w.fb.gebucht(1) == 95
    assert w.ab(soll, erledigt={RUECKGABE}) == ["ERLEDIGT", "BUCHUNG"]
    assert w.status(RUECKGABE) == "erledigt" and w.status(GUTSCHRIFT) == "ausgefuehrt"
    assert w.fb.gebucht(1) == 0
    assert w.fb.ohne_original() == []


def test_endgueltig(w):
    nachricht = SollTicket("gaestekommunikation/nachricht/info#1", "gaestekommunikation",
                           "nachricht", "Gast informieren", endgueltig=True,
                           details=(("res", "R"), ("text", "Hallo")))
    assert w.ab([nachricht]) == ["NACHRICHT"]
    assert w.status(nachricht.schluessel) == "erledigt"
    assert len(w.aw.gast_nachrichten["R"]) == 1
    assert w.ab([]) == []
    assert w.status(nachricht.schluessel) == "erledigt"


def test_lagerentnahme_heisst_lager(w):
    entnahme = SollTicket("lager/entnahme/Mischbatterie#1", "lager", "lagerentnahme",
                          "Mischbatterie ausgeben", details=(("teil", "Mischbatterie"),))
    assert w.ab([entnahme]) == ["LAGER"]
    assert w.aw.lager.bestand("Mischbatterie") == 1
    assert w.ab([]) == ["GEGENZUG"]
    assert w.aw.lager.bestand("Mischbatterie") == 2


def test_blocker_wenn_gegenzug_nicht_geht(w):
    w.ab([auftrag])
    w.aw.merken("V1/" + AUFTRAG, "vor_ort")
    assert w.ab([]) == ["BLOCKER"]
    tk = w.v.tickets[AUFTRAG]
    assert tk.status == "ausgefuehrt" and tk.rueckbau == "gescheitert"
    assert tk.letzte_art == "BLOCKER"
    # R38: späterer Abgleich überspringt das Ticket, keine zweite BLOCKER-Zeile
    assert w.ab([]) == []
    assert tk.status == "ausgefuehrt" and tk.rueckbau == "gescheitert"
    assert sum(z.art == "BLOCKER" for z in w.protokoll.zeilen) == 1
    # erst der Fakt rueckbau_geklaert zieht es zurück
    w.v.stand[("rueckbau_geklaert", AUFTRAG)] = "ja"
    assert w.ab([]) == ["ZURÜCK"]
    assert tk.status == "zurueckgezogen"
    assert len(w.aw.posteingang["handwerker"]) == 1   # kein Gegenzug-Eintrag


def test_neue_runde_neue_tickets(w):
    w.ab([auftrag], erledigt=set())
    w.ab([auftrag], erledigt={AUFTRAG})
    assert w.status(AUFTRAG) == "erledigt"
    auftrag2 = replace(auftrag, schluessel="handwerker/auftrag#2")
    assert w.ab([auftrag2]) == ["NEU"]
    assert w.status("handwerker/auftrag#2") == "ausgefuehrt"
    assert w.status(AUFTRAG) == "erledigt"
    assert w.v.tickets["handwerker/auftrag#2"].id == "V1/handwerker/auftrag#2"


def test_zurueckgezogen_wird_wiederverwendet(w):
    w.ab([auftrag])
    w.v.tickets[AUFTRAG].notizen.append("Notiz")
    w.ab([])
    assert w.status(AUFTRAG) == "zurueckgezogen"
    assert w.ab([auftrag]) == ["NEU"]
    tk = w.v.tickets[AUFTRAG]
    assert tk.status == "ausgefuehrt" and tk.notizen == ["Notiz"] and tk.rueckbau == "keiner"


def test_umbuchung_abgelehnt_wird_blockiert():
    r = Reservierung(id="R", wohnung_id="A", anreise=date(2026, 12, 1),
                     abreise=date(2026, 12, 6), gast_name="Test", sprache="de", erwachsene=1,
                     kinder=0, babys=0, haustiere=0, notizen="", aktiv=True)
    kalender = Kalender([r])
    kalender.hold("B", date(2026, 12, 1), date(2026, 12, 6), vorgang_id=2)
    w = Welt(kalender=kalender)
    umbuchung = SollTicket("zentrale_planung/umbuchung/R#1", "zentrale_planung", "umbuchung",
                           "Gast nach B umbuchen", endgueltig=True,
                           details=(("res", "R"), ("nach", "B")))
    assert w.ab([umbuchung]) == ["BLOCKER"]
    assert w.status(umbuchung.schluessel) == "blockiert"
    assert "Hold V2" in w.protokoll.zeilen[-1].text
    assert kalender.reservierung("R").wohnung_id == "A"
    assert w.ab([umbuchung]) == []
    assert w.ab([]) == ["ZURÜCK"]


def test_mehrkosten_brauchen_neue_freigabe(w):
    a300 = replace(auftrag, betrag_eur=300)
    o300 = replace(obligo, betrag_eur=300)
    w.ab([a300, o300])
    abgleich.freigeben(w.v, AUFTRAG, w.aw, w.protokoll, w.uhr.jetzt(), **w.opts())
    assert w.status(AUFTRAG) == "ausgefuehrt" and w.fb.zugesagt(1) == 300
    a450 = replace(auftrag, betrag_eur=450)
    o450 = replace(obligo, betrag_eur=450)
    assert w.ab([a450, o450]) == ["FREIGABE"]
    nachtrag = AUFTRAG + "/nachtrag#1"
    n = w.v.tickets[nachtrag]
    assert n.status == "wartet_freigabe" and n.soll.betrag_eur == 150
    assert n.soll.aktion == "auftrag" and n.soll.eltern == AUFTRAG
    assert n.freigabe_bei == "objektbetreuung"
    assert w.status(AUFTRAG) == "ausgefuehrt"
    assert w.fb.zugesagt(1) == 300                   # Mehrkosten erreichen die Außenwelt nicht
    assert [e["art"] for e in w.aw.posteingang["handwerker"]] == ["auftrag"]
    assert w.ab([a450, o450]) == []                  # Nachtrag bleibt stehen, nichts doppelt
    arten = abgleich.freigeben(w.v, nachtrag, w.aw, w.protokoll, w.uhr.jetzt(), **w.opts())
    assert arten == ["ERLEDIGT", "GEÄNDERT"]
    assert n.status == "erledigt"
    assert [e["art"] for e in w.aw.posteingang["handwerker"]] == ["auftrag", "aenderung"]
    assert w.v.tickets[AUFTRAG].freigabe.betrag == 450
    # danach darf auch das Obligo nachziehen
    assert w.ab([a450, o450]) == ["GEÄNDERT"]
    assert w.fb.zugesagt(1) == 450
    assert w.ab([a450, o450]) == []


def test_mehrkosten_vor_ausfuehrung_zurueck_zur_freigabe():
    w = Welt("hoch")
    teil = replace(teilkauf, betrag_eur=250)
    w.ab([auftrag, teil])
    assert w.status(TEILKAUF) == "wartet_beruhigung"
    assert w.ab([auftrag, replace(teil, betrag_eur=320)]) == ["FREIGABE"]
    tk = w.v.tickets[TEILKAUF]
    assert tk.status == "wartet_freigabe" and tk.wartet_bis is None
    assert tk.freigabe_bei == "objektbetreuung"
