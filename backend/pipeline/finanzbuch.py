"""Finanzbuch mit zwei Spalten je Vorgang (Spec §7).

zugesagt: `obligo`; gebucht: `ausgabe`, `verrechnung`, `gutschrift`, `forderung` (V10).
Ein Storno ist eine eigene Buchung mit Bezug auf das Original, nie ein Löschen.
"""
from dataclasses import dataclass
from datetime import datetime

ARTEN = ("obligo", "ausgabe", "verrechnung", "gutschrift", "forderung")


@dataclass(frozen=True)
class Buchung:
    id: str
    vorgang_id: int
    ticket_id: str
    art: str
    betrag: float
    bezug: str | None
    zeit: datetime
    grund: str


class Finanzbuch:
    def __init__(self) -> None:
        self._buchungen: dict[str, Buchung] = {}

    def _neu(self, vorgang_id, ticket_id, art, betrag, bezug, zeit, grund) -> Buchung:
        b = Buchung(f"B{len(self._buchungen) + 1}", vorgang_id, ticket_id, art,
                    betrag, bezug, zeit, grund)
        self._buchungen[b.id] = b
        return b

    def buchen(self, vorgang_id: int, ticket_id: str, art: str, betrag: float,
               zeit: datetime, grund: str, bezug: str | None = None) -> Buchung:
        if art not in ARTEN:
            raise ValueError(f"unbekannte Buchungsart {art!r}")
        if betrag is None:
            raise ValueError("Buchung braucht einen Betrag")
        if art == "gutschrift":
            if bezug not in self._buchungen:
                raise ValueError("Gutschrift braucht Bezug auf eine vorhandene Buchung")
            if betrag >= 0:
                raise ValueError("Gutschrift braucht einen negativen Betrag")
        return self._neu(vorgang_id, ticket_id, art, betrag, bezug, zeit, grund)

    def stornieren(self, buchung_id: str, zeit: datetime, grund: str) -> Buchung:
        original = self._buchungen.get(buchung_id)
        if original is None:
            raise ValueError(f"Buchung {buchung_id} gibt es nicht")
        if original.art == "storno":
            raise ValueError("ein Storno wird nicht storniert")
        if any(b.art == "storno" and b.bezug == buchung_id for b in self._buchungen.values()):
            raise ValueError(f"Buchung {buchung_id} ist schon storniert")
        return self._neu(original.vorgang_id, original.ticket_id, "storno",
                         -original.betrag, buchung_id, zeit, grund)

    def _spalte(self, b: Buchung) -> str:
        art = self._buchungen[b.bezug].art if b.art == "storno" else b.art
        return "zugesagt" if art == "obligo" else "gebucht"

    def zugesagt(self, vorgang_id: int) -> float:
        return sum(b.betrag for b in self._buchungen.values()
                   if b.vorgang_id == vorgang_id and self._spalte(b) == "zugesagt"
                   and b.betrag is not None)

    def gebucht(self, vorgang_id: int) -> float:
        return sum(b.betrag for b in self._buchungen.values()
                   if b.vorgang_id == vorgang_id and self._spalte(b) == "gebucht"
                   and b.betrag is not None)

    def ohne_original(self) -> list[Buchung]:
        """Gegenbuchungen (Storno, Gutschrift), deren Original fehlt. Soll leer sein."""
        return [b for b in self._buchungen.values()
                if b.art in ("storno", "gutschrift") and b.bezug not in self._buchungen]

    def alle(self) -> list[Buchung]:
        return list(self._buchungen.values())
