"""Simulierte Uhr: läuft nur vorwärts."""
from datetime import datetime


class Uhr:
    def __init__(self, start: datetime):
        self._jetzt = start

    def jetzt(self) -> datetime:
        return self._jetzt

    def stellen(self, auf: datetime) -> None:
        if auf < self._jetzt:
            raise ValueError(f"Uhr läuft nicht zurück: {auf} liegt vor {self._jetzt}")
        self._jetzt = auf
