"""Task 15: Baumansicht und Sichten (Text und JSON-Daten) auf der Dusche aus Task 13."""
import json
import re

from pipeline import eingang, sichten
from pipeline.sichten import baum, finanzen
from tests.conftest import M1, R1, t
from tests.test_kern import DATEN, akt1, dusche_lauf, neu, sag


def bis_schritt(n: int):
    """Pipeline der Dusche bis nach Schritt n (1–3). Gibt (p, protokollstand_vor_schritt_n) zurück."""
    p = neu()
    vor = len(p.protokoll.zeilen)
    akt1(p)
    if n >= 2:
        vor = len(p.protokoll.zeilen)
        sag(p, "2026-12-03T09:10", "gast", "Ja, gern.", {"meldungen": [["umzug_zustimmung", "ja"]]},
            vorgang=1)
    if n >= 3:
        vor = len(p.protokoll.zeilen)
        p.vorspulen(t("2026-12-03T09:40"))
        for s in eingang.scan(DATEN / "scan_schaden.json", "S06", t("2026-12-03T09:40"), p.welt):
            p.einliefern(s)
    return p, vor


def zeile_mit(text: str, teil: str) -> str:
    return next(z for z in text.splitlines() if teil in z)


# ---------------------------------------------------------------------------------- Text

def test_baum_kopf():
    p, _ = bis_schritt(3)
    zeilen = baum(p.vorgaenge[1], p.welt).splitlines()
    assert zeilen[0] == "Vorgang V1 · defekt (dusche_defekt) · Musterhof 1 · offen · Runde 1"
    assert zeilen[1] == "Reparatur: DRINGEND · Gast: hoch"
    assert zeilen[2].startswith("weil: dusche_defekt ist Grundfunktion, kein Ausweich bis 06.12.")


def test_baum_zeichen():
    p, vor = bis_schritt(3)
    text = baum(p.vorgaenge[1], p.welt, seit_zeile=vor)
    assert zeile_mit(text, "zentrale_planung/hold#1").startswith("-")
    assert zeile_mit(text, "handwerker/auftrag#1").startswith("~")
    assert zeile_mit(text, "finanzen/obligo#1").startswith(" ")
    # ohne seit_zeile ist alles markiert, mit dem Stand von jetzt nichts
    leer = baum(p.vorgaenge[1], p.welt, seit_zeile=len(p.protokoll.zeilen))
    assert all(z.startswith(" ") for z in leer.splitlines() if "#" in z)


def test_baum_einrueckung():
    p, _ = bis_schritt(3)
    text = baum(p.vorgaenge[1], p.welt)
    obligo = zeile_mit(text, "finanzen/obligo#1")
    assert re.search(r"(│  |   )(├─|└─) finanzen/obligo#1", obligo)
    zeilen = text.splitlines()
    assert zeilen.index(zeile_mit(text, "handwerker/auftrag#1")) < zeilen.index(obligo)


def test_baum_weg_und_kette():
    p, _ = bis_schritt(1)
    text = baum(p.vorgaenge[1], p.welt)
    weg = zeile_mit(text, "Weg:")
    assert weg.startswith("Weg: Umzug · entscheidet Zentrale Planung")
    assert "450 €" in weg
    p, _ = bis_schritt(3)
    text = baum(p.vorgaenge[1], p.welt)
    assert zeile_mit(text, "Weg:").startswith("Weg: Reparatur jetzt")
    assert "sonst möglich: Storno-Angebot" in text
    assert "nächste Anreise 09.12." in zeile_mit(text, "Kette:")


def test_baum_frist_und_betrag():
    p, _ = bis_schritt(3)
    auftrag = zeile_mit(baum(p.vorgaenge[1], p.welt), "handwerker/auftrag#1")
    assert "bis 09:55" in auftrag
    assert "180 €" in auftrag


def test_baum_status_und_kuerzung():
    p, _ = bis_schritt(3)
    text = baum(p.vorgaenge[1], p.welt, fruehere=2)
    assert "zurückgezogen" in zeile_mit(text, "zentrale_planung/hold#1")
    assert "ausgeführt" in zeile_mit(text, "handwerker/auftrag#1")
    assert R1 not in text and "rsv-mini…" in text
    assert "Hinweis: 2 frühere Meldungen in dieser Wohnung" in text


def test_baum_nachtrag_schluessel():
    """Nachtrag-Schlüssel tragen zwei '#': '<eltern>/nachtrag#n' – der Baum hängt sie unter die Eltern."""
    from dataclasses import replace

    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    auftrag = v.tickets["handwerker/auftrag#1"]
    key = "handwerker/auftrag#1/nachtrag#1"
    soll = replace(auftrag.soll, schluessel=key, eltern="handwerker/auftrag#1", betrag_eur=150.0)
    v.tickets[key] = replace(auftrag, id=f"V1/{key}", soll=soll, status="wartet_freigabe",
                             freigabe_bei="lead_objektbetreuung")
    text = baum(v, p.welt)
    zeile = zeile_mit(text, "nachtrag#1")
    assert "handwerker/auftrag#1/nachtrag#1" in zeile and "wartet auf Freigabe (lead_objektbetreuung)" in zeile
    d = sichten.vorgang_daten(p, 1)
    knoten = next(x for x in sichten.alle_tickets(d["tickets"]) if x["id"] == f"V1/{key}")
    assert knoten["tiefe"] == 1 and knoten["eltern"] == "V1/handwerker/auftrag#1"
    assert d["freigaben_offen"][0]["ticket_id"] == f"V1/{key}"
    assert d["freigaben_offen"][0]["betrag_eur"] == 150.0


def test_finanzen_summen():
    p = dusche_lauf(neu(), pruefen=False)
    text = finanzen(p.finanzbuch, 1)
    assert "zugesagt 180" in text
    assert "gebucht 95" in text
    assert "V2/" not in text


def test_lager_und_abteilung_und_gast_text():
    p = dusche_lauf(neu(), pruefen=False)
    assert "Mischbatterie: 1" in sichten.lager(p.lager)
    assert "entnahme" in sichten.lager(p.lager)
    hw = sichten.abteilung("handwerker", p.vorgaenge)
    assert "V1/handwerker/auftrag#1" in hw and "V2/handwerker/auftrag#1" in hw
    zp = sichten.abteilung("zentrale_planung", p.vorgaenge)
    assert "hold" not in zp                      # zurückgezogen
    g = sichten.gast(R1, p.aw)
    assert "09:00" in g and len(g.splitlines()) == 1 + len(p.aw.gast_nachrichten[R1])


def test_wohnung_text():
    p = dusche_lauf(neu(), pruefen=False)
    text = sichten.wohnung(M1, p)
    assert "Musterhof 1" in text and "V1" in text and "Buchungskette" in text


# ---------------------------------------------------------------------------------- Daten (JSON, §5)

VORGANG_FELDER = {"id", "titel", "fallart", "objekt", "status", "stufe", "runde", "wohnung", "gast",
                  "dringlichkeit", "weg", "kette", "faktenblatt", "tickets", "freigaben_offen", "finanzen",
                  "tagebuch", "protokoll"}
TICKET_FELDER = {"id", "abteilung", "an", "aktion", "ergebnis", "frist", "status", "arbeitsstand", "rueckbau",
                 "grund", "betrag_eur", "freigabe", "geaendert", "kinder", "eltern", "tiefe"}


