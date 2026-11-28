"""Task 29: Wissenskonflikt (Spec §22). Alles auf der Miniwelt.

Abweichungen vom Brief-Text (im Bericht begründet):
- Die Folgeaufgabe „Liefertermin klären“ ist ein Ticket `objektbetreuung/liefertermin/<job>#r`
  (Folgeaufgaben des Kerns entstehen erst beim Lösen; der Liefertermin gehört davor).
- `haustiere_max` und `plaetze` stehen noch nicht im Faktenblatt (KERN-BEDARF): die Fixture
  `stammdaten` ergänzt sie so, wie `fakten.abrufen` es tun soll.
- Stufe 5 und die Störungs-Sperre laufen über Hooks (`abgleich`, `stoerungen`), die der Kern
  im Vorlauf bzw. als Wächter ruft (KERN-BEDARF); die Tests rufen bzw. registrieren sie selbst.
"""
import pytest

from pipeline import eingang, fakten, waechter
from pipeline.einstellungen import MINIWELT
from pipeline.finanzbuch import Finanzbuch
from pipeline.kalender import Kalender
from pipeline.ki import FesteKI
from pipeline.kern import Pipeline, bauen
from pipeline.lager import laden as lager_laden
from pipeline.lager import preise_laden
from pipeline.einstellungen import REPO
from pipeline.modell import Behauptung
from pipeline.protokoll import Protokoll
from pipeline.uhr import Uhr
from pipeline.welt import Welt
from pipeline.workflows import wissenskonflikt
from tests.conftest import K1, K2, K5, M3, N1, N2, R1, R8, R9, t


def neu(start="2026-11-28T08:00", ki=None):
    return bauen("mini", t(start), ki=ki, stufe2=False)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


def arten(p, art):
    return [z for z in p.protokoll.zeilen if z.art == art]


def waschmaschine(p, zeit="2026-11-28T08:56"):
    return sag(p, zeit, "auto_reply", "Ja, es gibt eine Waschmaschine.",
               {"behauptungen": [{"quelle": "auto_reply", "gegenstand": "Washing machine",
                                  "aussage": "vorhanden"}]},
               absender="Auto-reply", reservierung=R1)


@pytest.fixture
def stammdaten(monkeypatch):
    """KERN-BEDARF: `fakten.abrufen` legt `stammdaten` ab; bis dahin ergänzt der Test sie."""
    original = fakten.abrufen

    def abrufen(v, k):
        blatt = original(v, k)
        blatt.setdefault("stammdaten", wissenskonflikt.stammdaten(k.welt, v.wohnung_ids))
        return blatt

    monkeypatch.setattr(fakten, "abrufen", abrufen)


# ---------- Regel ----------

def test_widerspricht_regeln():
    blatt = {"ausstattung": [{"name": "Washing machine", "status": "out_of_order", "notiz": ""},
                             {"name": "Dryer", "status": "operational", "notiz": ""}],
             "stammdaten": {N2: {"plaetze": 3, "haustiere_max": 0}}}
    assert wissenskonflikt.widerspricht(Behauptung("auto_reply", "Washing machine", "vorhanden"), blatt)
    assert wissenskonflikt.widerspricht(Behauptung("team", "washing machine", "funktioniert"), blatt)
    assert wissenskonflikt.widerspricht(Behauptung("auto_reply", "Dryer", "vorhanden"), blatt) is None
    assert wissenskonflikt.widerspricht(Behauptung("inserat", "haustiere", "auf_anfrage"), blatt)
    assert wissenskonflikt.widerspricht(Behauptung("inserat", "haustiere", "verboten"), blatt) is None
    assert "3" in wissenskonflikt.widerspricht(Behauptung("team", "besuch", "erlaubt"), blatt)


# ---------- Behauptung gegen Daten ----------

def test_auto_antwort_gegen_ausstattung():
    p = neu()
    waschmaschine(p)
    [v] = vorgaenge(p, "wissenskonflikt")
    korrektur = v.tickets[f"gaestekommunikation/korrektur/{R1}#1"]
    assert korrektur.status == "erledigt" and korrektur.soll.aktion == "nachricht"
    assert korrektur.soll.detail("res") == R1
    assert f"objektbetreuung/wissen/{K5}#1" in v.tickets
    sperre = v.tickets[f"objektbetreuung/wissen_sperren/{K5}#1"]
    assert sperre.soll.aktion == "wissen_sperren" and sperre.status == "erledigt"
    assert p.wissen.ist_gesperrt(K5)
    assert v.status == "offen"


