"""Task 25: Faktenblatt (Spec §17.3, R35). Nur strukturierte Daten, Texte geschützt."""
import json

from pipeline import eingang, fakten, praedikat
from pipeline.kern import bauen
from tests.conftest import M1, N1, R1, R8, t

SCHLUESSEL = {"ausstattung", "auftraege", "wissen", "gespraech", "schloesser", "belegung", "stammdaten",
              "zustaendige", "mails"}


def _ohne_job_ids(blatt: dict) -> dict:
    """Auftrags-IDs sind Kennungen des Reinigungssystems (Ziffern), keine Codes."""
    kopie = json.loads(json.dumps(blatt, default=str))
    for a in kopie["auftraege"]:
        a.pop("job")
    for b in kopie["belegung"].values():
        for r in b["reinigungen"]:
            r.pop("job")
    return kopie


def test_faktenblatt_washer():
    p = bauen("mini", t("2026-12-03T09:00"), stufe2=False)
    p.einliefern(eingang.nachricht(
        t("2026-12-03T09:00"), "gast", "Gast", "Die Waschmaschine geht nicht.", p.welt,
        reservierung=R1,
        verstanden={"probleme": [{"fallart": "defekt", "symptom": "geraet_defekt",
                                  "objekt": "geraet:Washing machine",
                                  "meldungen": [["defekt", "ja"]]}]}))
    v = p.vorgaenge[1]
    blatt = v.faktenblatt
    assert set(blatt) == SCHLUESSEL
    waschmaschine = [a for a in blatt["ausstattung"] if a["name"] == "Washing machine"]
    assert waschmaschine and waschmaschine[0]["status"] == "out_of_order"
    assert waschmaschine[0]["wohnung"] == M1
    offen = [a for a in blatt["auftraege"] if a["offen"] and a["art"] == "maintenance"]
    assert len(offen) == 1 and offen[0]["geplant"] is None
    assert any(e["ki_erlaubt"] for e in blatt["wissen"])
    assert blatt["belegung"][M1]["anwesend"] == R1
    assert blatt["zustaendige"]["gewerk"] == "geraete"
    assert blatt["gespraech"]                       # R1 hat einen Verlauf
    assert praedikat.ziffern_verstoesse(json.dumps(_ohne_job_ids(blatt), ensure_ascii=False)) == []


def test_faktenblatt_schuetzt_codes():
    p = bauen("mini", t("2026-11-28T10:00"), stufe2=False)
    p.einliefern(eingang.nachricht(
        t("2026-11-28T16:00"), "gast", "Gast", "Ich komme nicht rein.", p.welt, reservierung=R8,
        verstanden={"probleme": [{"fallart": "zugang", "symptom": "zugang_fehlgeschlagen",
                                  "objekt": "zugang:apartment_door",
                                  "meldungen": [["defekt", "ja"]]}]}))
    blatt = p.vorgaenge[1].faktenblatt
    text = json.dumps(_ohne_job_ids(blatt), ensure_ascii=False)
    assert "2222" not in text                       # Wissen K1 nennt einen Box-Code
    assert "[geheim:" in text
    assert blatt["schloesser"][0]["akku"] == 9 and blatt["schloesser"][0]["wohnung"] == N1


def test_abrufen_ohne_quellen():
    """Kontext ohne Bücher (alte Tests): leeres, aber vollständiges Blatt."""
    from pipeline.modell import Vorgang
    from pipeline.workflows.kontext import Kontext

    p = bauen("mini", t("2026-12-03T09:00"), stufe2=False)
    v = Vorgang(id=1, fallart="defekt", symptom=None, wohnung_ids=[M1], haus_id="",
                eroeffnet_um=t("2026-12-03T09:00"))
    k = Kontext(welt=p.welt, kalender=p.kalender, preise={}, jetzt=t("2026-12-03T09:00"),
                vorgaenge={})
    blatt = fakten.abrufen(v, k)
    assert set(blatt) == SCHLUESSEL
    assert blatt["auftraege"]                       # aus der Welt
    assert blatt["mails"] == []
