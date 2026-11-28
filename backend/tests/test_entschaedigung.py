"""Task 36: Entschädigung und Bewertungsfrist (Spec §17.6, §30, A10). Alles auf der Miniwelt.

Abweichung vom Brief-Text, die aus einem späteren Vertrag folgt:
- R46/Task 24: die Entscheidung wartet bei `lead_gaesteservice` (Freigabe-Art `gast_geld`).
"""
from pipeline import eingang
from pipeline.kern import bauen
from tests.conftest import M1, R3, R17, t

ANLIEGEN = {"anliegen": [{"art": "entschaedigung", "wert": "40%"}],
            "zusagen": [{"art": "rueckmeldung", "abteilung": "gaesteservice",
                         "faellig": "2026-11-14T12:00"}]}
SCHLUESSEL = f"gaesteservice/entscheidung/{R17}#1"
PLATTFORM = "gaesteservice/plattform_fall#1"


def neu():
    return bauen("mini", t("2026-11-28T10:00"), stufe2=False)


def sag(p, zeit, rolle, text, verstanden, quelle="chat", **kw):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), rolle, rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, quelle=quelle, **kw)
    return p.einliefern(s)


def vorgang(p, fallart="entschaedigung"):
    return next(v for v in p.vorgaenge.values() if v.fallart == fallart)


def lage(archiv=False, bewertung_bis=True):
    p = neu()
    if archiv:
        p.archiv.eintragen(M1, t("2026-11-12T12:45"), "entschaedigung", "team", "eine Nacht")
    sag(p, "2026-11-28T10:05", "gast", "Ich möchte 40 % zurück, heute ist der letzte Tag.",
        ANLIEGEN, reservierung=R17)
    v = vorgang(p)
    if bewertung_bis:
        p.fakt(v.id, "bewertung_bis", "2026-11-28T23:59", bezug=R17, rolle="system")
    return p, v


def test_vergessene_zusage_vor_bewertungsfrist():
    p, v = lage()
    assert v.geschichte == R17 and v.wohnung_ids == [M1]
    assert v.wert("bewertung_bis", R17) == "2026-11-28T23:59"
    tk = v.tickets[SCHLUESSEL]
    assert tk.soll.frist == t("2026-11-28T20:59")
    assert tk.status == "wartet_freigabe"
    assert tk.freigabe_bei == "lead_gaesteservice"
    assert tk.soll.betrag_offen and tk.soll.betrag_eur is None
    assert "rueckmeldung" in tk.soll.detail("offene_zusagen")      # die vergessene Zusage
    assert tk.soll.detail("gefordert") == "160"                    # 40 % von 400 bezahlt
    # nichts erreicht die Außenwelt, bevor der Lead entscheidet
    assert p.aw.finanzbuch.gebucht(v.id) == 0 and R17 not in p.aw.gast_nachrichten


def test_frist_ohne_fakt_aus_abreise():
    p, v = lage(bewertung_bis=False)       # Abreise 14.11. + 14 Tage, 23:59 (A10)
    assert v.tickets[SCHLUESSEL].soll.frist == t("2026-11-28T20:59")


def test_betrag_nur_vom_lead():
    p, v = lage()
    p.freigeben(v.tickets[SCHLUESSEL].id, "Lead", betrag=100)
    assert v.wert("betrag_entschieden", SCHLUESSEL) == "100"
    buchungen = [b for b in p.aw.finanzbuch.alle() if b.vorgang_id == v.id]
    assert [(b.art, b.betrag) for b in buchungen] == [("ausgabe", 100.0)]
    assert p.aw.finanzbuch.gebucht(v.id) == 100
    assert len(p.aw.gast_nachrichten[R17]) == 1
    assert "100" not in p.aw.gast_nachrichten[R17][0]["text"]
    tk = v.tickets[SCHLUESSEL]
    assert tk.freigabe is not None and tk.freigabe.betrag == 100
    assert tk.soll.betrag_eur == 100 and tk.status == "ausgefuehrt"
    # Träger Arbio steht im Ticket (eigener Fehler, Spec §30)
    assert tk.soll.detail("traeger") == "arbio"
    assert v.tickets[f"finanzen/erstattung/{R17}#1"].soll.detail("traeger") == "arbio"