def test_korrektur_mit_ueberbrueckung():
    p = neu()
    waschmaschine(p)
    [v] = vorgaenge(p, "wissenskonflikt")
    text = v.tickets[f"gaestekommunikation/korrektur/{R1}#1"].soll.detail("text")
    assert "Dryer" in text and "Washing machine" in text
    # verknüpft mit dem offenen Reparaturauftrag, kein zweiter Auftrag
    auftrag = v.tickets[f"gaestekommunikation/korrektur/{R1}#1"].soll.detail("auftrag")
    offen = [a for a in v.faktenblatt["auftraege"] if a["offen"] and a["art"] != "housekeeping"]
    assert auftrag == str(offen[0]["job"])
    assert not [k for o in p.vorgaenge.values() for k in o.tickets if k.startswith("handwerker/")]
    liefer = v.tickets[f"objektbetreuung/liefertermin/{auftrag}#1"]
    assert liefer.soll.ergebnis.startswith("Liefertermin klären")
    assert liefer.soll.abteilung == "objektbetreuung" and liefer.soll.frist is not None


def test_revision_entsperrt_und_schliesst():
    p = neu()
    waschmaschine(p)
    [v] = vorgaenge(p, "wissenskonflikt")
    p.vorspulen(t("2026-11-28T10:00"))
    p.erledigt(f"V{v.id}/objektbetreuung/liefertermin/" +
               v.tickets[f"gaestekommunikation/korrektur/{R1}#1"].soll.detail("auftrag") + "#1",
               "Teil kommt am 02.12.")
    p.erledigt(f"V{v.id}/objektbetreuung/wissen/{K5}#1",
               "Trockner im Bad. Waschmaschine zurzeit defekt.")
    assert not p.wissen.ist_gesperrt(K5)
    assert p.wissen.aktuell(K5)["revision_nr"] == 2
    assert v.wert("wissen_gesperrt", K5) == "nein"
    assert v.status == "erledigt"


def test_veralteter_eintrag_nach_wartung():
    p = neu()
    s = eingang.nachricht(t("2026-11-28T08:30"), "system", "Wächter", "W10", p.welt, wohnung=M3,
                          verstanden={"fallart": "wissenskonflikt",
                                      "meldungen": [["veraltet", "ja", K2]]})
    p.einliefern(s)
    [v] = vorgaenge(p, "wissenskonflikt")
    revision = v.tickets[f"objektbetreuung/wissen/{K2}#1"]
    assert "15.11.2026" in revision.soll.ergebnis
    assert v.tickets[f"objektbetreuung/wissen_sperren/{K2}#1"].status == "erledigt"
    assert p.wissen.ist_gesperrt(K2)
    assert not [k for k in v.tickets if k.startswith("gaestekommunikation/")]


def test_inserat_widerspruch(stammdaten):
    p = neu()
    sag(p, "2026-11-28T08:40", "gast", "Im Inserat steht, Haustiere auf Anfrage.",
        {"behauptungen": [{"quelle": "inserat", "gegenstand": "haustiere",
                           "aussage": "auf_anfrage"}]}, reservierung=R9)
    [v] = vorgaenge(p, "wissenskonflikt")
    assert v.wohnung_ids == [N2]
    t_ = v.tickets["zentrale_planung/inserat_korrektur#1"]
    assert t_.soll.abteilung == "zentrale_planung" and "haustiere_max" in t_.soll.ergebnis
    assert not [k for k in v.tickets if k.startswith("gaestekommunikation/")]


# ---------- Stufe 5: Abgleich ----------

def test_zwei_codes_klaerung():
    konflikt = {"quelle_a": "Notiz der Wohnung", "zitat_a": "Ersatzschlüssel-Box im Fahrradraum",
                "quelle_b": K1, "zitat_b": "Ersatzschlüssel: Box im Fahrradraum",
                "thema": "zugang", "vorschlag": "Gültigen Code vor Ort prüfen", "sicher": False}
    ki = FesteKI(pruefungen={N1: [konflikt]})
    p = neu("2026-11-28T10:00", ki=ki)
    for s in wissenskonflikt.abgleich(p, p.uhr.jetzt()):
        p.einliefern(s)
    assert f"pruefen:{N1}" in ki.aufrufe
    [v] = vorgaenge(p, "wissenskonflikt")
    frage = v.tickets[f"lead_objektbetreuung/wissen_klaeren/{K1}#1"]
    assert frage.soll.abteilung == "lead_objektbetreuung" and frage.soll.aktion == "frage"
    assert frage.soll.nachweis == "code_bestaetigt"
    assert p.wissen.ist_gesperrt(K1)
    # Revision erst nach der Klärung, bis dahin kein Ersatzzugang mit Code
    assert v.tickets[f"objektbetreuung/wissen/{K1}#1"].status == "offen"
    assert not [k for o in p.vorgaenge.values() for k in o.tickets if "ersatzzugang" in k]
    assert frage.status != "erledigt"
    p.fakt(v.id, "code_bestaetigt", "ja", rolle="lead_objektbetreuung", absender="Lead")
    assert frage.status == "erledigt"
    assert v.tickets[f"objektbetreuung/wissen/{K1}#1"].status == "ausgefuehrt"
    # zweiter Lauf: derselbe Konflikt hat dieselbe Signal-ID, kein zweiter Vorgang
    for s in wissenskonflikt.abgleich(p, p.uhr.jetzt()):
        assert s.id in p.verarbeitet
        p.einliefern(s)
    assert len(vorgaenge(p, "wissenskonflikt")) == 1


