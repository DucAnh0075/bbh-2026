"""Task 51: Sichten und Konsole Fassung 4 (Spec §12, §17.3, §17.5, §18, §30, §31)."""
import json

from pipeline import sichten
from pipeline.konsole import Konsole
from pipeline.modell import Weg
from pipeline.sichten import baum
from tests.conftest import M1, R1, t
from tests.test_runde import neu as neu_runde, nordstadt, probe_workflow  # noqa: F401  (Fixture)
from tests.test_sichten import bis_schritt, zeile_mit


# ---------------------------------------------------------------------------------- Baumkopf

def test_baum_stufe_und_objekt():
    p, _ = bis_schritt(3)
    v = p.vorgaenge[1]
    v.objekt = "geraet:Washing machine"
    v.geschichte = R1
    v.stufe = 3
    text = baum(v, p.welt, fruehere=2)
    zeilen = text.splitlines()
    assert "Objekt: geraet:Washing machine" in zeilen
    assert "Stufe: 3 von 5 (Nachweis liegt vor)" in zeilen
    assert zeile_mit(text, "Gastgeschichte:") == "Gastgeschichte: rsv-mini…"
    assert "Hinweis: 2 frühere Meldungen in dieser Wohnung" in text
    # die bisherigen Kopfzeilen stehen unverändert vorn
    assert zeilen[0].startswith("Vorgang V1 · defekt (dusche_defekt, geraet:Washing machine)")
    assert zeilen[1] == "Reparatur: DRINGEND · Gast: hoch"


def test_baum_hinweis_aus_fakt():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    v.stand[("fruehere_meldungen", "")] = "3"
    assert "Hinweis: 3 frühere Meldungen" in baum(v, p.welt)


def test_baum_faktenblatt_drei_zeilen():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    v.faktenblatt = {
        "ausstattung": [{"name": "Dusche", "status": "out_of_order"}, {"name": "Herd", "status": "operational"}],
        "auftraege": [{"job": "j1", "offen": True}, {"job": "j2", "offen": False}],
        "wissen": [{"id": "k1", "ki_erlaubt": True}, {"id": "k2", "ki_erlaubt": False}],
        "gespraech": [{"zeit": "2026-12-03T08:00:00+01:00", "rolle": "gast", "text": "Hallo"}],
        "schloesser": [{"id": "s1", "akku": 15, "status": "online"}],
        "belegung": {M1: {"anwesend": R1, "anreisen": [{"res": "x", "anreise": "2026-12-09"}]}},
        "zustaendige": {"dienstleister": "Klempner Meier", "erreichbar": True},
        "mails": [],
    }
    zeilen = baum(v, p.welt).splitlines()
    i = next(n for n, z in enumerate(zeilen) if z.startswith("Faktenblatt:"))
    drei = zeilen[i:i + 3]
    assert "außer Betrieb: Dusche" in drei[0] and "Aufträge offen 1" in drei[0] and "Wissen 2" in drei[0]
    assert "Gespräch 1 Nachrichten" in drei[1] and "Schloss 15 % online" in drei[1]
    assert "anwesend rsv-mini…" in drei[2] and "nächste Anreise 09.12." in drei[2]
    assert "Klempner Meier (erreichbar)" in drei[2]
    assert not zeilen[i + 3].startswith(" ") or "#" in zeilen[i + 3] or zeilen[i + 3].startswith("Kosten")
    voll = sichten.faktenblatt(v)
    assert voll.startswith("Faktenblatt V1:") and "Dusche · out_of_order" in voll
    assert "Postfach" not in voll                      # leere Abschnitte entfallen


def test_faktenblatt_leer():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    v.faktenblatt = {}
    assert sichten.faktenblatt(v) == "Faktenblatt V1: leer"
    assert sichten.faktenblatt_zeilen(v.faktenblatt) == []


def test_rueckbau_zustand_im_kopf():
    p, _ = bis_schritt(3)
    v = p.vorgaenge[1]
    v.tickets["handwerker/auftrag#1"].rueckbau = "gescheitert"
    text = baum(v, p.welt)
    assert "Rückbau: handwerker/auftrag gescheitert" in text.splitlines()
    # die Ticketzeile im Baum bleibt die erste Zeile mit dem Schlüssel
    assert zeile_mit(text, "handwerker/auftrag#1").lstrip().startswith(("~", "+", "├", "└", "│"))


# ---------------------------------------------------------------------------------- Kostenträger

def test_kostentraeger_in_karte():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    assert v.weg.kosten_traeger, "Wegwahl setzt Träger je Kostenzeile (Task 37)"
    zeile = zeile_mit(baum(v, p.welt), "Kostenträger:")
    assert "Umzug:" in zeile and "450 € → Arbio" in zeile and "140 € → Arbio" in zeile
    # eigene Wege: Träger pro Zeile, auch für Alternativen
    v.karte = [v.weg, Weg(name="reparatur_jetzt", grund="g", entscheider="objektbetreuung",
                          wer="handwerker", kosten=(("Auftrag", 180.0),),
                          kosten_traeger=(("Auftrag", "eigentuemer"),))]
    zeile = zeile_mit(baum(v, p.welt), "Kostenträger:")
    assert "Reparatur jetzt: Auftrag 180 € → Eigentümer" in zeile


