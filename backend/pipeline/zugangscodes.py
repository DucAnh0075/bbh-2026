"""Zugangscodes: Codes je Buchung und Schloss, folgen der Buchung (Spec §23, V10).

Die Werte liegen nur im Tresor (Schlüssel `code:<schloss>:<res>`); hier stehen nur
Schloss, Buchung, Wohnung und Gültigkeit. `schloesser` ordnet Wohnung → Schloss zu.
"""
from datetime import datetime

from pipeline.geheim import Tresor
from pipeline.reinigungsplan import _zeit


def schluessel(schloss: str | None, res: str) -> str:
    return f"code:{schloss}:{res}"


def _normalisieren(roh: dict, wohnung_von: dict[str, str]) -> dict:
    schloss = roh.get("schloss", roh.get("smartLockResourceId"))
    return {
        "schloss": schloss,
        "res": roh.get("res", roh.get("reservationResourceId")),
        "wohnung": roh.get("wohnung") or wohnung_von.get(schloss),
        "von": _zeit(roh.get("von", roh.get("validFrom"))),
        "bis": _zeit(roh.get("bis", roh.get("validUntil"))),
        "status": roh.get("status", ""),
    }


class Zugangscodes:
    def __init__(self, codes: list[dict], tresor: Tresor,
                 schloesser: dict[str, str] | None = None):
        self.tresor = tresor
        self.schloesser: dict[str, str] = dict(schloesser or {})      # Wohnung → Schloss
        self.schloss_wohnungen: dict[str, list[str]] = {}   # K5: Schloss → alle Wohnungen dahinter
        wohnung_von = {s: w for w, s in self.schloesser.items()}
        self._codes: list[dict] = [_normalisieren(c, wohnung_von) for c in codes]

    @classmethod
    def aus_welt(cls, welt, tresor: Tresor) -> "Zugangscodes":
        """Liest `welt.schloesser` (Task 22: dict Schloss-ID → Gerät, Codes unter
        `codes` oder `accessCodes`, ohne Werte). Fehlt das Feld, gibt es keine Codes."""
        roh = getattr(welt, "schloesser", None) or {}
        codes: list[dict] = []
        zuordnung: dict[str, str] = {}
        for sid, geraet in roh.items():
            geraet = geraet or {}
            wohnung = geraet.get("wohnung") or geraet.get("unitResourceId")
            if wohnung and wohnung not in zuordnung:
                zuordnung[wohnung] = sid
            for c in geraet.get("codes") or geraet.get("accessCodes") or []:
                codes.append({**c, "schloss": c.get("schloss", c.get("smartLockResourceId", sid)),
                              "wohnung": c.get("wohnung") or wohnung})
        return cls(codes, tresor, schloesser=zuordnung)

    def wohnung_des_schlosses(self, schloss: str) -> str | None:
        """Erste Wohnung hinter dem Schloss (alle Schlösser der Check-in-Schritte, K5);
        sonst aus der Zuordnung Wohnung → Schloss."""
        if self.schloss_wohnungen.get(schloss):
            return self.schloss_wohnungen[schloss][0]
        return next((w for w, s in self.schloesser.items() if s == schloss), None)

    # --- Lesen ----------------------------------------------------------

    def fuer(self, res: str) -> list[dict]:
        """Codes einer Buchung, jeweils mit dem Tresor-Schlüssel (nie mit dem Wert)."""
        return [{**c, "schluessel": schluessel(c["schloss"], res)}
                for c in self._codes if c["res"] == res]

    def _eigene(self, res: str) -> list[dict]:
        eigene = [c for c in self._codes if c["res"] == res]
        if not eigene:
            raise ValueError(f"keine Zugangscodes für {res}")
        return eigene

    # --- Ändern ---------------------------------------------------------

    def verlaengern(self, res: str, bis: datetime) -> datetime | None:
        """Neues Ende für alle Codes der Buchung; gibt das alte (späteste) Ende zurück."""
        eigene = self._eigene(res)
        alt = max((c["bis"] for c in eigene if c["bis"] is not None), default=None)
        for c in eigene:
            c["bis"] = _zeit(bis)
        return alt

    def ab(self, res: str, ab: datetime) -> datetime | None:
        """Neuer Beginn (früherer Einzug); gibt den alten (frühesten) Beginn zurück."""
        eigene = self._eigene(res)
        alt = min((c["von"] for c in eigene if c["von"] is not None), default=None)
        for c in eigene:
            c["von"] = _zeit(ab)
        return alt

    def umziehen(self, res: str, nach_wohnung: str) -> str | None:
        """Codes der Buchung auf das Schloss der neuen Wohnung; gibt die alte Wohnung zurück."""
        eigene = self._eigene(res)
        alt = eigene[0]["wohnung"]
        neu_schloss = self.schloesser.get(nach_wohnung)
        for c in eigene:
            self.tresor.umbenennen(schluessel(c["schloss"], res), schluessel(neu_schloss, res))
            c["schloss"] = neu_schloss
            c["wohnung"] = nach_wohnung
        return alt
