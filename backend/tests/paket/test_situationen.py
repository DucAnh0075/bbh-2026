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
    """(Prüfpunkt-ID, Szenario-Name) für alle `pruefe`-Schritte aller Paket-Szenarien s01–s14."""
    punkte = []
    for datei in sorted(PAKET.glob("s[0-9][0-9].json")) if PAKET.is_dir() else []:
        sz = json.loads(datei.read_text(encoding="utf-8"))
        for schritt in sz.get("schritte", []):
            if "pruefe" in schritt:
                punkte.append((schritt["pruefe"]["id"], datei.stem))
    return punkte


def offen_gruende() -> dict[str, str]:
    """Prüfpunkt-ID → Grund aus `"offen"` (Mechanismus fehlt): xfail, nicht strikt."""
    gruende = {}
    for datei in sorted(PAKET.glob("s[0-9][0-9].json")) if PAKET.is_dir() else []:
        for schritt in json.loads(datei.read_text(encoding="utf-8")).get("schritte", []):
            if "pruefe" in schritt and schritt.get("offen"):
                gruende[schritt["pruefe"]["id"]] = schritt["offen"]
    return gruende


_CACHE: dict[str, dict] = {}


def _lauf(name: str) -> dict:
    if name not in _CACHE:
        sz = json.loads((PAKET / f"{name}.json").read_text(encoding="utf-8"))
        p = szenario.pipeline_fuer(sz, "paket")
        szenario.abspielen(sz, p)
        _CACHE[name] = dict(p.pruefpunkte)
    return _CACHE[name]


@pytest.mark.paket
@pytest.mark.parametrize("id,name", pruefpunkte(), ids=[i for i, _ in pruefpunkte()])
def test_pruefpunkt(id, name, request):
    if grund := offen_gruende().get(id):
        request.node.add_marker(pytest.mark.xfail(reason=grund, strict=False))
    ergebnisse = _lauf(name)
    assert id in ergebnisse, f"Prüfpunkt {id} wurde in {name} nicht erreicht"
    ok, begruendung = ergebnisse[id]
    assert ok, f"{id}: {begruendung}"