def test_kein_kostentraeger_ohne_traeger():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    v.weg = Weg(name=v.weg.name, grund="", entscheider="x", wer="y", kosten=(("a", 1.0),))
    v.karte = [v.weg]
    assert "Kostenträger:" not in baum(v, p.welt)


# ---------------------------------------------------------------------------------- Gast

def test_gast_mitteilungsstaende():
    p, _ = bis_schritt(1)
    ticket = f"V1/gaestekommunikation/info/{R1}/dauer#1"
    p.aw.senden(R1, "Die Störung dauert bis 13 Uhr.", {"dauer_bis": "13:00"}, ticket=ticket,
                zeit=t("2026-12-03T10:00"))
    p.aw.senden(R1, "Die Störung dauert bis 17 Uhr.", {"dauer_bis": "17:00"}, ticket=ticket + ".abc123",
                zeit=t("2026-12-03T11:30"))
    zeilen = sichten.gast(R1, p.aw).splitlines()
    alt = next(z for z in zeilen if "bis 13 Uhr" in z)
    neu = next(z for z in zeilen if "bis 17 Uhr" in z)
    assert "v1" in alt and "(ersetzt)" in alt and "[Stand: dauer_bis=13:00]" in alt
    assert "v2" in neu and "(ersetzt)" not in neu and "[Stand: dauer_bis=17:00]" in neu
    assert zeilen.index(alt) < zeilen.index(neu)
    # Konsole zeigt dieselbe Sicht
    assert "v2" in Konsole(p).ausfuehren(f"zeige gast {R1}")


def test_gast_ohne_stand_bleibt_einfach():
    p, _ = bis_schritt(1)
    g = sichten.gast(R1, p.aw)
    assert "Stand:" not in g and len(g.splitlines()) == 1 + len(p.aw.gast_nachrichten[R1])


# ---------------------------------------------------------------------------------- Wächter

def test_waechter_sicht():
    # Es gibt noch keine Wächter-Regeln (waechter.REGELN leer): ein Test-Fund über die Schnittstelle
    # `p.waechter_funde`, die `waechter_daten` liest.
    p, _ = bis_schritt(1)
    assert sichten.waechter(p) == "Wächter: keine Funde"
    p.waechter_funde = lambda: [{
        "art": "doppelbuchung", "wohnung": M1, "erkannt_um": "2026-12-03T09:00:00+01:00",
        "unentdeckt_seit": "2026-12-03T07:30:00+01:00", "vorgang_id": 1, "text": "zwei Buchungen"}]
    text = sichten.waechter(p)
    zeile = text.splitlines()[1]
    assert "doppelbuchung" in zeile and "Musterhof 1" in zeile
    assert "erkannt 03.12. 09:00" in zeile
    assert "unentdeckt seit 03.12. 07:30 (1 Std. 30 Min.)" in zeile or "unentdeckt seit 03.12. 07:30" in zeile
    assert "V1" in zeile
    assert "unentdeckt seit" in Konsole(p).ausfuehren("waechter")


# ---------------------------------------------------------------------------------- Runde

def test_runde_sicht():
    p = neu_runde()
    assert sichten.runde(p) == "Runde: keine"
    nordstadt(p)
    text = sichten.runde(p)
    assert text.splitlines()[0].startswith("Runde ") and "2 Stopps" in text.splitlines()[0]
    assert "früheste Frist 28.11. 13:00" in text
    assert "Mitnehmen: Batterien; Heizlüfter" in text
    assert text.count("[offen]") == 2
    assert "Kosten: Anfahrt (eine für 2 Stopps)" in text
    anlage = next(v for v in p.vorgaenge.values() if v.fallart == "runde").wert("anlage")
    assert sichten.runde(p, anlage) == text
    assert sichten.runde(p, "gibtesnicht") == "Runde: keine für gibtesnicht"
    assert "Mitnehmen" in Konsole(p).ausfuehren("zeige runde")


# ---------------------------------------------------------------------------------- Konsole

def test_konsole_faktenblatt_wissen_vorlauf():
    p, _ = bis_schritt(1)
    k = Konsole(p)
    assert k.ausfuehren("zeige faktenblatt V1").startswith("Faktenblatt V1:")
    assert k.ausfuehren("zeige faktenblatt V99").startswith("Fehler:")
    assert k.ausfuehren("zeige wissen " + M1).startswith("Wissen zu Musterhof 1")
    assert not k.ausfuehren("vorlauf").startswith("Fehler")
    assert "zeige runde" in k.ausfuehren("hilfe")


def test_baum_json_unveraendert():
    """Die JSON-Sichten von Session 1 bleiben, wie sie sind (Form wie vorgang.json)."""
    p, _ = bis_schritt(1)
    d = sichten.vorgang_daten(p, 1)
    json.dumps(d)
    assert d["baum_text"].startswith("Vorgang V1")
