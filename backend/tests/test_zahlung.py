"""Task 33: Zahlung (Spec §27): Link, Erinnerung, Abbuchung stoppen statt erstatten."""
from pipeline import eingang
from pipeline.kern import bauen
from tests.conftest import R3, R15, t


def neu(start):
    return bauen("mini", t(start), stufe2=False)


def zahlungs_signal(p, zeit, res, meldungen):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), "finanzen", "Finanzen", "Zahlung", p.welt, reservierung=res,
                          verstanden={"fallart": "zahlung", "meldungen": meldungen})
    p.einliefern(s)
    liste = [v for v in p.vorgaenge.values() if v.fallart == "zahlung"]
    assert len(liste) == 1
    return liste[0]


def alle_aktionen(p):
    return [tk.soll.aktion for v in p.vorgaenge.values() for tk in v.tickets.values()]


def test_zahlungslink_und_erinnerung():
    p = neu("2026-11-28T10:00")
    v = zahlungs_signal(p, "2026-11-28T10:00", R3, [["offener_betrag", "40", R3]])
    link = v.tickets[f"gaestekommunikation/zahlungslink/{R3}#1"]
    assert link.status == "erledigt" and link.soll.aktion == "zahlungslink"
    assert [z["betrag"] for z in p.aw.zahlungslinks.values()] == ["40"]
    assert p.aw.zahlungslinks[link.beleg]["res"] == R3
    eingang_tk = v.tickets[f"finanzen/zahlungseingang/{R3}#1"]
    assert eingang_tk.soll.frist == t("2026-11-28T13:00")        # 2 Std. vor der Anreise 15:00
    erinnerung = f"gaestekommunikation/info/{R3}/zahlung_erinnerung#1"
    assert erinnerung not in v.tickets
    p.vorspulen(t("2026-11-28T13:01"))
    assert v.tickets[erinnerung].status == "erledigt"
    assert "Zugang" in p.aw.gast_nachrichten[R3][-1]["text"]
    # Der Zugang wird nie gesperrt (A9): keine Sperre, kein Eingriff an Codes.
    assert not [a for a in alle_aktionen(p) if a == "sperre" or a.startswith("code_")]


def test_erinnerung_nach_24_stunden_wenn_anreise_weit():
    p = neu("2026-11-20T10:00")
    v = zahlungs_signal(p, "2026-11-20T10:00", R3, [["offener_betrag", "40", R3]])
    assert v.tickets[f"finanzen/zahlungseingang/{R3}#1"].soll.frist == t("2026-11-21T10:00")


def test_nach_zahlung_keine_erinnerung():
    p = neu("2026-11-28T10:00")
    v = zahlungs_signal(p, "2026-11-28T10:00", R3, [["offener_betrag", "40", R3]])
    p.fakt(v.id, "bezahlt", "ja", R3)
    p.vorspulen(t("2026-11-28T14:00"))
    assert f"gaestekommunikation/info/{R3}/zahlung_erinnerung#1" not in v.tickets
    assert v.tickets[f"finanzen/zahlungseingang/{R3}#1"].status == "erledigt"
    assert len(p.aw.zahlungslinks) == 1


def test_betrag_aus_buchung_wenn_nicht_gemeldet():
    p = neu("2026-11-28T10:00")
    zahlungs_signal(p, "2026-11-28T10:00", R3, [])
    assert [z["betrag"] for z in p.aw.zahlungslinks.values()] == ["40"]     # offene Pet fee


def test_abbuchung_stoppen_statt_erstatten():
    p = neu("2026-11-28T10:00")
    v = zahlungs_signal(p, "2026-11-28T10:00", R15, [["storno_zustimmung", "ja", R15]])
    stopp = v.tickets[f"finanzen/abbuchung_stoppen/{R15}#1"]
    assert stopp.soll.aktion == "abbuchung_stoppen" and stopp.status == "erledigt"
    assert p.aw.posteingang["finanzen"][-1]["ticket"] == stopp.id
    assert "erstattung" not in alle_aktionen(p)
    assert not [s for s in v.tickets if s.startswith("gaesteservice/erstattung")]


def test_storno_mit_geld_erstattet():
    p = neu("2026-11-28T10:00")
    v = zahlungs_signal(p, "2026-11-28T10:00", R3, [["storno_zustimmung", "ja", R3]])
    erstattung = v.tickets[f"gaesteservice/erstattung/{R3}#1"]
    assert erstattung.soll.betrag_eur == 450 and erstattung.status == "wartet_freigabe"
    assert "abbuchung_stoppen" not in alle_aktionen(p)
