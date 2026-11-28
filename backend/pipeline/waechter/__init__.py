"""Wächter: proaktive Regeln (Spec §18).

Jede Regel ist ein Modul mit `pruefen(p, jetzt) -> list[Signal]` oder eine Funktion mit
derselben Signatur. Signale tragen die Quelle `waechter` und eine stabile ID
`waechter-<regel>-<schlüssel>`; der Kern liefert sie ein und erkennt Doppelte an der ID.
Task 26 füllt `REGELN`.
"""
from __future__ import annotations

REGELN: list = []


def pruefen(p, jetzt) -> list:
    """Ruft alle Regeln und sammelt ihre Signale (Reihenfolge der Regeln)."""
    signale = []
    for regel in list(REGELN):
        aufruf = getattr(regel, "pruefen", regel)
        signale.extend(aufruf(p, jetzt) or [])
    return signale