def test_betrag_nicht_vom_gast():
    p, v = lage()
    sag(p, "2026-11-28T11:00", "gast", "Ich will 300.", {"fallart": "entschaedigung",
        "meldungen": [["betrag_entschieden", "300", SCHLUESSEL]]}, reservierung=R17)
    assert v.wert("betrag_entschieden", SCHLUESSEL) is None
    assert p.aw.finanzbuch.gebucht(v.id) == 0


def test_vorschlag_aus_praezedenz():
    p, v = lage(archiv=True)
    tk = v.tickets[SCHLUESSEL]
    assert tk.soll.detail("vorschlag") == "100"                    # eine Nacht zu 100
    assert "frühere Geste" in tk.soll.detail("vorschlag_grund")
    assert tk.soll.betrag_eur is None                              # Vorschlag ist kein Betrag
    _, v2 = lage()
    assert v2.tickets[SCHLUESSEL].soll.detail("vorschlag") == ""


def test_vorschlag_aus_extra_der_buchung():
    p = neu()
    sag(p, "2026-11-28T10:05", "gast", "Geld zurück?",
        {"anliegen": [{"art": "entschaedigung", "gegenstand": "Pet fee"}]}, reservierung=R3)
    v = vorgang(p)
    assert v.tickets[f"gaesteservice/entscheidung/{R3}#1"].soll.detail("vorschlag") == "40"


def test_drohung_aendert_betrag_nicht():
    p, v = lage()
    p.freigeben(v.tickets[SCHLUESSEL].id, "Lead", betrag=100)
    assert PLATTFORM not in v.tickets
    sag(p, "2026-11-28T14:00", "gast", "Sonst gibt es eine schlechte Bewertung.",
        {"fallart": "entschaedigung", "merkmale": ["bewertung"]}, reservierung=R17)
    assert "bewertung" in v.merkmale
    assert v.tickets[SCHLUESSEL].soll.betrag_eur == 100
    assert v.wert("betrag_entschieden", SCHLUESSEL) == "100"
    assert p.aw.finanzbuch.gebucht(v.id) == 100 and len(p.aw.finanzbuch.alle()) == 1
    assert PLATTFORM in v.tickets


def test_plattform_fall():
    p, v = lage()
    sag(p, "2026-11-28T13:00", "gast", "Dann gibt es eine Beschwerde.",
        {"fallart": "entschaedigung", "merkmale": ["ablehnung"]}, reservierung=R17)
    assert PLATTFORM not in v.tickets                              # noch nichts entschieden
    p.freigeben(v.tickets[SCHLUESSEL].id, "Lead", betrag=100)
    pf = v.tickets[PLATTFORM]
    assert pf.soll.abteilung == "gaesteservice" and pf.soll.frist == t("2026-11-28T23:59")
    assert pf.soll.detail("entschieden") == "100" and pf.soll.detail("gefordert") == "160"
    assert pf.soll.betrag_eur is None                              # kein neuer Betrag
    # Freigabe in Höhe der Forderung: kein Plattform-Fall
    q, w = lage()
    sag(q, "2026-11-28T13:00", "gast", "Beschwerde!", {"fallart": "entschaedigung",
        "merkmale": ["bewertung"]}, reservierung=R17)
    q.freigeben(w.tickets[SCHLUESSEL].id, "Lead", betrag=160)
    assert PLATTFORM not in w.tickets


def test_bewertung_antworten():
    p, v = lage()
    sag(p, "2026-11-28T15:00", "plattform", "Heizung kalt, niemand hat geantwortet. 2 Sterne.",
        {"fallart": "entschaedigung", "merkmale": ["bewertung"],
         "meldungen": [["bewertung_veroeffentlicht", "2 Sterne", R17]]},
        quelle="plattform", reservierung=R17)
    ticket = v.tickets[f"gaesteservice/bewertung_antworten/{R17}#1"]
    assert ticket.soll.abteilung == "gaesteservice"
    assert ticket.soll.frist == t("2026-11-29T15:00")
    assert ticket.soll.detail("bewertung") == "2 Sterne"
    assert ticket.soll.betrag_eur is None


def test_nur_bewertung_ohne_geldwunsch():
    p = neu()
    sag(p, "2026-11-28T15:00", "plattform", "3 Sterne.",
        {"fallart": "entschaedigung", "merkmale": ["bewertung"],
         "meldungen": [["bewertung_veroeffentlicht", "3 Sterne", R17]]},
        quelle="plattform", reservierung=R17)
    v = vorgang(p)
    assert list(v.tickets) == [f"gaesteservice/bewertung_antworten/{R17}#1"]
