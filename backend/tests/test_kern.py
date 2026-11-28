"""Task 13: Kern (die eine Tür). Dusche in drei Akten und die Regeln aus Spec §3.

Abweichungen vom Brief-Text, die aus späteren verbindlichen Entscheidungen folgen:
- R10 (neu): `angebot`, `nachricht` und alle `buchung`/`lagerentnahme` sind endgültig,
  ausgeführt heißt erledigt. Angebot, Obligo, Ausgabe, Entnahme, Verrechnung und
  Gutschrift stehen deshalb direkt auf `erledigt` (Brief: `ausgefuehrt`), und ein
  versendetes Angebot wird bei einem Wegwechsel nicht mehr zurückgezogen.
- R40: nach der Behebung durch eine Abteilung `geloest`, erst die Bestätigung des Gastes
  macht `erledigt`. Entwarnt der Gast selbst (Defekt kam nur von ihm), sofort `erledigt`.
"""
from datetime import date
from pathlib import Path

import pytest

from pipeline import eingang
from pipeline.kern import bauen
from pipeline.ki import FesteKI
from pipeline.modell import Begruendung, Lagebeurteilung
from tests.conftest import M1, M2, M3, R1, R5, t

DATEN = Path(__file__).resolve().parent.parent / "beispieldaten"
DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


def neu(stufe2=False, ki=None, start="2026-12-03T08:55"):
    return bauen("mini", t(start), stufe2=stufe2, ki=ki)


def sag(p, zeit, rolle, text, verstanden, absender=None, **kw):
    p.vorspulen(t(zeit))
    if rolle == "gast":
        kw.setdefault("reservierung", R1)
    s = eingang.nachricht(t(zeit), rolle, absender or rolle.capitalize(), text, p.welt,
                          verstanden=verstanden, **kw)
    return p.einliefern(s)


def status(p, schluessel, v=1):
    return p.vorgaenge[v].tickets[schluessel].status


def arten(zeilen, art, vorgang=None):
    return [z for z in zeilen if z.art == art and (vorgang is None or z.vorgang_id == vorgang)]


def akt1(p):
    return sag(p, "2026-12-03T09:00", "gast", "Die Dusche ist kaputt.", DUSCHE)


