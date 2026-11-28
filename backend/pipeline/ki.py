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

    # Fassung 4 (Spec §33): Stufe 4 Formulieren, Stufe 5 Abgleich, Stufe 3 Sonderweg
    def formulieren(self, code: str, sprache: str, fakten: dict) -> str | None: ...

    def pruefen(self, kontext: dict) -> list[dict]: ...

    def sonderweg(self, kontext: dict) -> list[tuple[str, str]]: ...


class KeineKI:
    def verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis:
        return Verstaendnis(klar=False)

    def lage(self, kontext: dict) -> Lagebeurteilung | None:
        return None

    def formulieren(self, code: str, sprache: str, fakten: dict) -> str | None:
        return None

    def pruefen(self, kontext: dict) -> list[dict]:
        return []

    def sonderweg(self, kontext: dict) -> list[tuple[str, str]]:
        return []


class FesteKI:
    """Antwortet aus festen Tabellen; fehlt ein Eintrag, verhält sie sich wie `KeineKI`."""

    def __init__(
        self,
        verstaendnisse: dict[str, Verstaendnis] | None = None,
        lagen: dict[str, Lagebeurteilung] | None = None,
        formulierungen: dict | None = None,
        pruefungen: dict[str, list[dict]] | None = None,
        sonderwege: dict[str, list[tuple[str, str]]] | None = None,
    ):
        self.verstaendnisse = verstaendnisse if verstaendnisse is not None else {}
        self.lagen = lagen if lagen is not None else {}
        # Schlüssel `(code, sprache)` oder nur `code` (gilt für jede Sprache)
        self.formulierungen = formulierungen if formulierungen is not None else {}
        # Schlüssel `kontext["wohnung"]`
        self.pruefungen = pruefungen if pruefungen is not None else {}
        # Schlüssel `kontext["symptom"]`
        self.sonderwege = sonderwege if sonderwege is not None else {}
        self.aufrufe: list[str] = []

    def verstehen(self, signal: Signal, kontext: dict) -> Verstaendnis:
        self.aufrufe.append(f"verstehen:{signal.id}")
        gefunden = self.verstaendnisse.get(signal.id)
        return gefunden if gefunden is not None else Verstaendnis(klar=False)

    def lage(self, kontext: dict) -> Lagebeurteilung | None:
        symptom = kontext.get("symptom")
        self.aufrufe.append(f"lage:{symptom}")
        return self.lagen.get(symptom)

    def formulieren(self, code: str, sprache: str, fakten: dict) -> str | None:
        self.aufrufe.append(f"formulieren:{code}:{sprache}")
        text = self.formulierungen.get((code, sprache))
        return text if text is not None else self.formulierungen.get(code)

    def pruefen(self, kontext: dict) -> list[dict]:
        wohnung = kontext.get("wohnung")
        self.aufrufe.append(f"pruefen:{wohnung}")
        return list(self.pruefungen.get(wohnung, []))

    def sonderweg(self, kontext: dict) -> list[tuple[str, str]]:
        symptom = kontext.get("symptom")
        self.aufrufe.append(f"sonderweg:{symptom}")
        return list(self.sonderwege.get(symptom, []))
