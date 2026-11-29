"""Task 41: Prüfpunkte der Paket-Szenarien (Spec §34, R49).

Parametrisiert über alle `pruefe`-IDs aller `szenarien/paket/*.json`. Jede Datei wird je
Modul einmal abgespielt (Cache); erwartete Werte entstehen zur Laufzeit aus der Welt, hier
steht kein Text aus dem Paket.
"""
import json

import pytest

from pipeline import szenario
from pipeline.einstellungen import REPO

PAKET = REPO / "szenarien" / "paket"


def pruefpunkte() -> list[tuple[str, str]]:
    """(Prüfpunkt-ID, Szenario-Name) für alle `pruefe`-Schritte aller Paket-Szenarien."""
    punkte = []
    for datei in sorted(PAKET.glob("*.json")) if PAKET.is_dir() else []:
        sz = json.loads(datei.read_text(encoding="utf-8"))
        for schritt in sz.get("schritte", []):
            if "pruefe" in schritt:
                punkte.append((schritt["pruefe"]["id"], datei.stem))
    return punkte


def offen() -> dict[str, str]:
    """Prüfpunkt-ID → Grund aus dem Feld `offen` (Mechanismus fehlt; xfail, nicht strikt)."""
    gruende = {}
    for datei in sorted(PAKET.glob("*.json")) if PAKET.is_dir() else []:
        sz = json.loads(datei.read_text(encoding="utf-8"))
        for schritt in sz.get("schritte", []):
            if "pruefe" in schritt and schritt.get("offen"):
                gruende[schritt["pruefe"]["id"]] = schritt["offen"]
    return gruende


def _params():
    gruende = offen()
    return [pytest.param(i, n, id=i, marks=[pytest.mark.xfail(reason=gruende[i], strict=False)]
                         if i in gruende else []) for i, n in pruefpunkte()]


_CACHE: dict[str, dict] = {}


def _lauf(name: str) -> dict:
    if name not in _CACHE:
        sz = json.loads((PAKET / f"{name}.json").read_text(encoding="utf-8"))
        p = szenario.pipeline_fuer(sz, "paket")
        szenario.abspielen(sz, p)
        _CACHE[name] = dict(p.pruefpunkte)
    return _CACHE[name]


@pytest.mark.paket
@pytest.mark.parametrize("id,name", _params())
def test_pruefpunkt(id, name):
    ergebnisse = _lauf(name)
    assert id in ergebnisse, f"Prüfpunkt {id} wurde in {name} nicht erreicht"
    ok, begruendung = ergebnisse[id]
    assert ok, f"{id}: {begruendung}"