def dusche_lauf(p, pruefen=True):
    """Die Demo aus Spec §8, Schritt für Schritt."""
    # 1. 09:00 Gast: Dusche kaputt
    akt1(p)
    v1 = p.vorgaenge[1]
    if pruefen:
        d = v1.dringlichkeit
        assert (d.reparatur, d.gast, d.ausweich_id) == ("mittel", "hoch", M2)
        assert v1.wert("weg") == "umzug"
        assert v1.weg.entscheider == "zentrale_planung"
        assert v1.weg.kosten == (("Hold blockiert Musterhof 2: 3 Nächte", 450.0),
                                 ("2 Reinigungen", 140.0))
        assert v1.kette.naechste_anreise == date(2026, 12, 9)
        assert status(p, "zentrale_planung/hold#1") == "ausgefuehrt"
        assert status(p, f"gaestekommunikation/angebot/{R1}#1") == "erledigt"   # R10 neu
        assert status(p, "handwerker/auftrag#1") == "ausgefuehrt"
        assert status(p, "finanzen/obligo#1") == "erledigt"                     # R10 neu
        assert p.finanzbuch.zugesagt(1) == 180
        assert p.kalender.belegung(M2, date(2026, 12, 3), date(2026, 12, 6)) == "Hold V1"
        assert len(p.aw.gast_nachrichten[R1]) == 1

    # 2. 09:10 Gast stimmt zu
    sag(p, "2026-12-03T09:10", "gast", "Ja, gern.", {"meldungen": [["umzug_zustimmung", "ja"]]},
        vorgang=1)
    if pruefen:
        assert v1.dringlichkeit.reparatur == "niedrig"
        assert status(p, f"gaestekommunikation/angebot/{R1}#1") == "erledigt"
        assert status(p, "reinigung/bezugscheck#1") == "ausgefuehrt"
        assert status(p, "zentrale_planung/umbuchung#1") == "offen"
        assert v1.tickets["handwerker/auftrag#1"].soll.frist == t("2026-12-09T12:00")
        assert v1.stand[("umzug_zustimmung", M2)] == "ja"

    # 3. 09:40 Scan in M2: Schaden
    p.vorspulen(t("2026-12-03T09:40"))
    for s in eingang.scan(DATEN / "scan_schaden.json", "S06", t("2026-12-03T09:40"), p.welt):
        p.einliefern(s)
    if pruefen:
        assert p.vorgaenge[2].wohnung_ids == [M2]
        d = v1.dringlichkeit
        assert d.reparatur == "dringend"
        assert v1.wert("weg") == "reparatur_jetzt"
        assert len(arten(p.protokoll.zeilen, "WEG", 1)) == 2
        assert d.grund.startswith(
            "dringend, weil: dusche_defekt ist Grundfunktion, kein Ausweich bis 06.12.")
        assert "Musterhof 2 eigener offener Vorgang V2" in d.grund
        for key in ("zentrale_planung/hold#1", "reinigung/bezugscheck#1",
                    "zentrale_planung/umbuchung#1"):
            assert status(p, key) == "zurueckgezogen", key
        auftrag = v1.tickets["handwerker/auftrag#1"]
        assert auftrag.status == "ausgefuehrt"
        assert auftrag.soll.frist == t("2026-12-03T09:55")
        assert p.kalender.belegung(M2, date(2026, 12, 3), date(2026, 12, 6)) is None
        assert status(p, f"gaestekommunikation/info/{R1}/umzug_abgesagt#1") == "erledigt"
        assert p.finanzbuch.zugesagt(1) == 180
        assert p.finanzbuch.zugesagt(2) == 180

    # 4. 10:20 Handwerker braucht eine Mischbatterie
    sag(p, "2026-12-03T10:20", "handwerker", "Brauche Mischbatterie",
        {"meldungen": [["teil_noetig", "Mischbatterie"]]}, vorgang=1)
    if pruefen:
        anfrage = v1.tickets["lager/anfrage/Mischbatterie#1"]
        assert anfrage.status == "ausgefuehrt"
        assert anfrage.soll.frist == t("2026-12-03T10:40")
        assert "handwerker/teilkauf/Mischbatterie#1" not in v1.tickets

    # 5. 10:40 Frist läuft ab
    p.vorspulen(t("2026-12-03T10:41"))
    if pruefen:
        assert status(p, "handwerker/teilkauf/Mischbatterie#1") == "ausgefuehrt"
        assert status(p, "finanzen/ausgabe/Mischbatterie#1") == "erledigt"     # R10 neu
        assert p.finanzbuch.gebucht(1) == 95

    # 6. 10:55 Handwerker: gekauft
    vorher = set(v1.tickets)
    sag(p, "2026-12-03T10:55", "handwerker", "Gekauft", {"meldungen": [["teil_gekauft", "ja"]]},
        vorgang=1)
    if pruefen:
        assert set(v1.tickets) == vorher

    # 7. 11:05 Lager: liegt seit gestern hier
    nachrichten = len(p.aw.gast_nachrichten[R1])
    sag(p, "2026-12-03T11:05", "lager", "Liegt seit gestern hier",
        {"meldungen": [["teil_im_lager", "ja", "Mischbatterie", "2026-12-02T12:00"]]},
        absender="Lager A", vorgang=1)
    if pruefen:
        assert status(p, "lager/anfrage/Mischbatterie#1") == "erledigt"
        assert status(p, "handwerker/rueckgabe/Mischbatterie#1") == "ausgefuehrt"
        assert status(p, "finanzen/gutschrift/Mischbatterie#1") == "offen"
        assert status(p, "lager/entnahme/Mischbatterie#1") == "erledigt"       # R10 neu
        assert status(p, "finanzen/verrechnung/Mischbatterie#1") == "erledigt"  # R10 neu
        assert p.lager.bestand("Mischbatterie") == 1
        assert p.finanzbuch.gebucht(1) == 190
        assert status(p, "handwerker/teilkauf/Mischbatterie#1") == "ausgefuehrt"
        assert len(p.aw.gast_nachrichten[R1]) == nachrichten
        assert any("gilt seit 02.12. 12:00" in z.text for z in arten(p.protokoll.zeilen, "FAKT"))

    # 8. 11:30 Rückgabe erledigt
    p.vorspulen(t("2026-12-03T11:30"))
    p.erledigt("V1/handwerker/rueckgabe/Mischbatterie#1", "Gutschrift erhalten")
    if pruefen:
        assert status(p, "finanzen/gutschrift/Mischbatterie#1") == "erledigt"  # R10 neu
        assert p.finanzbuch.gebucht(1) == 95

    # 9. 12:00 Handwerker: behoben → gelöst (R40)
    sag(p, "2026-12-03T12:00", "handwerker", "Behoben", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)
    if pruefen:
        assert v1.status == "geloest"
        for key in ("handwerker/auftrag#1", "finanzen/obligo#1",
                    "handwerker/teilkauf/Mischbatterie#1", "lager/entnahme/Mischbatterie#1"):
            assert status(p, key) == "erledigt", key
        assert p.finanzbuch.zugesagt(1) == 180
        assert p.finanzbuch.gebucht(1) == 95
        assert p.lager.bestand("Mischbatterie") == 1
        assert p.finanzbuch.ohne_original() == []
        assert p.vorgaenge[2].status == "offen"
        assert p.aw.gast_nachrichten[R1][-1]["ticket"] == f"V1/gaestekommunikation/info/{R1}/behoben#1"
        assert status(p, f"gaestekommunikation/nachfragen/{R1}#1") == "ausgefuehrt"
        assert len(arten(p.protokoll.zeilen, "GELÖST", 1)) == 1
        assert arten(p.protokoll.zeilen, "ABSCHLUSS", 1) == []

    # 10. 12:30 Gast bestätigt → erledigt (R40)
    sag(p, "2026-12-03T12:30", "gast", "Dusche läuft, danke",
        {"meldungen": [["gast_bestaetigt", "ja"]]}, vorgang=1)
    if pruefen:
        assert v1.status == "erledigt"
        assert status(p, f"gaestekommunikation/nachfragen/{R1}#1") == "erledigt"
        assert len(arten(p.protokoll.zeilen, "ABSCHLUSS", 1)) == 1
    return p


def test_dusche_drei_akte():
    dusche_lauf(neu())


def test_dusche_laeuft_ohne_ki():
    p = dusche_lauf(neu(stufe2=True, ki=None), pruefen=False)
    assert p.vorgaenge[1].status == "erledigt"


def test_doppeltes_signal():
    p = neu()
    s = eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "Dusche kaputt", p.welt,
                          reservierung=R1, verstanden=DUSCHE)
    p.vorspulen(t("2026-12-03T09:00"))
    p.einliefern(s)
    buchungen = len(p.finanzbuch.alle())
    zweite = p.einliefern(s)
    assert len(zweite) == 1
    assert zweite[0].art == "EINGANG" and "(bereits verarbeitet)" in zweite[0].text
    assert len(p.vorgaenge) == 1
    assert len(p.finanzbuch.alle()) == buchungen


def test_doppelklick_erledigt():
    p = neu()
    akt1(p)
    sag(p, "2026-12-03T10:20", "handwerker", "x", {"meldungen": [["teil_noetig", "Mischbatterie"]]},
        vorgang=1)
    sag(p, "2026-12-03T10:25", "handwerker", "x", {"meldungen": [["teil_gekauft", "ja"]]},
        vorgang=1)
    sag(p, "2026-12-03T11:05", "lager", "x", {"meldungen": [["teil_im_lager", "ja"]]}, vorgang=1)
    p.vorspulen(t("2026-12-03T11:30"))
    ticket = "V1/handwerker/rueckgabe/Mischbatterie#1"
    p.erledigt(ticket, "Gutschrift erhalten")
    zweite = p.erledigt(ticket, "Gutschrift erhalten")
    assert [z.art for z in zweite] == ["EINGANG"]
    assert sum(1 for b in p.finanzbuch.alle() if b.art == "gutschrift") == 1


