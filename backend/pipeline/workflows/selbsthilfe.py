"""Der Gast behebt es selbst (Spec §6.2). Platzhalter; Task 18a füllt ihn."""
from datetime import datetime

from pipeline.modell import SollTicket


def tickets(v, k) -> list[SollTicket]:
    return []


def rueckfrage(v, k) -> list[SollTicket]:
    return []


def erledigt(v, k) -> set[str]:
    return set()


def folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]:
    return []
