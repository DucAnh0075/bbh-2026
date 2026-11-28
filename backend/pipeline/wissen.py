"""Wissen: Einträge der Wissensdatenbank mit Sperre und Revisionen (Spec §22, V10).

Arbeitet auf Kopien (Form aus Task 22: `id, titel, text, links, revision, ki_erlaubt, tags`).
Eine Revision überschreibt nichts: der alte Text bleibt in `verlauf(id)`.
"""
from datetime import datetime


class Wissen:
    def __init__(self, eintraege: list[dict]):
        self._eintraege: dict[str, dict] = {}
        self._verlauf: dict[str, list[dict]] = {}
        self._gesperrt: set[str] = set()
        for e in eintraege:
            eid = e["id"]
            self._eintraege[eid] = dict(e)
            self._verlauf[eid] = [{"nr": 1, "text": e.get("text", ""), "grund": "Ursprung",
                                   "zeit": e.get("revision")}]

    @classmethod
    def aus_welt(cls, welt) -> "Wissen":
        return cls(getattr(welt, "wissen", None) or [])

    def eintraege(self) -> list[dict]:
        return [self.aktuell(eid) for eid in self._eintraege]

    def verlauf(self, eid: str) -> list[dict]:
        return list(self._verlauf[eid])

    def sperren(self, eid: str) -> None:
        if eid not in self._eintraege:
            raise KeyError(eid)
        self._gesperrt.add(eid)

    def entsperren(self, eid: str) -> None:
        self._gesperrt.discard(eid)

    def ist_gesperrt(self, eid: str) -> bool:
        return eid in self._gesperrt

    def revision(self, eid: str, text: str, grund: str, zeit: datetime) -> int:
        """Neue Fassung eines Eintrags; gibt die Revisionsnummer zurück (Ursprung = 1)."""
        verlauf = self._verlauf[eid]
        nr = verlauf[-1]["nr"] + 1
        verlauf.append({"nr": nr, "text": text, "grund": grund, "zeit": zeit})
        return nr

    def aktuell(self, eid: str) -> dict:
        letzte = self._verlauf[eid][-1]
        gesperrt = eid in self._gesperrt
        e = self._eintraege[eid]
        return {**e, "text": letzte["text"], "revision_nr": letzte["nr"], "gesperrt": gesperrt,
                "ki_erlaubt": bool(e.get("ki_erlaubt", True)) and not gesperrt}
