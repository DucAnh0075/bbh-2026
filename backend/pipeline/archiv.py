"""Archiv: Zeitreihe früherer Meldungen je Wohnung (Spec §18 Vorlauf, W6).

Der Vorlauf legt hier Aufträge und Nachrichten abgeschlossener Aufenthalte ab, ohne
Inhalt, wenn er keinen Text lesen darf. Der Wächter „frühere Meldungen“ fragt
`fruehere(wohnung, familie, ab)`. Kurztexte laufen durch `geheim.schutz`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pipeline.geheim import schutz


@dataclass(frozen=True)
class ArchivEintrag:
    wohnung: str
    zeit: datetime
    familie: str
    quelle: str
    kurz: str = ""


class Archiv:
    def __init__(self) -> None:
        self._eintraege: list[ArchivEintrag] = []

    def eintragen(self, wohnung: str, zeit: datetime, familie: str, quelle: str,
                  kurz: str = "") -> ArchivEintrag:
        e = ArchivEintrag(wohnung, zeit, familie, quelle, schutz(kurz or ""))
        if e not in self._eintraege:
            self._eintraege.append(e)
        return e

    def fruehere(self, wohnung: str, familie: str, ab: datetime) -> list[ArchivEintrag]:
        """Einträge der Wohnung in der Familie seit `ab`, älteste zuerst."""
        return sorted((e for e in self._eintraege
                       if e.wohnung == wohnung and e.familie == familie and e.zeit >= ab),
                      key=lambda e: e.zeit)

    def alle(self) -> list[ArchivEintrag]:
        return list(self._eintraege)

    def __len__(self) -> int:
        return len(self._eintraege)
