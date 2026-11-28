"""Workflow „Anreise des nächsten Gastes gefährdet“ (Spec §4.3, §6.3).

Entsteht aus einem Defekt-Vorgang, wenn die Reparatur frühestens am Tag vor der nächsten
Anreise (oder später) fertig wird. Ein Mensch entscheidet vorab: umbuchen oder informieren.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §4.3, §6.3"
FAKTEN: set[str] = {"betrifft_res", "anreise", "reparatur_fruehestens"}
VORLAUF = timedelta(hours=48)


def _res(v) -> str:
    return v.wert("betrifft_res") or ""


def _frage(v) -> str:
    return f"zentrale_planung/vorab_loesung/{_res(v)}#1"


def _eltern_repariert(v, k) -> bool:
    eltern = k.vorgaenge.get(v.ursache) if v.ursache is not None else None
    if eltern is None:
        return False
    obj = eltern.objekt if eltern.objekt and eltern.objekt != "wohnung" else eltern.wohnung_ids[0]
    return eltern.wert("defekt", obj) == "nein"


def _tag(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text[:10]) if text else None
    except ValueError:
        return None


def soll(v, k) -> list[SollTicket]:
    if _eltern_repariert(v, k) or not _res(v):
        return []
    anreise, frueh = _tag(v.wert("anreise")), _tag(v.wert("reparatur_fruehestens"))
    frist = None
    ergebnis = "Anreise gefährdet. Gast vorab umbuchen oder informieren."
    if anreise is not None:
        frist = datetime.combine(anreise, time(15, 0), tzinfo=TZ) - VORLAUF
        if frueh is not None:
            ergebnis = (f"Anreise am {anreise:%d.%m.} gefährdet, Reparatur frühestens "
                        f"{frueh:%d.%m.}. Gast vorab umbuchen oder informieren.")
    return [SollTicket(schluessel=_frage(v), abteilung="zentrale_planung", aktion="frage",
                       ergebnis=ergebnis, frist=frist, nachweis="antwort")]


def erledigt(v, k) -> set[str]:
    return {_frage(v)} if v.wert("antwort", _frage(v)) else set()


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("zentrale_planung/vorab_loesung/"):
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    return bool(v.wert("antwort", _frage(v))) or _eltern_repariert(v, k)
