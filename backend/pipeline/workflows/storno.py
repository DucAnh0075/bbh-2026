"""Storno-Angebot als Standardweg (Spec §6.3). Platzhalter; Task 18b füllt ihn."""
from pipeline.modell import Meldung, SollTicket


def tickets(v, k) -> list[SollTicket]:
    return []


def erledigt(v, k) -> set[str]:
    return set()


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def folgevorgaenge(v, k) -> list[dict]:
    return []