def test_abgleich_zitat_pflicht():
    konflikt = {"quelle_a": "Notiz der Wohnung", "zitat_a": "Ersatzschlüssel-Box im Fahrradraum",
                "quelle_b": K1, "zitat_b": "Schlüssel liegt unter der Fußmatte",
                "thema": "zugang", "vorschlag": "", "sicher": True}
    p = neu("2026-11-28T10:00", ki=FesteKI(pruefungen={N1: [konflikt]}))
    assert wissenskonflikt.abgleich(p, p.uhr.jetzt()) == []
    assert [z for z in arten(p, "IGNORIERT") if "Zitate" in z.text]
    assert vorgaenge(p, "wissenskonflikt") == []
    assert not p.wissen.ist_gesperrt(K1)


# ---------- Störung: Auskunft gesperrt ----------

WARMWASSER = {"fallart": "defekt", "symptom": "kein_warmwasser", "meldungen": [["defekt", "ja"]]}
EINTRAG = "kne-test-warmwasser"


def _mit_eintrag():
    """Miniwelt plus ein erfundener Eintrag zum Warmwasser im Vorderhaus (N1)."""
    welt = Welt(MINIWELT)
    welt.wissen.append({"id": EINTRAG, "titel": "Warmwasser", "text": "Warmwasser kommt zentral.",
                        "links": [N1], "revision": t("2026-01-01T10:00"), "revision_nr": 1,
                        "ki_erlaubt": True, "tags": ["hot_water"]})
    uhr = Uhr(t("2026-11-28T08:00"))
    beispiel = REPO / "beispieldaten"
    from pipeline import einstellungen
    return Pipeline(welt=welt, uhr=uhr, protokoll=Protokoll(uhr), einstellungen=einstellungen.laden(),
                    kalender=Kalender(welt.reservierungen), finanzbuch=Finanzbuch(),
                    lager=lager_laden(beispiel / "lager.json"),
                    preise=preise_laden(beispiel / "preise.json"), stufe2=False)


def test_auskunft_waehrend_stoerung_gesperrt(monkeypatch):
    monkeypatch.setattr(waechter, "REGELN", [wissenskonflikt.stoerungen])
    p = _mit_eintrag()
    sag(p, "2026-11-28T08:15", "gast", "Kein Warmwasser.", WARMWASSER, reservierung=R9)
    assert not p.wissen.ist_gesperrt(EINTRAG)                 # noch kein Haus-Vorgang
    sag(p, "2026-11-28T09:00", "gast", "Bei uns auch nicht.", WARMWASSER, reservierung=R8)
    haus = [v for v in p.vorgaenge.values() if v.umfang == "haus"]
    assert haus and haus[0].status == "offen"
    [v] = vorgaenge(p, "wissenskonflikt")
    assert p.wissen.ist_gesperrt(EINTRAG)
    assert v.tickets[f"objektbetreuung/wissen_sperren/{EINTRAG}#1"].status == "erledigt"
    assert not [k for k in v.tickets if k.startswith("objektbetreuung/wissen/")]   # keine Revision
    p.vorspulen(t("2026-11-28T09:20"))
    p.fakt(haus[0].id, "gebaeude_behoben", "ja", rolle="hausverwaltung", absender="Hausverwaltung")
    assert haus[0].status == "erledigt"
    assert not p.wissen.ist_gesperrt(EINTRAG)
    assert v.status == "erledigt"


def test_codes_nie_im_protokoll():
    konflikt = {"quelle_a": "Notiz der Wohnung", "zitat_a": "Ersatzschlüssel-Box im Fahrradraum",
                "quelle_b": K1, "zitat_b": "Ersatzschlüssel: Box im Fahrradraum",
                "thema": "zugang", "vorschlag": "", "sicher": False}
    p = neu("2026-11-28T10:00", ki=FesteKI(pruefungen={N1: [konflikt]}))
    kontext = wissenskonflikt.abgleich_kontext(p, N1, p.uhr.jetzt())
    assert "[geheim:" in kontext["notiz"]
    for s in wissenskonflikt.abgleich(p, p.uhr.jetzt()):
        p.einliefern(s)
    from pipeline import praedikat
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund
