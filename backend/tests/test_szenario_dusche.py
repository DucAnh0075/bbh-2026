"""Task 14: Szenario-Läufer und Szenario „Dusche“ (Spec §8, §11, §13).

Das Szenario folgt `test_dusche_drei_akte` (Task 13) samt R40: Schritt 9 endet `geloest`,
Schritt 10 (Gast bestätigt) macht `erledigt`. Es läuft ohne KI (`stufe2: false`, Review Focus 6).
"""
import json

import pytest

from pipeline import szenario
from pipeline.einstellungen import REPO
from pipeline.ki import KeineKI
from tests.conftest import R1, t


def _lauf(welt_name, ki=None):
    sz = szenario.laden("dusche")
    p = szenario.pipeline_fuer(sz, welt_name, ki=ki)
    beobachtet: dict[int, dict] = {}

    def nach_schritt(schritt, zeilen):
        nr = len(beobachtet) + 1
        d = p.vorgaenge[1].dringlichkeit if 1 in p.vorgaenge else None
        beobachtet[nr] = {"reparatur": d.reparatur if d else None,
                          "ausweich_id": d.ausweich_id if d else None,
                          "grund": d.grund if d else "", "zeilen": list(zeilen),
                          "schritt": schritt}

    szenario.abspielen(sz, p, nach_schritt)
    return sz, p, beobachtet


def _gemeinsam(sz, p, beobachtet):
    assert len(beobachtet) == len(sz["schritte"])
    assert beobachtet[3]["reparatur"] == "dringend"
    assert p.finanzbuch.zugesagt(1) == 180
    assert p.finanzbuch.gebucht(1) == 95
    assert p.lager.bestand("Mischbatterie") == 1
    assert p.vorgaenge[1].status == "erledigt"
    assert p.vorgaenge[2].status == "offen"
    assert p.finanzbuch.ohne_original() == []


def test_dusche_miniwelt():
    sz, p, beobachtet = _lauf("mini")
    _gemeinsam(sz, p, beobachtet)
    # Ablauf wie in Task 13: Gast über S14 → R1, Umzug, dann Akt 2 und 3.
    assert p.vorgaenge[1].dringlichkeit is not None
    assert beobachtet[1]["reparatur"] == "mittel"
    assert any(z.art == "FRIST" for z in beobachtet[5]["zeilen"])
    assert any(z.art == "GELÖST" for z in beobachtet[9]["zeilen"])
    assert any(z.art == "ABSCHLUSS" for z in beobachtet[10]["zeilen"])
    assert p.vorgaenge[1].tickets[f"gaestekommunikation/nachfragen/{R1}#1"].status == "erledigt"


def test_dusche_mit_keine_ki():
    """Review Focus 6: Gemini kann die Hauptdemo nicht stoppen."""
    sz, p, beobachtet = _lauf("mini", ki=KeineKI())
    _gemeinsam(sz, p, beobachtet)


def test_dusche_titel_und_start():
    sz = szenario.laden("dusche")
    assert sz["stufe2"] is False
    assert sz["start"] == "2026-12-03T08:55"
    titel = [s["titel"] for s in sz["schritte"] if s.get("titel")]
    assert [x.split(":")[0] for x in titel] == ["Akt 1", "Akt 2", "Akt 3"]
    assert szenario.pipeline_fuer(sz, "mini").uhr.jetzt() == t("2026-12-03T08:55")


@pytest.mark.paket
def test_dusche_paket():
    sz, p, beobachtet = _lauf("paket")
    welt = p.welt
    ausweich = welt.aufloesen("S06", "wohnung")
    assert beobachtet[1]["ausweich_id"] == ausweich
    grund = beobachtet[3]["grund"]
    assert welt.wohnung(ausweich).name in grund
    assert "eigener offener Vorgang V2" in grund
    _gemeinsam(sz, p, beobachtet)


def test_szenario_datei_ohne_ids():
    text = (REPO / "szenarien" / "dusche.json").read_text(encoding="utf-8")
    assert "unt-" not in text
    assert "rsv-" not in text


# ---------- Formen des Läufers (R11, R50) ----------

def _sz(schritte, start="2026-12-03T08:55"):
    return {"name": "probe", "beschreibung": "", "start": start, "stufe2": False,
            "schritte": schritte}


DUSCHE = {"fallart": "defekt", "symptom": "dusche_defekt", "meldungen": [["defekt", "ja"]]}


def test_klick_loest_situationsnummer_auf():
    sz = _sz([
        {"zeit": "2026-12-03T09:00", "als": "gast", "text": "Dusche kaputt.",
         "reservierung": "S14", "verstanden": DUSCHE},
        {"zeit": "2026-12-03T09:05", "erledigt": "V1/gaestekommunikation/angebot/S14#1"},
    ])
    p = szenario.pipeline_fuer(sz, "mini")
    zeilen: list = []
    szenario.abspielen(sz, p, lambda s, z: zeilen.append(z))
    assert zeilen[1][0].art == "EINGANG"
    assert f"erledigt V1/gaestekommunikation/angebot/{R1}#1" in zeilen[1][0].text


def test_klick_id_aufloesen():
    from pipeline.welt import Welt
    from pipeline.einstellungen import MINIWELT
    welt = Welt(MINIWELT)
    assert szenario.ticket_id("V1/gaesteservice/erstattung/S14#1", welt) == \
        f"V1/gaesteservice/erstattung/{R1}#1"
    assert szenario.ticket_id("V1/gaestekommunikation/info/S14/behoben#1", welt) == \
        f"V1/gaestekommunikation/info/{R1}/behoben#1"
    assert szenario.ticket_id("V1/handwerker/auftrag#1", welt) == "V1/handwerker/auftrag#1"


def test_mail_braucht_verstanden():
    sz = _sz([{"zeit": "2026-12-03T09:00", "mail": 0, "als": "hausverwaltung"}])
    p = szenario.pipeline_fuer(sz, "mini")
    with pytest.raises(ValueError):
        szenario.abspielen(sz, p)


def test_mail_form():
    sz = _sz([{"zeit": "2026-12-03T09:00", "mail": 0, "als": "hausverwaltung",
               "verstanden": {"fallart": "kein_vorgang"}}])
    p = szenario.pipeline_fuer(sz, "mini")
    zeilen: list = []
    szenario.abspielen(sz, p, lambda s, z: zeilen.extend(z))
    eingang = [z for z in zeilen if z.art == "EINGANG"]
    assert eingang[0].text.startswith("mail von ")
    assert "(hausverwaltung)" in eingang[0].text


def test_uhr_und_annahme():
    sz = _sz([
        {"zeit": "2026-12-03T09:00", "als": "gast", "text": "Dusche kaputt.",
         "reservierung": "S14", "verstanden": DUSCHE},
        {"zeit": "2026-12-03T09:31", "uhr": True},
        {"zeit": "2026-12-03T09:40", "annahme": True, "als": "gast", "text": "Ja, gern.",
         "reservierung": "S14", "vorgang": 1,
         "verstanden": {"meldungen": [["umzug_zustimmung", "ja"]]}},
    ])
    p = szenario.pipeline_fuer(sz, "mini")
    gesehen: list = []
    szenario.abspielen(sz, p, lambda s, z: gesehen.append([x.art for x in z]))
    assert "FRIST" in gesehen[1]
    assert "SZENARIO" in gesehen[2]
    assert p.uhr.jetzt() == t("2026-12-03T09:40")


def test_unbekannte_form():
    sz = _sz([{"zeit": "2026-12-03T09:00", "quatsch": 1}])
    with pytest.raises(ValueError):
        szenario.abspielen(sz, szenario.pipeline_fuer(sz, "mini"))


def test_kalender_form():
    sz = _sz([{"zeit": "2026-12-03T08:56",
               "kalender": {"art": "buchung", "wohnung": "S06", "von": "2026-12-04",
                            "bis": "2026-12-06"}}])
    p = szenario.pipeline_fuer(sz, "mini")
    szenario.abspielen(sz, p)
    from datetime import date
    assert p.kalender.belegung(p.welt.aufloesen("S06", "wohnung"),
                               date(2026, 12, 4), date(2026, 12, 6)) is not None


def test_alle_szenario_dateien_sind_json():
    for datei in (REPO / "szenarien").glob("*.json"):
        json.loads(datei.read_text(encoding="utf-8"))
