"""Lager: Bestand je Teil und Bewegungen mit Bezug aufs Ticket (Spec §7)."""
import json
import os
from datetime import datetime
from pathlib import Path


class Lager:
    def __init__(self, bestand: dict[str, int]):
        self._bestand: dict[str, int] = dict(bestand)  # R27: nicht `bestand`, sonst Methode verdeckt
        self._bewegungen: list[dict] = []

    def bestand(self, teil: str) -> int:
        return self._bestand.get(teil, 0)

    def bestaende(self) -> dict[str, int]:
        return dict(self._bestand)

    def _bewegung(self, **felder) -> str:
        bewegung_id = f"L{len(self._bewegungen) + 1}"
        self._bewegungen.append({"id": bewegung_id, **felder})
        return bewegung_id

    def entnehmen(self, teil: str, menge: int, ticket_id: str, zeit: datetime) -> str:
        if menge <= 0 or menge > self.bestand(teil):
            raise ValueError(f"Fehlbestand: {teil} {self.bestand(teil)}, verlangt {menge}")
        self._bestand[teil] -= menge
        return self._bewegung(art="entnahme", teil=teil, menge=menge,
                              ticket_id=ticket_id, zeit=zeit, bezug=None)

    def rueckbuchen(self, bewegung_id: str, zeit: datetime) -> str:
        original = next((b for b in self._bewegungen if b["id"] == bewegung_id), None)
        if original is None or original["art"] != "entnahme":
            raise ValueError(f"keine Entnahme {bewegung_id}")
        if any(b["bezug"] == bewegung_id for b in self._bewegungen):
            raise ValueError(f"Entnahme {bewegung_id} ist schon zurückgebucht")
        self._bestand[original["teil"]] += original["menge"]
        return self._bewegung(art="rueckbuchung", teil=original["teil"],
                              menge=original["menge"], ticket_id=original["ticket_id"],
                              zeit=zeit, bezug=bewegung_id)

    def bewegungen(self) -> list[dict]:
        return [dict(b) for b in self._bewegungen]


def _ohne_hinweise(datei: Path) -> dict:
    daten = json.loads(Path(datei).read_text(encoding="utf-8"))
    return {k: v for k, v in daten.items() if not k.startswith("_")}


def laden(datei: Path) -> Lager:
    return Lager({k: int(v) for k, v in _ohne_hinweise(datei).items()})


def preise_laden(datei: Path) -> dict[str, float]:
    preise = {k: float(v) for k, v in _ohne_hinweise(datei).items()}
    live = Path(datei).with_name("preise_live.json")
    if os.environ.get("PREISE_LIVE", "").strip().lower() == "an" and live.exists():
        # Marktpreise aus werkzeug/preise_tavily.py überschreiben die Beispielwerte.
        for k, v in _ohne_hinweise(live).items():
            if isinstance(v, dict) and isinstance(v.get("eur"), (int, float)):
                preise[k] = float(v["eur"])
    return preise