def test_vorgang_daten_form():
    p, _ = bis_schritt(3)
    d = sichten.vorgang_daten(p, 1)
    json.dumps(d)
    assert VORGANG_FELDER <= set(d)
    assert d["titel"] == "Dusche defekt"
    assert d["wohnung"] == {"id": M1, "name": "Musterhof 1", "haus": p.welt.wohnung(M1).haus}
    assert d["gast"]["reservierung_id"] == R1
    assert d["dringlichkeit"]["reparatur"] == "dringend" and d["dringlichkeit"]["gast"] == "hoch"
    assert d["dringlichkeit"]["grund"].startswith("dringend, weil:")
    w = d["weg"]
    assert (w["aktuell"], w["vorher"], w["entscheider"]) == ("reparatur_jetzt", "umzug", "lead_objektbetreuung")
    assert [x["nach"] for x in w["verlauf"]] == ["umzug", "reparatur_jetzt"]
    karte = {k["weg"]: k for k in w["kostenkarte"]}
    assert karte["reparatur_jetzt"]["gewaehlt"] and karte["reparatur_jetzt"]["betrag_eur"] == 180
    assert "storno_angebot" in karte                         # Vertrag §5: storno → storno_angebot
    assert d["kostenkarte"] == w["kostenkarte"]
    assert d["kette"]["naechste_anreise"] == "2026-12-09" and d["kette"]["anreise_gefaehrdet"] is False
    alle = {x["id"]: x for x in sichten.alle_tickets(d["tickets"])}
    for x in alle.values():
        assert TICKET_FELDER <= set(x), x["id"]
    auftrag = alle["V1/handwerker/auftrag#1"]
    assert auftrag["status"] == "ausgefuehrt" and auftrag["betrag_eur"] == 180 and auftrag["tiefe"] == 0
    assert auftrag["frist"] == "2026-12-03T09:55:00+01:00" and auftrag["geaendert"] is True
    obligo = next(k for k in auftrag["kinder"] if k["id"] == "V1/finanzen/obligo#1")
    assert obligo["tiefe"] == 1 and obligo["eltern"] == "V1/handwerker/auftrag#1" and obligo["aktion"] == "buchung"
    hold = alle["V1/zentrale_planung/hold#1"]
    assert hold["status"] == "zurueckgezogen" and hold["grund"] == "Weg wechselt auf Reparatur jetzt"
    assert hold["rueckbau"] == "fertig" and auftrag["rueckbau"] is None
    assert d["finanzen"]["zugesagt_eur"] == 180
    assert d["tagebuch"][0]["fakt"] == "defekt" and d["tagebuch"][0]["wirkung"] == "uebernommen"
    assert d["freigaben_offen"] == []
    assert d["protokoll"][0].startswith("09:00  ZUORDNEN")


def test_vorgaenge_liste_und_abteilung():
    p, _ = bis_schritt(3)
    liste = sichten.vorgaenge_liste(p)
    json.dumps(liste)
    assert [x["id"] for x in liste] == [1, 2]
    assert set(liste[0]) == {"id", "titel", "fallart", "objekt", "status", "stufe", "wohnung", "gast",
                             "dringlichkeit", "weg", "offene_tickets", "freigaben_offen"}
    assert liste[0]["weg"] == {"aktuell": "reparatur_jetzt"}
    assert liste[0]["offene_tickets"] >= 1
    hw = sichten.abteilung_daten(p, "handwerker")
    json.dumps(hw)
    assert {x["vorgang_id"] for x in hw} == {1, 2}
    assert all(x["abteilung"] == "handwerker" or x["an"] == "handwerker" for x in hw)
    assert hw[0]["vorgang_titel"]


def test_gast_daten_ohne_interna():
    p = dusche_lauf(neu(), pruefen=False)
    g = sichten.gast_daten(p, R1)
    text = json.dumps(g, ensure_ascii=False)
    assert set(g) == {"reservierung_id", "vorgaenge", "nachrichten"}
    assert g["vorgaenge"] == [{"titel": "Dusche defekt", "status": "erledigt", "naechster_schritt": "Erledigt.",
                               "naechstes_update": None}]
    assert len(g["nachrichten"]) == len(p.aw.gast_nachrichten[R1])
    assert set(g["nachrichten"][0]) == {"zeit", "text", "version", "ticket", "gesendet_um"}
    for verboten in ("handwerker", "finanzen", "gaestekommunikation", "zentrale_planung", "€", "betrag"):
        assert verboten not in text