def test_zeit_allein_aendert_nichts():
    p = neu()
    akt1(p)
    v1 = p.vorgaenge[1]
    start = len(p.protokoll.zeilen)
    p.durchrechnen(v1, p.uhr.jetzt())
    p.durchrechnen(v1, p.uhr.jetzt())
    neu_zeilen = p.protokoll.zeilen[start:]
    assert not [z for z in neu_zeilen if z.art in ("GEÄNDERT", "NEU", "ZURÜCK")]


def test_schweigen():
    p = neu()
    akt1(p)
    zeilen = p.vorspulen(t("2026-12-03T09:31"))
    assert p.vorgaenge[1].dringlichkeit.reparatur == "hoch"
    assert status(p, f"gaestekommunikation/nachfassen/{R1}#1") == "ausgefuehrt"
    assert len(arten(zeilen, "FRIST")) == 1


def test_doch_heile():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Fernseher kaputt",
        {"fallart": "defekt", "symptom": "geraet_defekt", "meldungen": [["defekt", "ja"]]})
    sag(p, "2026-12-03T09:20", "gast", "Geht doch", {"meldungen": [["defekt", "nein"]]}, vorgang=1)
    v = p.vorgaenge[1]
    assert status(p, "handwerker/auftrag#1") == "zurueckgezogen"
    assert p.finanzbuch.zugesagt(1) == 0
    assert len([b for b in p.finanzbuch.alle() if b.vorgang_id == 1]) == 2
    assert v.status == "erledigt"


def test_neue_runde():
    p = neu()
    akt1(p)
    sag(p, "2026-12-03T09:20", "handwerker", "Geht wieder", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)
    assert p.vorgaenge[1].status == "geloest"
    zeilen = sag(p, "2026-12-03T15:00", "gast", "Wieder kaputt", DUSCHE)
    v = p.vorgaenge[1]
    assert len(p.vorgaenge) == 1
    assert arten(zeilen, "WIEDER")
    assert v.runde == 2
    assert v.status == "offen"
    assert status(p, "handwerker/auftrag#2") == "ausgefuehrt"
    assert status(p, "handwerker/auftrag#1") == "erledigt"
    assert p.finanzbuch.zugesagt(1) == 360


def test_widerspruch_lager():
    p = neu()
    akt1(p)
    sag(p, "2026-12-03T10:20", "handwerker", "x", {"meldungen": [["teil_noetig", "Mischbatterie"]]},
        vorgang=1)
    sag(p, "2026-12-03T10:25", "lager", "ja", {"meldungen": [["teil_im_lager", "ja"]]},
        absender="Lager A", vorgang=1)
    zeilen = sag(p, "2026-12-03T10:30", "lager", "nein", {"meldungen": [["teil_im_lager", "nein"]]},
                 absender="Lager B", vorgang=1)
    assert p.vorgaenge[1].stand[("teil_im_lager", "Mischbatterie")] == "ja"
    assert len(arten(zeilen, "WIDERSPR")) == 1


