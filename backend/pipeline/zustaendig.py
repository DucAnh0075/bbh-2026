"""Zuständigkeit, Erreichbarkeit und Freigabe (Spec §3.8, Antworten der Mentoren 28.11.).

Erreichbarkeit wird zur Laufzeit aus dem Text `availability` im Personenverzeichnis gelesen.
Geld geben die Vollzeit-Leads frei; sie sind immer erreichbar, es gibt keine Ausweich-Kette.
Am Wochenende spricht ein externer Telefonservice mit dem Gast, gibt aber nie etwas frei.
"""
from __future__ import annotations

import re
from datetime import datetime, time

from pipeline.modell import SollTicket

TAGE = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
ALLE_TAGE = frozenset(range(7))

# Art der Freigabe → freigebende Rolle (Spec §3.8)
FREIGABE_ROLLE = {
    "reparatur": "lead_objektbetreuung",
    "gast_geld": "lead_gaesteservice",
    # Task 24: Kredit und Storno aus Kulanz gibt die Leitung Gästeservice frei
    "kredit": "lead_gaesteservice",
    "storno_kulanz": "lead_gaesteservice",
}
# Rollen, die Geld freigeben oder einen Betrag entscheiden dürfen (R46 `betrag_entschieden`)
FREIGABE_ROLLEN = frozenset({"lead_objektbetreuung", "lead_gaesteservice", "mensch"})

GAST_GELD = frozenset({"erstattung", "entschaedigung", "hotel"})
REPARATUR_GELD = frozenset({"auftrag", "teilkauf"})
# Aktionen, deren Freigabe-Art gleich dem Aktionsnamen ist (Task 24)
EIGENE_FREIGABE = frozenset({"kredit", "storno_kulanz"})

_TAG = r"(mon|tue|wed|thu|fri|sat|sun)"
_UHR = r"(\d{1,2}):(\d{2})"
_MUSTER = re.compile(
    rf"\b{_TAG}(?:\s+to\s+{_TAG})?\s+{_UHR}\s+to\s+{_UHR}"   # Mon to Fri 08:00 to 18:00 | Sat 08:00 to 12:00
    rf"|\bevery\s+day\s+{_UHR}\s+to\s+{_UHR}"               # Every day 09:00 to 17:00
    rf"|{_UHR}\s+to\s+{_UHR}\s+every\s+day\b",              # 07:00 to 23:00 every day
    re.IGNORECASE,
)


def _tage(von: str, bis: str | None) -> frozenset[int]:
    a = TAGE[von.lower()]
    if bis is None:
        return frozenset({a})
    b = TAGE[bis.lower()]
    tage, d = {a}, a
    while d != b:
        d = (d + 1) % 7
        tage.add(d)
    return frozenset(tage)


def zeiten(text: str) -> list[tuple[frozenset[int], time, time]]:
    """Zeitfenster aus einem `availability`-Text (Wochentag 0 = Montag). Unbekanntes wird überlesen."""
    ergebnis = []
    for m in _MUSTER.finditer(text or ""):
        g = m.groups()
        if g[0] is not None:
            tage, uhr = _tage(g[0], g[1]), g[2:6]
        elif g[6] is not None:
            tage, uhr = ALLE_TAGE, g[6:10]
        else:
            tage, uhr = ALLE_TAGE, g[10:14]
        h1, m1, h2, m2 = (int(x) for x in uhr)
        ergebnis.append((tage, time(h1, m1), time(h2, m2)))
    return ergebnis


def _verfuegbarkeit(person: dict | None) -> str:
    if not person:
        return ""
    return (person.get("attributes") or {}).get("availability") or ""


def _im_fenster(tage: frozenset[int], von: time, bis: time, jetzt: datetime) -> bool:
    uhr, tag = jetzt.time().replace(tzinfo=None), jetzt.weekday()
    if von < bis:
        return tag in tage and von <= uhr < bis
    # über Mitternacht: Beginn am genannten Tag, Ende am Folgetag
    return (tag in tage and uhr >= von) or (((tag - 1) % 7) in tage and uhr < bis)


def erreichbar(person: dict | None, jetzt: datetime) -> bool:
    """Unbekannte Zeiten gelten als erreichbar. Sonst: `jetzt` liegt in einem Fenster (Ende ausgeschlossen)."""
    fenster = zeiten(_verfuegbarkeit(person))
    if not fenster:
        return True
    return any(_im_fenster(tage, von, bis, jetzt) for tage, von, bis in fenster)


def hat_rufbereitschaft(person: dict | None) -> bool:
    return "on call" in _verfuegbarkeit(person).lower()


def hat_notdienst(person: dict | None) -> bool:
    """Notdienst: außerhalb der Zeiten erreichbar, aber mit Zuschlag (Spec §3.8)."""
    return "emergency" in _verfuegbarkeit(person).lower()


def braucht_freigabe(soll: SollTicket, schwelle: float) -> str | None:
    """Art der nötigen Freigabe: `gast_geld`, `kredit`, `storno_kulanz`, `reparatur` oder `None`."""
    if soll.aktion in EIGENE_FREIGABE:
        return soll.aktion
    if soll.aktion in GAST_GELD:
        return "gast_geld"
    if soll.detail("freigabe") == "leitung":
        return "reparatur"
    if soll.aktion in REPARATUR_GELD and (soll.betrag_offen or (soll.betrag_eur or 0) >= schwelle):
        return "reparatur"
    return None


def freigeber(art: str, stadt: str, welt, jetzt: datetime) -> str:
    """Freigebende Rolle. Die Leads sind immer erreichbar (Mentoren 28.11.): keine Ausweich-Kette.

    `stadt`, `welt` und `jetzt` bleiben in der Signatur, weil der Kern sie so aufruft (T13).
    """
    return FREIGABE_ROLLE.get(art, "lead_objektbetreuung")


def gastkontakt(stadt: str, welt, jetzt: datetime) -> str:
    """Wer mit dem Gast spricht: werktags in der Schicht die Gästekommunikation,
    am Wochenende und außerhalb der Schicht der externe Telefonservice (spricht nur, gibt nie frei)."""
    if jetzt.weekday() >= 5:
        return "telefonservice_extern"
    team = welt.team("gaestekommunikation", stadt)
    return "gaestekommunikation" if erreichbar(team, jetzt) else "telefonservice_extern"


def darf_freigeben(rolle: str) -> bool:
    """Nur die Leads und ein Mensch am Pult geben Geld frei (R46). Telefonservice, Finanzen, Teams nie."""
    return rolle in FREIGABE_ROLLEN