def test_finanzen_lager_protokoll_daten():
    p = dusche_lauf(neu(), pruefen=False)
    f = sichten.finanzen_daten(p)
    json.dumps(f)
    je = {x["vorgang_id"]: x for x in f["je_vorgang"]}
    assert (je[1]["zugesagt_eur"], je[1]["gebucht_eur"]) == (180, 95)
    assert f["summe"] == {"zugesagt_eur": 360, "gebucht_eur": 95}
    assert any(b["art"] == "gutschrift" and b["bezug"] for b in f["buchungen"])
    lg = sichten.lager_daten(p)
    json.dumps(lg)
    assert lg["bestand"]["Mischbatterie"] == 1
    assert lg["bewegungen"][0]["vorgang_id"] == 1 and lg["bewegungen"][0]["art"] == "entnahme"
    pr = sichten.protokoll_daten(p, 79)
    json.dumps(pr)
    assert [z["nr"] for z in pr["zeilen"]] == list(range(79, len(p.protokoll.zeilen) + 1))
    assert pr["naechste"] == len(p.protokoll.zeilen) + 1
    assert pr["zeilen"][-1]["art"] == "ABSCHLUSS" and pr["zeilen"][-1]["vorgang_id"] == 1
    assert sichten.waechter_daten(p) == []


def test_kein_code_im_klartext():
    p, _ = bis_schritt(1)
    sag(p, "2026-12-03T09:05", "gast", "Der Code 482913 geht nicht", {"meldungen": [["antwort", "482913"]]},
        vorgang=1)
    gesamt = json.dumps([sichten.vorgang_daten(p, 1), sichten.protokoll_daten(p), sichten.gast_daten(p, R1)],
                        ensure_ascii=False)
    assert "482913" not in gesamt
    assert "482913" not in baum(p.vorgaenge[1], p.welt)
    # Seit Task 23 (R54) maskiert zahlenschutz mit Token "[geheim:<4 Buchstaben>]".
    s = sichten.sauber("Code {geheim:ab12} und 1234#")
    assert s.startswith("Code [geheim] und [geheim:") and "1234" not in s


# ---------------------------------------------------------------------------------- T15b

def test_stufe_aus_fakten():
    """Ohne gepflegtes `v.stufe` leitet `stufe_von` die Stufe aus Fakten und Status ab."""
    p, _ = bis_schritt(3)
    v = p.vorgaenge[1]
    assert v.stufe == 0 and sichten.stufe_von(v) == 0
    p.fakt(1, "symptom_beendet", "ja", rolle="gast", absender="Gast")
    assert sichten.stufe_von(v) == 1
    p.fakt(1, "funktion_ok", "ja", rolle="handwerker", absender="Installateur")
    assert sichten.stufe_von(v) == 2
    p.fakt(1, "nachweis", "Foto", rolle="handwerker", absender="Installateur")
    assert sichten.stufe_von(v) == 3
    assert sichten.vorgang_daten(p, 1)["stufe"] == 3
    assert sichten.vorgaenge_liste(p)[0]["stufe"] == 3


def test_stufe_defekt_nein_abteilung_und_abschluss():
    p, _ = bis_schritt(3)
    v = p.vorgaenge[1]
    p.vorspulen(t("2026-12-03T12:00"))
    p.fakt(1, "defekt", "nein", rolle="handwerker", absender="Installateur")
    # Abteilung meldet behoben: Stufen 1–3; Behoben-Nachricht gesendet bzw. gelöst: 4
    assert v.status == "geloest"
    assert sichten.stufe_von(v) == 4
    p.vorspulen(t("2026-12-03T12:30"))
    sag(p, "2026-12-03T12:30", "gast", "Dusche läuft, danke", {"meldungen": [["gast_bestaetigt", "ja"]]},
        vorgang=1)
    assert v.status == "erledigt" and sichten.stufe_von(v) == 5


def test_stufe_gepflegt_gewinnt():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    v.stufe = 2
    assert sichten.stufe_von(v) == 2 and sichten.vorgang_daten(p, 1)["stufe"] == 2


def test_stufe_ohne_behoben_nachricht_bleibt_3():
    p, _ = bis_schritt(3)
    v = p.vorgaenge[1]
    p.fakt(1, "funktion_ok", "ja", rolle="handwerker", absender="Installateur")
    p.fakt(1, "nachweis", "Foto", rolle="handwerker", absender="Installateur")
    assert v.status == "offen" and sichten.stufe_von(v) == 3


