"""Testhelfer (Vertrag V6) und Konstanten der Miniwelt (V4)."""
import os
from datetime import datetime

import pytest

os.environ["GEMINI_MODUS"] = "abspielen"  # Tests rufen Gemini nie live auf (R2c)

from pipeline import einstellungen  # noqa: E402
from pipeline.einstellungen import MINIWELT, TZ  # noqa: E402

# Wohnungen der Miniwelt
M1 = "unt-mini00000001"
M2 = "unt-mini00000002"
M3 = "unt-mini00000003"
M4 = "unt-mini00000004"
N1 = "unt-mini00000005"
N2 = "unt-mini00000006"
N3 = "unt-mini00000007"

# Reservierungen der Miniwelt
R1 = "rsv-mini00000001"
R2 = "rsv-mini00000002"
R3 = "rsv-mini00000003"
R4 = "rsv-mini00000004"
R5 = "rsv-mini00000005"
R6 = "rsv-mini00000006"
R7 = "rsv-mini00000007"
R8 = "rsv-mini00000008"
R9 = "rsv-mini00000009"
R10 = "rsv-mini00000010"
R11 = "rsv-mini00000011"
R12 = "rsv-mini00000012"

# Miniwelt 2 (V7). R14 ist in V7 nicht belegt.
R13 = "rsv-mini00000013"
R14 = "rsv-mini00000014"
R15 = "rsv-mini00000015"
R16 = "rsv-mini00000016"
R17 = "rsv-mini00000017"
R18 = "rsv-mini00000018"
R19 = "rsv-mini00000019"
R20 = "rsv-mini00000020"

# Schlösser, Wissen, Mails der Miniwelt 2 (V7)
SN1 = "sml-mini00000n1"
SM1 = "sml-mini00000m1"
K1 = "kne-mini00000001"
K2 = "kne-mini00000002"
K3 = "kne-mini00000003"
K4 = "kne-mini00000004"
K5 = "kne-mini00000005"
K6 = "kne-mini00000006"
MAIL1 = "mail-mini-0001"
MAIL2 = "mail-mini-0002"
MAIL3 = "mail-mini-0003"
MAIL4 = "mail-mini-0004"


def t(text: str) -> datetime:
    """`t("2026-12-03T09:00")` → datetime in Europe/Berlin."""
    zeit = datetime.fromisoformat(text)
    return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)


def _pack_dir():
    return einstellungen.laden().pack_dir


def pytest_collection_modifyitems(config, items):
    if _pack_dir() is not None:
        return
    ueberspringen = pytest.mark.skip(reason="ARBIO_PACK_DIR nicht gesetzt")
    for item in items:
        if item.get_closest_marker("paket") is not None:   # nicht der Ordnername tests/paket
            item.add_marker(ueberspringen)


@pytest.fixture
def welt():
    from pipeline.welt import Welt

    return Welt(MINIWELT)


@pytest.fixture
def pack_dir():
    ordner = _pack_dir()
    if ordner is None:
        pytest.skip("ARBIO_PACK_DIR nicht gesetzt")
    return ordner


@pytest.fixture(autouse=True)
def _geheim_vergessen():
    """Task 23 Fix 1: bekannte Tresor-Werte gelten nur für einen Test."""
    from pipeline import geheim

    geheim.vergessen()
    yield
    geheim.vergessen()