def test_kalender_loest_neuberechnung_aus():
    p = neu()
    p.vorspulen(t("2026-12-03T08:56"))
    p.einliefern(eingang.kalender(t("2026-12-03T08:56"), "buchung", wohnung="S06",
                                  von=date(2026, 12, 4), bis=date(2026, 12, 6), welt=p.welt))
    akt1(p)
    v1 = p.vorgaenge[1]
    assert v1.dringlichkeit.reparatur == "dringend"
    assert "Musterhof 2 belegt ab 04.12." in v1.dringlichkeit.grund
    assert "Musterhof 3 belegt ab 05.12." in v1.dringlichkeit.grund
    p.vorspulen(t("2026-12-03T09:05"))
    p.einliefern(eingang.kalender(t("2026-12-03T09:05"), "storno", reservierung=R5, welt=p.welt))
    assert v1.dringlichkeit.ausweich_id == M3
    assert v1.dringlichkeit.reparatur == "mittel"
    assert status(p, "zentrale_planung/hold#1") == "ausgefuehrt"
    assert v1.tickets["handwerker/auftrag#1"].soll.frist == t("2026-12-03T18:00")


def test_buchung_auf_hold_wird_abgelehnt():
    p = neu()
    akt1(p)
    zeilen = p.einliefern(eingang.kalender(t("2026-12-03T09:05"), "buchung", wohnung=M2,
                                           von=date(2026, 12, 4), bis=date(2026, 12, 5)))
    assert len(arten(zeilen, "IGNORIERT")) == 1
    assert "Hold V1" in arten(zeilen, "IGNORIERT")[0].text


def test_externe_ursache():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Kein Internet",
        {"fallart": "defekt", "symptom": "kein_internet", "meldungen": [["defekt", "ja"]]})
    v = p.vorgaenge[1]
    assert v.wert("weg") == "reparatur_spaeter"
    assert status(p, "handwerker/auftrag#1") == "ausgefuehrt"
    assert p.finanzbuch.zugesagt(1) == 180
    sag(p, "2026-12-03T10:50", "objektbetreuung", "Störung beim Anbieter bis 13 Uhr",
        {"meldungen": [["ursache_extern", "anbieter"], ["dauer_bis", "13 Uhr"]]}, vorgang=1)
    assert v.wert("weg") == "extern"
    assert status(p, "handwerker/auftrag#1") == "zurueckgezogen"
    assert p.finanzbuch.zugesagt(1) == 0
    assert "13 Uhr" in p.aw.gast_nachrichten[R1][-1]["text"]
    sag(p, "2026-12-03T13:15", "gast", "Geht wieder", {"meldungen": [["defekt", "nein"]]}, vorgang=1)
    assert v.status == "erledigt"


def test_sicherheit_gast_entwarnt_nicht():
    p = neu()
    sag(p, "2026-12-03T09:00", "gast", "Therme Fehler",
        {"fallart": "defekt", "symptom": "therme_stoerung", "meldungen": [["defekt", "ja"]]})
    zeilen = sag(p, "2026-12-03T09:20", "gast", "Geht wieder", {"meldungen": [["defekt", "nein"]]},
                 vorgang=1)
    v = p.vorgaenge[1]
    assert v.stand[("defekt", M1)] == "ja"
    assert v.stand[("gast_meldet_behoben", M1)] == "ja"
    assert len(arten(zeilen, "WIDERSPR")) == 1
    # In der Miniwelt gibt es in Südstadt keinen Heizungsbetrieb (R42): der Auftrag geht an
    # die Objektbetreuung, einen Betrieb zu finden.
    auftraege = [t for k, t in v.tickets.items()
                 if t.soll.aktion == "auftrag" and k.endswith("#1") and "/info/" not in k]
    assert auftraege and all(t.status == "ausgefuehrt" for t in auftraege)
    assert v.status == "offen"


