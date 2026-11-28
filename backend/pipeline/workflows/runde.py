"""Workflow „Runde“ (Spec §31): eine Anfahrt für alle Vor-Ort-Aufgaben einer Anlage.

Der Vorgang trägt die Stopps als Fakten (`stopp` mit JSON, Bezug = Ticket-ID der Aufgabe;
`stopp_ende` = `erledigt` oder `entfallen`). `pipeline/runde.py` pflegt sie, dieser Workflow
macht daraus das eine Ticket `objektbetreuung/runde/<anlage>#r`.
"""
from __future__ import annotations

import json
from datetime import datetime

from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §31"
FAKTEN: set[str] = {"anlage", "anlage_name", "zustaendig", "stopp", "stopp_ende"}


def schluessel(v) -> str:
    return f"objektbetreuung/runde/{v.wert('anlage') or ''}#{v.runde}"


def stopps(v) -> list[dict]:
    """Alle Stopps mit Zustand (`offen`, `erledigt`, `entfallen`), früheste Frist zuerst."""
    liste = []
    for (fakt, bezug), wert in v.stand.items():
        if fakt != "stopp" or not wert.startswith("{"):
            continue
        s = json.loads(wert)
        s["ticket"] = bezug
        s["zustand"] = v.wert("stopp_ende", bezug) or "offen"
        liste.append(s)
    return sorted(liste, key=lambda s: (s.get("frist") or "9999", s["ticket"]))


def _aktiv(v) -> list[dict]:
    return [s for s in stopps(v) if s["zustand"] == "offen"]


def _fertig(v) -> list[dict]:
    return [s for s in stopps(v) if s["zustand"] == "erledigt"]


def soll(v, k) -> list[SollTicket]:
    basis = _aktiv(v) or _fertig(v)
    if not basis:
        return []
    fristen = [s["frist"] for s in basis if s.get("frist")]
    frist = min((datetime.fromisoformat(f) for f in fristen), default=None)
    n = len(basis)
    name = v.wert("anlage_name") or v.wert("anlage") or ""
    mitnehmen = []
    for s in basis:
        for teil in s.get("mitnehmen", []):
            if teil not in mitnehmen:
                mitnehmen.append(teil)
    ergebnis = f"Runde {name}: {n} {'Stopp' if n == 1 else 'Stopps'} vor Ort in einer Anfahrt"
    return [SollTicket(
        schluessel=schluessel(v), abteilung="objektbetreuung", aktion="auftrag", ergebnis=ergebnis,
        frist=frist, nachweis="erledigt",
        details=(("an", v.wert("zustaendig") or ""), ("anlage", v.wert("anlage") or ""),
                 ("stopps", json.dumps(basis, ensure_ascii=False, sort_keys=True)),
                 ("mitnehmen", "; ".join(mitnehmen))),
    )]


def erledigt(v, k) -> set[str]:
    key = schluessel(v)
    if v.wert("erledigt", key) == "ja" or (not _aktiv(v) and _fertig(v)):
        return {key}
    return set()


def meldet(v, schluessel_: str, text: str) -> list[Meldung]:
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    """Fertig, wenn kein Stopp mehr offen ist; das Ticket schließt der Kern über `erledigt`."""
    return not _aktiv(v)