def test_entscheider_als_rolle():
    p, _ = bis_schritt(1)
    w = sichten.vorgang_daten(p, 1)["weg"]
    assert w["entscheider"] == "zentrale_planung"
    p, _ = bis_schritt(3)
    w = sichten.vorgang_daten(p, 1)["weg"]
    karte = {k["weg"]: k["entscheider"] for k in w["kostenkarte"]}
    assert karte["reparatur_jetzt"] == "lead_objektbetreuung"
    assert set(karte.values()) <= {"lead_objektbetreuung", "zentrale_planung", "lead_gaesteservice"}
    assert w["verlauf"][-1]["entscheider"] == "lead_objektbetreuung"
    assert sichten.entscheider_json("gaesteservice") == "lead_gaesteservice"
    assert sichten.entscheider_json(None) is None
    # Textbaum bleibt bei Anzeigenamen
    assert "entscheidet Objektbetreuung" in baum(p.vorgaenge[1], p.welt)


def test_jahreszahlen_maskiert_daten_bleiben():
    """Sicherheit vor Lesbarkeit: allein stehende Jahreszahlen werden maskiert, nur
    vollständige Datumsangaben bleiben (geheim.schutz)."""
    s = sichten.sauber("Mischbatterie zuletzt 2024 getauscht")
    assert "2024" not in s and s.startswith("Mischbatterie zuletzt [geheim:")
    for text, code in (("Der Code lautet 1987", "1987"), ("Code ist 2019", "2019"),
                       ("Keybox code is 2045", "2045"), ("Code 4711", "4711"), ("2010#", "2010")):
        assert code not in sichten.sauber(text), text
    assert sichten.sauber("Termin 2026-12-03 um 09:40") == "Termin 2026-12-03 um 09:40"
    assert sichten.sauber("ab 2026-12-03T09:40:00+01:00") == "ab 2026-12-03T09:40:00+01:00"
    assert sichten.sauber("am 03.12.2026") == "am 03.12.2026"


def test_jahreszahl_im_faktenblatt_und_tagebuch():
    p, _ = bis_schritt(1)
    v = p.vorgaenge[1]
    p.fakt(1, "dauer_bis", "2026-12-05, Teil von 2024, Code 4711", rolle="handwerker", absender="X")
    v.faktenblatt = {"hinweise": ["Mischbatterie zuletzt 2024 getauscht", "Code 4711", "Termin 2026-12-05"]}
    d = sichten.vorgang_daten(p, 1)
    assert "Termin 2026-12-05" in d["faktenblatt"]
    assert not any("4711" in x or "2024" in x for x in d["faktenblatt"])
    wert = next(e["wert"] for e in d["tagebuch"] if e["fakt"] == "dauer_bis")
    assert wert.startswith("2026-12-05, Teil von [geheim:") and "4711" not in wert and "2024" not in wert


def test_gast_nachrichten_ticket_und_sendezeit():
    p = dusche_lauf(neu(), pruefen=False)
    g = sichten.gast_daten(p, R1)
    n = {x["ticket"]: x for x in g["nachrichten"]}
    assert f"{R1}/behoben#1.v1" in n
    assert f"{R1}/umzug_geplant#1.v1" in n
    assert n[f"{R1}/behoben#1.v1"]["gesendet_um"] == "2026-12-03T12:00:00+01:00"
    for x in g["nachrichten"]:
        assert x["gesendet_um"] == x["zeit"]
        assert not x["ticket"].startswith("V") and "gaestekommunikation" not in x["ticket"]
        assert x["ticket"].endswith(f".v{x['version']}")


def test_gast_ticket_kurz():
    assert sichten.gast_ticket(f"V1/gaestekommunikation/info/{R1}/behoben#1", 1) == f"{R1}/behoben#1.v1"
    assert sichten.gast_ticket(f"V1/gaestekommunikation/info/{R1}/umzug_geplant#1.cd6264", 2) == \
        f"{R1}/umzug_geplant#1.v2"
    assert sichten.gast_ticket(f"V3/gaestekommunikation/angebot/{R1}#2", 1) == f"angebot/{R1}#2.v1"
    assert sichten.gast_ticket(None, 1) is None


def test_vorgang_status_doku():
    assert "offen | geloest | erledigt" in sichten.vorgang_daten.__doc__