def test_mensch_waehlt_weg():
    p = neu()
    akt1(p)
    p.vorspulen(t("2026-12-03T09:05"))
    p.einliefern(eingang.fakt(t("2026-12-03T09:05"), 1, "weg", "reparatur_jetzt", "mensch", "Leitung"))
    v = p.vorgaenge[1]
    assert status(p, "zentrale_planung/hold#1") == "zurueckgezogen"
    # R10 neu: das Angebot ist versendet (endgültig) und bleibt erledigt; es fällt aus dem Soll.
    assert status(p, f"gaestekommunikation/angebot/{R1}#1") == "erledigt"
    assert f"gaestekommunikation/angebot/{R1}#1" not in p._letztes_soll[1]
    system_weg = [e for e in v.tagebuch if e.fakt == "weg" and e.rolle == "system"]
    assert len(system_weg) == 1
    assert v.wert("weg") == "reparatur_jetzt"
    assert status(p, f"gaestekommunikation/info/{R1}/umzug_abgesagt#1") == "erledigt"
    assert len(p.aw.gast_nachrichten[R1]) == 2
    assert p.aw.gast_nachrichten[R1][-1]["ticket"].endswith("/umzug_abgesagt#1")


def test_mensch_fakt_ueber_methode():
    p = neu()
    akt1(p)
    zeilen = p.fakt(1, "weg", "reparatur_jetzt", absender="Leitung")
    assert arten(zeilen, "FAKT")
    assert p.vorgaenge[1].geltend[("weg", "")].rolle == "mensch"


def test_nicht_verstanden():
    p = neu()
    p.vorspulen(t("2026-12-03T09:00"))
    p.einliefern(eingang.nachricht(t("2026-12-03T09:00"), "gast", "Gast", "Hallo??", p.welt))
    v = p.vorgaenge[1]
    assert v.fallart == "sonstiges"
    assert status(p, "gaestekommunikation/frage#1") == "ausgefuehrt"
    assert v.stand[("gast_unbekannt", "")] == "ja"


def test_zwei_probleme_eine_nachricht():
    p = neu()
    zwei = {"probleme": [
        {"fallart": "defekt", "symptom": "geraet_defekt", "objekt": "geraet:Washing machine",
         "meldungen": [["defekt", "ja"]]},
        {"fallart": "defekt", "symptom": "kein_zugang", "objekt": "zugang:garage",
         "meldungen": [["defekt", "ja"]]},
    ]}
    sag(p, "2026-12-03T09:00", "gast", "Waschmaschine kaputt und Garage geht nicht auf", zwei)
    assert len(p.vorgaenge) == 2
    v1, v2 = p.vorgaenge[1], p.vorgaenge[2]
    assert (v1.objekt, v2.objekt) == ("geraet:Washing machine", "zugang:garage")
    assert v1.geschichte == v2.geschichte == R1
    assert v1.stand[("defekt", "geraet:Washing machine")] == "ja"
    sag(p, "2026-12-03T10:00", "gast", "Waschmaschine geht wieder", {"probleme": [
        {"fallart": "defekt", "symptom": "geraet_defekt", "objekt": "geraet:Washing machine",
         "meldungen": [["defekt", "nein"]]}]})
    assert len(p.vorgaenge) == 2
    assert v1.status == "erledigt"
    assert v2.status == "offen"


def test_lage_hebt_an():
    ki = FesteKI(lagen={"dusche_defekt": Lagebeurteilung(
        "hoch", [Begruendung("Umzug nachts mit Baby nicht zumutbar", "nachts nicht umziehen")],
        [], "hoch")})
    p = neu(stufe2=True, ki=ki, start="2026-12-02T23:00")
    zeilen = sag(p, "2026-12-02T23:10", "gast",
                 "Die Dusche ist kaputt, wir können mit dem Baby nachts nicht umziehen.", DUSCHE)
    v = p.vorgaenge[1]
    assert v.dringlichkeit.reparatur == "hoch"
    assert len(arten(zeilen, "LAGE")) == 1
    assert v.wert("lage") and v.wert("lage_schluessel")
    p.durchrechnen(v, p.uhr.jetzt())
    assert len(ki.aufrufe) == 1


