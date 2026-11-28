"""Schnittstelle zur KI (Gemini) und feste Ersatz-KIs für Tests."""
from typing import Protocol

from pipeline.modell import Lagebeurteilung, Signal, Verstaendnis


class KIFehler(Exception):
    pass


class AufzeichnungFehlt(Exception):
    pass


class KI(Protocol):
    def verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis: ...

    def lage(self, kontext: dict) -> Lagebeurteilung | None: ...


class KeineKI:
    def verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis:
        return Verstaendnis(klar=False)

    def lage(self, kontext: dict) -> Lagebeurteilung | None:
        return None


class FesteKI:
    """Antwortet aus festen Tabellen; fehlt ein Eintrag, verhält sie sich wie `KeineKI`."""

    def __init__(
        self,
        verstaendnisse: dict[str, Verstaendnis] | None = None,
        lagen: dict[str, Lagebeurteilung] | None = None,
    ):
        self.verstaendnisse = verstaendnisse if verstaendnisse is not None else {}
        self.lagen = lagen if lagen is not None else {}
        self.aufrufe: list[str] = []

    def verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis:
        self.aufrufe.append(f"verstehen:{signal.id}")
        gefunden = self.verstaendnisse.get(signal.id)
        return gefunden if gefunden is not None else Verstaendnis(klar=False)

    def lage(self, kontext: dict) -> Lagebeurteilung | None:
        symptom = kontext.get("symptom")
        self.aufrufe.append(f"lage:{symptom}")
        return self.lagen.get(symptom)
