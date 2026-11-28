"""Task 41 / R49: Jede Zeile von `docs/ABDECKUNG.md` mit Schlüssel hat genau einen
Prüfpunkt in `szenarien/paket/`. Läuft ohne Paket: vergleicht nur Dateien."""
import re
from collections import Counter

import pytest

from pipeline.einstellungen import REPO
from tests.paket.test_situationen import PAKET, pruefpunkte

ABDECKUNG = REPO / "docs" / "ABDECKUNG.md"
_ZEILE = re.compile(r"^\|\s*(S\d\d#[A-Z]?\d+)\b")
_ALLE_DA = all((PAKET / f"s{n:02d}.json").exists() for n in range(1, 15))


def schluessel() -> list[str]:
    return [m.group(1) for zeile in ABDECKUNG.read_text(encoding="utf-8").splitlines()
            if (m := _ZEILE.match(zeile))]


def test_abdeckung_hat_schluessel():
    keys = schluessel()
    assert len(keys) > 100
    assert len(keys) == len(set(keys)), "Schlüssel in ABDECKUNG.md doppelt"


def test_pruefpunkte_sind_schluessel_und_einmalig():
    """Gilt schon für jede vorhandene Szenario-Datei."""
    bekannt = set(schluessel())
    zaehler = Counter(i for i, _ in pruefpunkte())
    assert not [i for i in zaehler if i not in bekannt], "Prüfpunkt ohne Zeile in ABDECKUNG.md"
    assert not [i for i, n in zaehler.items() if n > 1], "Prüfpunkt doppelt"


@pytest.mark.xfail(not _ALLE_DA, reason="Paket-Szenarien s01–s14 noch nicht vollständig", strict=False)
def test_abdeckung_vollstaendig():
    zaehler = Counter(i for i, _ in pruefpunkte())
    fehlt = [k for k in schluessel() if zaehler[k] != 1]
    assert not fehlt, f"{len(fehlt)} Zeilen ohne genau einen Prüfpunkt: {fehlt[:20]}"
