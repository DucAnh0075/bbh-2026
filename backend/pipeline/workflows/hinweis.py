"""Workflow „Hinweis“ (Spec §18): Tickets, die ein Wächter fordert, ohne dass es dafür einen
Fach-Workflow gibt (W3 `gaestekommunikation/antworten/<res>`, W4 `…/zusage_faellig/…`,
W9 `lead_gaesteservice/nachtdienst/<tag>`).

Jeder Fakt `auftrag` (Bezug = Ticket-Schlüssel ohne Runde, Wert = JSON mit `abteilung`,
`ergebnis`, `frist`, `details`) wird ein Ticket `<bezug>#<runde>` mit Aktion `frage`.
Erledigt ist es mit `erledigt=ja` (Klick oder Wächter) oder einer `antwort`.
"""
from __future__ import annotations

import json
from datetime import datetime

from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §18"
FAKTEN: set[str] = {"auftrag", "erledigt", "antwort", "frist_abgelaufen"}


def _auftraege(v) -> list[tuple[str, dict]]:
    liste = []
    for (fakt, bezug), wert in sorted(v.stand.items()):
        if fakt != "auftrag" or not bezug or not wert:
            continue
        try:
            liste.append((bezug, json.loads(wert)))
        except ValueError:
            continue
    return liste


def _key(v, bezug: str) -> str:
    return f"{bezug}#{v.runde}"


def _fertig(v, key: str) -> bool:
    return v.wert("erledigt", key) == "ja" or bool(v.wert("antwort", key))


def soll(v, k) -> list[SollTicket]:
    out = []
    for bezug, a in _auftraege(v):
        frist = a.get("frist")
        out.append(SollTicket(
            schluessel=_key(v, bezug), abteilung=a.get("abteilung") or bezug.split("/", 1)[0],
            aktion="frage", ergebnis=a.get("ergebnis") or "Hinweis eines Wächters prüfen",
            frist=datetime.fromisoformat(frist) if frist else None,
            details=tuple(sorted((str(x), str(y)) for x, y in (a.get("details") or {}).items())),
            nachweis="erledigt"))
    return out


def erledigt(v, k) -> set[str]:
    return {_key(v, bezug) for bezug, _ in _auftraege(v) if _fertig(v, _key(v, bezug))}


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    return [Meldung("antwort", text, schluessel)] if text else []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    auftraege = _auftraege(v)
    return bool(auftraege) and all(_fertig(v, _key(v, b)) for b, _ in auftraege)