def test_lage_erfundenes_zitat():
    ki = FesteKI(lagen={"dusche_defekt": Lagebeurteilung(
        "hoch", [Begruendung("Kind krank", "das Kind hat Fieber")], [], "hoch")})
    p = neu(stufe2=True, ki=ki, start="2026-12-02T23:00")
    zeilen = sag(p, "2026-12-02T23:10", "gast",
                 "Die Dusche ist kaputt, wir können mit dem Baby nachts nicht umziehen.", DUSCHE)
    assert p.vorgaenge[1].dringlichkeit.reparatur == "mittel"
    assert len(arten(zeilen, "IGNORIERT")) == 1


def test_folgeaufgaben_und_fruehere_meldungen():
    p = neu()
    akt1(p)
    sag(p, "2026-12-03T09:20", "gast", "x", {"probleme": [
        {"fallart": "defekt", "symptom": "geraet_defekt", "objekt": "geraet:TV",
         "meldungen": [["defekt", "ja"]]}]})
    assert p.fruehere_meldungen(M1, ausser=1) == 1
    assert p.fruehere_meldungen(M1, ausser=99) == 2
    assert p.folgeaufgaben == []
    p.folgeaufgabe_erledigen("F1")   # unbekannt: kein Fehler


@pytest.mark.parametrize("bis", ["2026-12-03T08:50"])
def test_vorspulen_rueckwaerts_ohne_wirkung(bis):
    p = neu()
    p.vorspulen(t(bis))
    assert p.uhr.jetzt() == t("2026-12-03T08:55")


def test_bestaetigung_gilt_nur_fuer_ihre_runde():
    """R40, Review Focus 3/13: eine Bestätigung aus Runde 1 schließt Runde 2 nicht."""
    p = neu()
    akt1(p)
    sag(p, "2026-12-03T09:20", "handwerker", "Behoben", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)
    sag(p, "2026-12-03T09:30", "gast", "Läuft", {"meldungen": [["gast_bestaetigt", "ja"]]},
        vorgang=1)
    v = p.vorgaenge[1]
    assert v.status == "erledigt"
    sag(p, "2026-12-03T15:00", "gast", "Wieder kaputt", DUSCHE)
    assert (v.runde, v.status) == (2, "offen")
    sag(p, "2026-12-03T16:00", "handwerker", "Behoben", {"meldungen": [["defekt", "nein"]]},
        vorgang=1)
    assert v.status == "geloest"
    assert status(p, f"gaestekommunikation/nachfragen/{R1}#2") == "ausgefuehrt"
    sag(p, "2026-12-03T16:30", "gast", "Läuft wieder", {"meldungen": [["gast_bestaetigt", "ja"]]},
        vorgang=1)
    assert v.status == "erledigt"
    assert status(p, f"gaestekommunikation/nachfragen/{R1}#2") == "erledigt"


def test_gast_entwarnung_zaehlt_nicht_nach_abteilungs_befund():
    """R40: Das Nein des Gastes ersetzt die Bestätigung nur, wenn der Defekt in dieser Runde
    allein vom Gast kam."""
    from dataclasses import replace as ersetzen

    p = neu()
    akt1(p)
    v = p.vorgaenge[1]
    assert p._gast_bestaetigt(v) is False
    ja = v.geltend[("defekt", M1)]
    nein_gast = ersetzen(ja, nr=99, wert="nein", gemeldet_um=t("2026-12-03T09:30"))
    v.geltend[("defekt", M1)] = nein_gast
    assert p._gast_bestaetigt(v) is True
    v.tagebuch.append(ersetzen(ja, nr=98, rolle="handwerker", gemeldet_um=t("2026-12-03T09:10")))
    assert p._gast_bestaetigt(v) is False
