"""Task 49: Ein Samstag (`szenarien/paket/tag.json`, Spec §34 `paket_tag`).

Alle 14 Situationen laufen zeitlich sortiert auf EINER Pipeline mit einem gemeinsamen Vorlauf.
Prüft alle aktiven `TAG:`-Prüfpunkte, Querwirkungen (Hold/S07#2, bedingte Ereignisse) und
`geheim_sauber` über den ganzen Tag.
"""
import json

import pytest

from pipeline import praedikat, szenario
from pipeline.einstellungen import REPO

TAG = REPO / "szenarien" / "paket" / "tag.json"


def _daten() -> dict:
    return json.loads(TAG.read_text(encoding="utf-8")) if TAG.exists() else {"schritte": []}


def tag_pruefpunkte() -> list[str]:
    return [s["pruefe"]["id"] for s in _daten().get("schritte", []) if "pruefe" in s]


def tag_offen() -> dict[str, str]:
    return {s["pruefe"]["id"]: s["offen"]
            for s in _daten().get("schritte", []) if "pruefe" in s and s.get("offen")}


_CACHE: dict[str, object] = {}


def _lauf():
    if "p" not in _CACHE:
        sz = _daten()
        p = szenario.pipeline_fuer(sz, "paket")
        szenario.abspielen(sz, p)
        _CACHE["p"] = p
    return _CACHE["p"]


@pytest.mark.paket
def test_ein_samstag():
    """Ein Samstag läuft komplett durch, ist geheim_sauber und erfüllt die Querwirkungen."""
    p = _lauf()
    assert len(p.vorgaenge) >= 20
    ok, grund = praedikat.pruefen({"geheim_sauber": {}}, p, p.welt)
    assert ok, grund
    for qid in ("TAG:QUER#S11-S07#2", "TAG:QUER#BEDINGT", "TAG:QUER#GEHEIM"):
        assert qid in p.pruefpunkte, f"Querwirkung {qid} fehlt"
        q_ok, q_grund = p.pruefpunkte[qid]
        assert q_ok, f"{qid}: {q_grund}"


@pytest.mark.paket
@pytest.mark.parametrize("pid", tag_pruefpunkte(), ids=tag_pruefpunkte())
def test_tag_pruefpunkt(pid, request):
    if grund := tag_offen().get(pid):
        request.node.add_marker(pytest.mark.xfail(reason=grund, strict=False))
    p = _lauf()
    assert pid in p.pruefpunkte, f"Prüfpunkt {pid} wurde in tag.json nicht erreicht"
    ok, begruendung = p.pruefpunkte[pid]
    assert ok, f"{pid}: {begruendung}"
