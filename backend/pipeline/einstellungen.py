"""Einstellungen aus `backend/.env` und der Umgebung."""
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

REPO: Path = Path(__file__).resolve().parent.parent
MINIWELT = REPO / "beispieldaten" / "miniwelt"
TZ = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class Einstellungen:
    pack_dir: Path | None
    privat_dir: Path | None
    gemini_key: str
    gemini_modell: str
    gemini_ausweich: str
    freigabe_schwelle_eur: float = 300.0
    beruhigung_min: int = 15
    gemini_modus: str = "abspielen"


def _pfad(name: str) -> Path | None:
    wert = os.environ.get(name, "").strip()
    return Path(wert).expanduser() if wert else None


def laden() -> Einstellungen:
    """Liest `backend/.env` (falls vorhanden); gesetzte Umgebungswerte gewinnen."""
    datei = REPO / ".env"
    if datei.exists():
        load_dotenv(datei, override=False)
    umgebung = os.environ
    return Einstellungen(
        pack_dir=_pfad("ARBIO_PACK_DIR"),
        privat_dir=_pfad("ARBIO_PRIVAT_DIR"),
        gemini_key=umgebung.get("GEMINI_API_KEY", ""),
        gemini_modell=umgebung.get("GEMINI_MODELL", "") or "gemini-4-neon",
        gemini_ausweich=umgebung.get("GEMINI_AUSWEICH", "") or "gemini-4-hydrogen",
        freigabe_schwelle_eur=float(umgebung.get("FREIGABE_SCHWELLE_EUR", "") or 300.0),
        beruhigung_min=int(umgebung.get("BERUHIGUNG_MIN", "") or 15),
        gemini_modus=umgebung.get("GEMINI_MODUS", "") or "abspielen",
    )
