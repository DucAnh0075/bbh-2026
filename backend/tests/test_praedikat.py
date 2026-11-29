"""Task 41: Prädikate, bedingte Ereignisse, Prüfpunkte (Spec §34, R49, R50).

Alle Daten sind Miniwelt-Daten (erfunden); kein Text aus dem Paket.
"""
import copy

import pytest

from pipeline import geheim, praedikat, szenario
from tests.conftest import R1, R17, t

AKT1 = "2026-12-03T09:00"


def _dusche_akt1():
    """Szenario „dusche“ nur mit Akt 1 (Gast meldet die kaputte Dusche, Umzug angeboten)."""
    sz = copy.deepcopy(szenario.laden("dusche"))
    sz["schritte"] = sz["schritte"][:1]
    return sz


def _lauf(extra: list[dict]):
    sz = _dusche_akt1()
    sz["schritte"] += extra
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    return p


def _szenario_zeilen(p):
    return [z.text for z in p.protokoll.zeilen if z.art == "SZENARIO"]


def test_ticket_praedikat():
    p = _lauf([])
    ok, grund = praedikat.pruefen(
        {"ticket": {"schluessel_beginnt": "zentrale_planung/hold", "status": ["ausgefuehrt"]}}, p, p.welt)
    assert ok, grund
    ok, _ = praedikat.pruefen(
        {"ticket": {"schluessel_beginnt": "zentrale_planung/hold", "status": ["erledigt"]}}, p, p.welt)
    assert not ok
    ok, _ = praedikat.pruefen({"kein": {"ticket": {"schluessel_beginnt": "gibt_es_nicht/"}}}, p, p.welt)
    assert ok


def test_vorgang_und_fakt_praedikat():
    p = _lauf([])
    assert praedikat.pruefen({"vorgang": {"wohnung": "S14", "fallart": "defekt", "status": ["offen"]}},
                             p, p.welt)[0]
    assert praedikat.pruefen({"fakt": {"wohnung": "S14", "fakt": "defekt", "wert": "ja"}}, p, p.welt)[0]
    assert not praedikat.pruefen({"fakt": {"wohnung": "S14", "fakt": "defekt", "wert": "nein"}},
                                 p, p.welt)[0]
    assert praedikat.pruefen({"alle": [{"vorgang": {"wohnung": "S14"}},
                                       {"eines": [{"kein": {"vorgang": {"wohnung": "S14"}}},
                                                  {"protokoll": {"art": "EINGANG"}}]}]}, p, p.welt)[0]


def test_protokoll_mit_laufzeitwert():
    p = _lauf([])
    name = p.welt.wohnung(p.welt.aufloesen("S14", "wohnung")).name
    p.protokoll.schreiben("SZENARIO", f"Merker {name}")
    assert praedikat.pruefen({"protokoll": {"art": "SZENARIO", "enthaelt": "Merker {name:S14}",
                                            "anzahl": 1}}, p, p.welt)[0]
    assert not praedikat.pruefen({"protokoll": {"art": "SZENARIO", "enthaelt": "Merker {name:S14}",
                                                "anzahl": 2}}, p, p.welt)[0]


def test_wenn_nicht_ueberspringt():
    p = _lauf([])
    assert praedikat.pruefen({"nachricht": {"res": "S14"}}, p, p.welt)[0], "Akt 1 schreibt dem Gast"
    vorher = len(p.verarbeitet)

    sz = _dusche_akt1()
    sz["schritte"].append({
        "zeit": "2026-12-03T09:20", "schluessel": "S14#9", "als": "gast", "absender": "Gast",
        "reservierung": "S14", "vorgang": 1, "text": "Hallo? Niemand meldet sich.",
        "wenn_nicht": {"nachricht": {"res": "S14"}},
    })
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    zeilen = _szenario_zeilen(p)
    assert any(z.startswith("S14#9 übersprungen: ") for z in zeilen), zeilen
    assert len(p.verarbeitet) == vorher          # Signal nicht eingeliefert

    # `wenn` mit erfüllter Bedingung liefert ein
    sz["schritte"][-1] = {**sz["schritte"][-1], "wenn": {"nachricht": {"res": "S14"}}}
    del sz["schritte"][-1]["wenn_nicht"]
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    assert len(p.verarbeitet) == vorher + 1


def test_pruefpunkt_ids():
    p = _lauf([
        {"pruefe": {"id": "S14#D1", "ausdruck": {"ticket": {"schluessel_beginnt": "zentrale_planung/hold"}}}},
        {"zeit": "2026-12-03T09:05",
         "pruefe": {"id": "S14#D2", "ausdruck": {"vorgang": {"wohnung": "S14", "weg": "gibt_es_nicht"}}}},
    ])
    assert set(p.pruefpunkte) == {"S14#D1", "S14#D2"}
    assert p.pruefpunkte["S14#D1"][0] is True
    assert p.pruefpunkte["S14#D2"][0] is False
    assert p.pruefpunkte["S14#D2"][1]


def test_paket_selektor_verlauf():
    sz = {"name": "t", "start": "2026-11-10T08:00", "stufe2": False, "schritte": [
        {"verlauf": {"situation": "S12", "index": 1},
         "verstanden": {"fallart": "kein_vorgang"}},
    ]}
    p = szenario.pipeline_fuer(sz, "mini")
    gesehen = []
    szenario.abspielen(sz, p, lambda s, z: gesehen.append(z))
    signal = szenario.letztes_signal(p)
    assert signal.rolle == "team"
    assert signal.zeit == t("2026-11-12T12:45")
    assert signal.reservierung_id == R17
    assert any(z.art == "EINGANG" for z in gesehen[0])


def test_verlauf_vorherige_reservierung(welt):
    # S14 → R1 in Wohnung M1; die Buchung davor ist R2, davor R17
    assert szenario.reservierung_von(welt, {"vorher": "S14", "n": 1}) == "rsv-mini00000002"
    assert szenario.reservierung_von(welt, {"vorher": "S14", "n": 2}) == R17
    assert szenario.reservierung_von(welt, "S14") == R1
    assert szenario.reservierung_von(welt, None, situation="S12") == R17


def test_annahme_schritt():
    p = _lauf([{
        "zeit": "2026-12-03T09:10", "annahme": True, "titel": "Gast sagt ja",
        "als": "gast", "absender": "Gast", "reservierung": "S14", "vorgang": 1,
        "text": "Ja, gern.", "verstanden": {"meldungen": [["umzug_zustimmung", "ja"]]},
    }])
    assert "Annahme: Gast sagt ja" in _szenario_zeilen(p)
    assert praedikat.pruefen({"fakt": {"wohnung": "S14", "fakt": "umzug_zustimmung", "wert": "ja"}},
                             p, p.welt)[0]


def test_vorlauf_ohne_modul_schreibt_zeile(monkeypatch):
    import sys

    import pipeline
    monkeypatch.setitem(sys.modules, "pipeline.vorlauf", None)   # Import schlägt fehl
    monkeypatch.delattr(pipeline, "vorlauf", raising=False)      # T25 legt das Modul an
    p = _lauf([{"vorlauf": True}])
    assert "vorlauf nicht verfügbar" in _szenario_zeilen(p)


def test_geheim_sauber():
    p = _lauf([])
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund
    # Ticket-Schlüssel, IDs, ISO-Zeiten, Datum und Uhrzeit sind keine Codes
    for erlaubt in ("V1/zentrale_planung/hold/rsv-mini00000001#1", "2026-12-03T09:00:00+01:00",
                    "am 03.12.2026 um 09:00", "Token [geheim:abcd]", "95,00 €", "1234,50 EUR",
                    "unt-mini00000001", "rsv-mini00000001", "chat-1a2b3c4d5e", "chat-1234567890",
                    "mail-mini-0001", "waechter-akku-sml-mini00000n1", "kne-mini00000001"):
        assert praedikat.ziffern_verstoesse(erlaubt) == [], erlaubt
    for verboten in ("Code 4711", "Der Code ist 12345678.", "Fach 9182#",
                     "PIN-4711", "Code-4711", "Keybox_9182", "pin-4711", "1234,56",
                     "12:3456", "03.12.20264711", "2026-12-034711"):
        assert praedikat.ziffern_verstoesse(verboten), verboten
    p.protokoll.schreiben("SZENARIO", "Code 4711")
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert not ok and "4711" not in grund


def test_unbekannte_form():
    p = _lauf([])
    with pytest.raises(ValueError):
        praedikat.pruefen({"quatsch": 1}, p, p.welt)


def test_szenario_start_vergisst_geheimnisse():
    geheim.registrieren(["Abc123xyz"])
    sz = _dusche_akt1()
    szenario.pipeline_fuer(sz, "mini")
    assert geheim.schutz("Abc123xyz") == "Abc123xyz"


def test_dusche_ganz_geheim_sauber():
    sz = szenario.laden("dusche")
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    assert praedikat.pruefen({"geheim_sauber": True}, p, p.welt) == (True, "kein Code im Klartext")


def test_geheim_sauber_auftrags_ids():
    """K5: Auftrags-IDs der Welt (jobId) sind Kennungen, kein Code; andere Ziffern bleiben Verstoß."""
    p = _lauf([])
    job = p.welt.auftraege[0]["id"]
    assert praedikat.ziffern_verstoesse(f"Auftrag {job}", frozenset({job})) == []
    assert praedikat.ziffern_verstoesse(f"Auftrag {job}")
    assert praedikat.ziffern_verstoesse("Code 4711", frozenset({job}))
    p.protokoll.schreiben("SZENARIO", f"Auftrag {job}")
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund
