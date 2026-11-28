"""Task 23: Bücher Fassung 4 – Tresor, Reinigungsplan, Codes, Wissen, Automatik (Spec §7, §17.9, §21, V10).

Die Daten stehen als einfache Listen und Wörterbücher hier (Form wie V7, Task 22),
damit die Bücher ohne die neue Welt prüfbar sind. Alles erfunden.
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from pipeline import geheim
from pipeline.automatik import Automatik
from pipeline.aussenwelt import Aussenwelt
from pipeline.finanzbuch import Finanzbuch
from pipeline.geheim import Tresor, schutz, token
from pipeline.kalender import Kalender
from pipeline.lager import Lager
from pipeline.modell import AbteilungsTicket, Reservierung, Ressource, SollTicket
from pipeline.protokoll import zahlenschutz
from pipeline.reinigungsplan import Reinigungsplan
from pipeline.wissen import Wissen
from pipeline.zugangscodes import Zugangscodes
from tests.conftest import M2, N1, N2, R1, R3, R8, R9, t

R15 = "rsv-mini00000015"
R18 = "rsv-mini00000018"
R19 = "rsv-mini00000019"
R20 = "rsv-mini00000020"
SN1 = "sml-mini00000n1"
SN2 = "sml-mini00000n2"
K1 = "kne-mini00000001"
HAUS_N = "8002.8103.8203"
JETZT = t("2026-11-28T10:00")


def res(id, wohnung, anreise, abreise, **mehr) -> Reservierung:
    return Reservierung(id=id, wohnung_id=wohnung, anreise=anreise, abreise=abreise,
                        gast_name="Test", sprache="de", erwachsene=1, kinder=0, babys=0,
                        haustiere=0, notizen="", aktiv=True, **mehr)


def reservierungen() -> list[Reservierung]:
    return [
        res(R1, "unt-mini00000001", date(2026, 11, 27), date(2026, 11, 30)),
        res(R3, M2, date(2026, 11, 28), date(2026, 12, 1), abreise_zeit="10:00"),
        res(R8, N1, date(2026, 11, 28), date(2026, 12, 1)),
        res(R9, N2, date(2026, 11, 26), date(2026, 11, 29)),
        res(R15, N2, date(2026, 12, 2), date(2026, 12, 5)),
        res(R18, M2, date(2026, 12, 1), date(2026, 12, 4)),
        res(R19, N1, date(2026, 12, 1), date(2026, 12, 3)),
    ]


AUFTRAEGE = [
    {"id": "J1", "wohnung": M2, "res": None, "art": "housekeeping", "name": "Abreise M2",
     "status": "finished", "geplant": "2026-11-21T11:00:00+01:00",
     "fertig": "2026-11-21T14:00:00+01:00", "wer": "Putzteam Süd", "notiz": ""},
    {"id": "J2", "wohnung": M2, "res": None, "art": "housekeeping", "name": "Abreise M2",
     "status": "finished", "geplant": "2026-11-24T11:00:00+01:00",
     "fertig": "2026-11-24T14:00:00+01:00", "wer": "Putzteam Süd", "notiz": ""},
    {"id": "J3", "wohnung": M2, "res": R20, "art": "housekeeping", "name": "Abreise M2",
     "status": "finished", "geplant": "2026-11-28T11:00:00+01:00",
     "fertig": "2026-11-28T11:50:00+01:00", "wer": "Putzteam Süd", "notiz": ""},
    {"id": "J4", "wohnung": M2, "res": R3, "art": "housekeeping", "name": "Abreise M2",
     "status": "not_started", "geplant": "2026-12-01T11:00:00+01:00",
     "fertig": None, "wer": "Putzteam Süd", "notiz": ""},
    {"id": "J5", "wohnung": N1, "res": None, "art": "housekeeping", "name": "Abreise N1",
     "status": "finished", "geplant": "2026-11-20T11:30:00+01:00",
     "fertig": "2026-11-20T15:00:00+01:00", "wer": "Putzteam Nord", "notiz": ""},
    {"id": "J6", "wohnung": N1, "res": None, "art": "housekeeping", "name": "Abreise N1",
     "status": "finished", "geplant": "2026-11-25T11:30:00+01:00",
     "fertig": "2026-11-25T15:00:00+01:00", "wer": "Putzteam Nord", "notiz": ""},
    {"id": "J7", "wohnung": N1, "res": R8, "art": "housekeeping", "name": "Abreise N1",
     "status": "not_started", "geplant": "2026-12-01T11:30:00+01:00",
     "fertig": None, "wer": "Putzteam Nord", "notiz": ""},
    {"id": "J8", "wohnung": N2, "res": R9, "art": "housekeeping", "name": "Abreise N2",
     "status": "not_started", "geplant": "2026-11-29T10:00:00+01:00",
     "fertig": None, "wer": "Ida Wisch", "notiz": ""},
    {"id": "J9", "wohnung": "unt-mini00000007", "res": None, "art": "housekeeping",
     "name": "Zwischenreinigung", "status": "finished", "geplant": "2026-11-18T11:00:00+01:00",
     "fertig": "2026-11-18T19:00:00+01:00", "wer": "Ida Wisch", "notiz": ""},
    {"id": "J10", "wohnung": "unt-mini00000001", "res": None, "art": "maintenance",
     "name": "Waschmaschine reparieren", "status": "not_started", "geplant": None,
     "fertig": None, "wer": "", "notiz": "wenn Teil da"},
]

CODES = [
    {"schloss": SN1, "res": R8, "von": "2026-11-28T15:00:00+01:00",
     "bis": "2026-12-01T11:00:00+01:00"},
    {"schloss": SN1, "res": R19, "von": "2026-12-01T15:00:00+01:00",
     "bis": "2026-12-03T11:00:00+01:00"},
]
GEHEIMNISSE = {
    f"code:{SN1}:{R8}": "424242",
    f"code:{SN1}:{R19}": "434343",
    f"haus:{HAUS_N}:2026-11-01": "5555",
}
SCHLOESSER = {N1: SN1, N2: SN2}

WISSEN = [
    {"id": K1, "titel": "Ersatzschlüssel", "text": "Box im Fahrradraum, Code 2222.",
     "links": [], "revision": "2026-10-02", "ki_erlaubt": True, "tags": []},
]


def welt_attrappe():
    w = {i: SimpleNamespace(id=i, name=f"Wohnung {i[-1]}", haus=HAUS_N) for i in (N1, N2)}
    w[M2] = SimpleNamespace(id=M2, name="Wohnung 2", haus="8001.8101.8201")
    return SimpleNamespace(wohnungen=w)


def ticket(schluessel: str, aktion: str, ergebnis: str = "Ergebnis", vorgang: int = 1,
           betrag: float | None = None, **details: str) -> AbteilungsTicket:
    soll = SollTicket(schluessel=schluessel, abteilung=schluessel.split("/")[0], aktion=aktion,
                      ergebnis=ergebnis, betrag_eur=betrag, details=tuple(details.items()))
    return AbteilungsTicket(f"V{vorgang}/{schluessel}", vorgang, soll)


@pytest.fixture
def tresor() -> Tresor:
    return Tresor(dict(GEHEIMNISSE))


@pytest.fixture
def kalender() -> Kalender:
    return Kalender(reservierungen())


@pytest.fixture
def aw(kalender, tresor) -> Aussenwelt:
    return Aussenwelt(
        kalender, Finanzbuch(), Lager({"Mischbatterie": 2}), tresor=tresor,
        reinigungsplan=Reinigungsplan(AUFTRAEGE),
        zugangscodes=Zugangscodes(CODES, tresor, schloesser=SCHLOESSER),
        automatik=Automatik(None, kalender), wissen=Wissen(WISSEN),
    )


# --- Tresor und Schutz (Spec §21) -----------------------------------------


def test_token_stabil():
    assert token("3141") == token("3141") != token("2718")
    assert token("3141").startswith("[geheim:") and len(token("3141")) == len("[geheim:abcd]")


def test_schutz():
    assert schutz("Code 9876# geht").startswith("Code [geheim:")
    assert "9876" not in schutz("Code 9876# geht")
    assert schutz("3 Handtücher, 13:00 Uhr, rsv-mini00000001") == "3 Handtücher, 13:00 Uhr, rsv-mini00000001"
    # Bekannte Werte (auch kurze oder mit Buchstaben) und Idempotenz
    assert schutz("WLAN Sommer21", werte=["Sommer21"]) == f"WLAN {token('Sommer21')}"
    einmal = schutz("Code 1234")
    assert schutz(einmal) == einmal
    # Zahlenschutz im Protokoll läuft jetzt über `schutz`
    assert zahlenschutz("Code 9876 geht") == schutz("Code 9876 geht")


def test_tresor_schuetzt_abgelegte_werte(tresor):
    tresor.ablegen("wlan:x", "Wolke7Blau")
    assert tresor.hat("wlan:x") and not tresor.hat("wlan:y")
    assert "Wolke7Blau" not in geheim.schutz("Passwort Wolke7Blau")
    assert "Wolke7Blau" not in zahlenschutz("Passwort Wolke7Blau")


def test_einsetzen_nur_beim_senden(aw, tresor):
    tresor.ablegen(f"ersatz:{N1}", "2222")
    beleg = aw.senden(R1, f"Code {{geheim:ersatz:{N1}}}", {})
    gespeichert = aw.gast_nachrichten[R1][-1]
    assert gespeichert["text"] == f"Code {{geheim:ersatz:{N1}}}" and gespeichert["stand"] == {}
    assert aw.eingesetzt == 1 and beleg.startswith("N-")
    assert "2222" not in str(aw.gast_nachrichten)
    assert tresor.einsetzen(f"Code {{geheim:ersatz:{N1}}}") == "Code 2222"


def test_gueltig_nach_zeit(tresor):
    praefix = f"haus:{HAUS_N}"
    assert tresor.gueltig(praefix, t("2026-12-02T15:00")) == f"{praefix}:2026-11-01"
    assert tresor.gueltig("haus:gibtsnicht", t("2026-12-02T15:00")) is None


# --- Reinigungsplan ---------------------------------------------------------


def test_dauer_median():
    plan = Reinigungsplan(AUFTRAEGE)
    assert plan.dauer_median(M2) == timedelta(hours=3)
    assert plan.dauer_median(N1) == timedelta(hours=3, minutes=30)
    assert plan.dauer_median("unt-mini00000007") is None   # nur Zwischenreinigung
    assert plan.dauer_median("gibtsnicht") is None


def test_verschieben_und_zurueck():
    plan = Reinigungsplan(AUFTRAEGE)
    job = plan.job_fuer_abreise(R8)
    assert job == "J7"
    alt = plan.verschieben(job, t("2026-12-02T11:30"))
    assert alt == t("2026-12-01T11:30")
    assert plan.jobs_am(N1, date(2026, 12, 1)) == []
    assert [j["id"] for j in plan.jobs_am(N1, date(2026, 12, 2))] == ["J7"]
    plan.verschieben(job, alt)
    assert [j["id"] for j in plan.jobs_am(N1, date(2026, 12, 1))] == ["J7"]
    plan.streichen(job)
    assert plan.jobs_am(N1, date(2026, 12, 1)) == [] and plan.job_fuer_abreise(R8) is None
    plan.wiederherstellen(job)
    assert plan.job_fuer_abreise(R8) == "J7"
    neu = plan.anlegen(N1, t("2026-12-03T11:30"), R19, "Putzteam Nord")
    assert plan.job_fuer_abreise(R19) == neu
    assert [j["id"] for j in plan.jobs_von("Putzteam Nord", date(2026, 12, 3))] == [neu]
    plan.fertig_melden(neu, t("2026-12-03T14:00"))
    assert plan.job(neu)["status"] == "finished"


def test_reinigungsplan_aus_welt():
    assert Reinigungsplan.aus_welt(SimpleNamespace()).jobs_am(N1, date(2026, 12, 1)) == []
    plan = Reinigungsplan.aus_welt(SimpleNamespace(auftraege=AUFTRAEGE))
    assert plan.job_fuer_abreise(R8) == "J7"


# --- Zugangscodes -------------------------------------------------------------


def test_codes_verlaengern(tresor):
    codes = Zugangscodes(CODES, tresor, schloesser=SCHLOESSER)
    alt = codes.verlaengern(R8, t("2026-12-02T11:00"))
    assert alt == t("2026-12-01T11:00")
    assert codes.fuer(R8)[0]["bis"] == t("2026-12-02T11:00")
    assert codes.ab(R19, t("2026-12-01T12:00")) == t("2026-12-01T15:00")
    assert codes.fuer(R19)[0]["von"] == t("2026-12-01T12:00")


def test_codes_umziehen(tresor):
    codes = Zugangscodes(CODES, tresor, schloesser=SCHLOESSER)
    assert codes.umziehen(R19, N2) == N1
    eintrag = codes.fuer(R19)[0]
    assert eintrag["schloss"] == SN2 and eintrag["wohnung"] == N2
    assert tresor.hat(f"code:{SN2}:{R19}") and not tresor.hat(f"code:{SN1}:{R19}")
    assert codes.umziehen(R19, N1) == N2
    assert tresor.hat(f"code:{SN1}:{R19}")


def test_codes_aus_welt():
    welt = SimpleNamespace(schloesser={SN1: {"id": SN1, "wohnung": N1, "accessCodes": [
        {"smartLockResourceId": SN1, "reservationResourceId": R8,
         "validFrom": "2026-11-28T15:00:00+01:00", "validUntil": "2026-12-01T11:00:00+01:00"}]}})
    codes = Zugangscodes.aus_welt(welt, Tresor({}))
    assert codes.fuer(R8)[0]["bis"] == t("2026-12-01T11:00")
    assert Zugangscodes.aus_welt(SimpleNamespace(), Tresor({})).fuer(R8) == []


# --- Wissen -------------------------------------------------------------------


def test_wissen_sperren_und_revision():
    w = Wissen(WISSEN)
    assert w.aktuell(K1)["gesperrt"] is False
    w.sperren(K1)
    assert w.aktuell(K1)["gesperrt"] is True
    w.entsperren(K1)
    assert w.aktuell(K1)["gesperrt"] is False
    nr = w.revision(K1, "Box im Fahrradraum, Code geändert.", "Mail Hausverwaltung", JETZT)
    assert nr == 2 and w.aktuell(K1)["text"] == "Box im Fahrradraum, Code geändert."
    assert WISSEN[0]["text"] == "Box im Fahrradraum, Code 2222."   # Eingabe unverändert
    assert Wissen.aus_welt(SimpleNamespace()).eintraege() == []


# --- Automatik ----------------------------------------------------------------


def test_automatik_termine(kalender):
    a = Automatik(None, kalender)
    termine = a.termine(t("2026-11-28T00:00"), t("2026-12-03T23:59"))
    assert (t("2026-11-29T10:00"), R19) in termine
    assert (t("2026-11-30T10:00"), R15) in termine
    assert termine == sorted(termine)
    a.aussetzen(R19)
    assert a.ist_ausgesetzt(R19)
    assert (t("2026-11-29T10:00"), R19) not in a.termine(t("2026-11-28T00:00"), t("2026-12-03T23:59"))
    a.fortsetzen(R19)
    assert not a.ist_ausgesetzt(R19)


def test_guide_mit_gueltigem_code(kalender, tresor):
    praefix = f"haus:{HAUS_N}"
    tresor.ablegen(f"wlan:{N2}", "Wolke7Blau")
    a = Automatik(welt_attrappe(), kalender)
    assert f"{{geheim:{praefix}:2026-11-01}}" in a.guide(R15, tresor)
    tresor.ablegen(f"{praefix}:2026-12-01T00:00", "7777#")
    assert tresor.gueltig(praefix, t("2026-12-02T15:00")) == f"{praefix}:2026-12-01T00:00"
    assert tresor.gueltig(praefix, t("2026-11-30T15:00")) == f"{praefix}:2026-11-01"
    text = a.guide(R15, tresor)
    assert f"{{geheim:{praefix}:2026-12-01T00:00}}" in text
    assert f"{{geheim:wlan:{N2}}}" in text
    assert "7777" not in text and "5555" not in text and "Wolke7Blau" not in text
    # Code der Buchung (Wohnung, in der sie jetzt gebucht ist)
    assert f"{{geheim:code:{SN1}:{R19}}}" in a.guide(R19, tresor)


# --- Kalender ---------------------------------------------------------------


def test_kalender_verlaengern(kalender):
    assert kalender.verlaengern(R8, date(2026, 12, 2)) == date(2026, 12, 1)
    assert kalender.reservierung(R8).abreise == date(2026, 12, 2)
    with pytest.raises(ValueError):
        kalender.verlaengern(R8, date(2026, 11, 30))


# --- Außenwelt: V10 und Ressourcen -----------------------------------------------


def test_ressource_bei_hold(aw):
    tk = ticket(f"zentrale_planung/hold/{N2}#1", "hold", wohnung=N2, von="2026-12-06", bis="2026-12-08")
    aw.ausfuehren(tk, JETZT)
    assert aw.ressourcen[-1].art == "hold" and aw.ressourcen[-1].id == N2
    assert isinstance(aw.ressourcen[-1], Ressource)
    aw.gegenzug(tk, JETZT)
    assert aw.ressourcen[-1].art == "hold" and len(aw.ressourcen) == 2


def test_reinigung_verschieben_und_gegenzug(aw):
    tk = ticket("reinigung/verschieben/J7#1", "reinigung_verschieben", job="J7",
                neu="2026-12-02T11:30:00+01:00")
    aw.ausfuehren(tk, JETZT)
    plan = aw.reinigungsplan
    assert plan.job("J7")["geplant"] == t("2026-12-02T11:30")
    assert aw.ressourcen[-1].art == "reinigung"
    tk2 = ticket("reinigung/verschieben/J7#1", "reinigung_verschieben", job="J7",
                 neu="2026-12-02T13:00:00+01:00")
    assert aw.aendern(tk2, tk.soll, JETZT) == "ok"
    assert plan.job("J7")["geplant"] == t("2026-12-02T13:00")
    assert aw.gegenzug(tk2, JETZT).ok
    assert plan.job("J7")["geplant"] == t("2026-12-01T11:30")


def test_reinigung_streichen_anlegen(aw):
    plan = aw.reinigungsplan
    st = ticket("reinigung/streichen/J7#1", "reinigung_streichen", job="J7")
    aw.ausfuehren(st, JETZT)
    assert plan.job_fuer_abreise(R8) is None
    an = ticket("reinigung/anlegen#1", "reinigung_anlegen", wohnung=N1,
                zeit="2026-12-02T11:30:00+01:00", res=R8)
    job = aw.ausfuehren(an, JETZT)
    assert plan.job_fuer_abreise(R8) == job
    assert aw.gegenzug(an, JETZT).ok and plan.job_fuer_abreise(R8) is None
    assert aw.gegenzug(st, JETZT).ok and plan.job_fuer_abreise(R8) == "J7"


def test_verlaengern_aktion(aw, kalender):
    tk = ticket(f"zentrale_planung/verlaengern/{R8}#1", "verlaengern", res=R8, abreise="2026-12-02")
    # N1 ist ab 01.12. an R19 vergeben
    with pytest.raises(ValueError):
        aw.ausfuehren(tk, JETZT)
    kalender.stornieren(R19)
    aw.ausfuehren(tk, JETZT)
    assert kalender.reservierung(R8).abreise == date(2026, 12, 2)
    assert aw.ressourcen[-1] == Ressource("kalender", N1, t("2026-12-01T00:00"), t("2026-12-02T00:00"))
    assert aw.gegenzug(tk, JETZT).ok
    assert kalender.reservierung(R8).abreise == date(2026, 12, 1)


def test_code_aktionen(aw):
    codes = aw.zugangscodes
    v = ticket(f"objektbetreuung/code_verlaengern/{R8}#1", "code_verlaengern", res=R8,
               bis="2026-12-02T11:00:00+01:00")
    aw.ausfuehren(v, JETZT)
    assert codes.fuer(R8)[0]["bis"] == t("2026-12-02T11:00")
    assert aw.ressourcen[-1] == Ressource("code", SN1, t("2026-11-28T15:00"), t("2026-12-02T11:00"))
    u = ticket(f"objektbetreuung/code_umziehen/{R19}#1", "code_umziehen", res=R19, nach=N2)
    aw.ausfuehren(u, JETZT)
    assert codes.fuer(R19)[0]["schloss"] == SN2
    ab = ticket(f"objektbetreuung/code_ab/{R19}#1", "code_ab", res=R19, ab="2026-12-01T12:00:00+01:00")
    aw.ausfuehren(ab, JETZT)
    for tk in (ab, u, v):
        assert aw.gegenzug(tk, JETZT).ok
    assert codes.fuer(R8)[0]["bis"] == t("2026-12-01T11:00")
    assert codes.fuer(R19)[0]["schloss"] == SN1
    assert codes.fuer(R19)[0]["von"] == t("2026-12-01T15:00")


def test_automatik_und_wissen_aktionen(aw):
    a = ticket(f"gaestekommunikation/automatik_aussetzen/{R19}#1", "automatik_aussetzen", res=R19)
    aw.ausfuehren(a, JETZT)
    assert aw.automatik.ist_ausgesetzt(R19)
    assert aw.gegenzug(a, JETZT).ok and not aw.automatik.ist_ausgesetzt(R19)
    w = ticket(f"objektbetreuung/wissen_sperren/{K1}#1", "wissen_sperren", eintrag=K1)
    aw.ausfuehren(w, JETZT)
    assert aw.wissen.aktuell(K1)["gesperrt"]
    assert aw.gegenzug(w, JETZT).ok and not aw.wissen.aktuell(K1)["gesperrt"]


def test_zahlungslink_abbuchung_kauf(aw):
    z = ticket(f"finanzen/zahlungslink/{R15}#1", "zahlungslink", res=R15, betrag=120.0)
    beleg = aw.ausfuehren(z, JETZT)
    assert aw.gast_nachrichten[R15][-1]["ticket"] == z.id
    assert "120" in aw.gast_nachrichten[R15][-1]["text"]
    assert aw.zahlungslinks[beleg]["gueltig"] is True
    assert aw.gegenzug(z, JETZT).ok and aw.zahlungslinks[beleg]["gueltig"] is False
    s = ticket(f"gaesteservice/abbuchung_stoppen/{R15}#1", "abbuchung_stoppen", res=R15)
    aw.ausfuehren(s, JETZT)
    assert aw.posteingang["finanzen"][-1]["art"] == "abbuchung_stoppen"
    assert aw.gegenzug(s, JETZT).ok
    assert aw.posteingang["finanzen"][-1]["art"] == "wieder_abbuchen"
    k = ticket("objektbetreuung/kauf/Babybett#1", "kauf", artikel="Babybett")
    aw.ausfuehren(k, JETZT)
    assert aw.posteingang["lager"][-1]["art"] == "kauf"
    assert aw.gegenzug(k, JETZT).ok and aw.posteingang["lager"][-1]["art"] == "storniert"


def test_forderung_im_finanzbuch(aw):
    tk = ticket(f"finanzen/forderung/{R8}#1", "buchung", "Verlängerung eine Nacht", betrag=90,
                buchungsart="forderung")
    aw.ausfuehren(tk, JETZT)
    assert aw.finanzbuch.alle()[-1].art == "forderung"
    assert aw.finanzbuch.gebucht(1) == 90
    assert aw.gegenzug(tk, JETZT).ok and aw.finanzbuch.gebucht(1) == 0


def test_aussenwelt_aus_welt_ohne_neue_felder(kalender):
    aw = Aussenwelt.aus_welt(SimpleNamespace(), kalender, Finanzbuch(), Lager({}))
    assert aw.reinigungsplan is not None and aw.tresor is not None
    assert aw.zugangscodes.fuer(R8) == [] and aw.wissen.eintraege() == []


def test_schutz_laesst_kennungen_ganz():
    assert schutz("rsv-mini00424242 und 424242", werte=["424242"]) == f"rsv-mini00424242 und {token('424242')}"


def test_token_ohne_ziffern():
    tokens = [token(str(i)) for i in range(1000)]
    assert not any(any(z.isdigit() for z in tk) for tk in tokens)
    assert all(len(tk) == len("[geheim:abcd]") for tk in tokens)


def test_gewoehnliche_woerter_bleiben():
    Tresor({}).ablegen("x", "Gast")
    assert schutz("Gast meldet") == "Gast meldet"
    assert zahlenschutz("Gast meldet") == "Gast meldet"


def test_vergessen():
    Tresor({"wlan:x": "Wolke7Blau"})
    assert "Wolke7Blau" not in schutz("Passwort Wolke7Blau")
    geheim.vergessen()
    assert schutz("Passwort Wolke7Blau") == "Passwort Wolke7Blau"
