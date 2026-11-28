"""Der Gast behebt es selbst, Rückfrage, Absage mit Anfahrt, Folgeaufgaben
(Spec §6.2, §6.4; Aufruf aus `defekt.py`).

Vom Gast behoben heißt: der geltende `defekt`-Eintrag hat den Wert `nein` und die Rolle
`gast`, und weder `v.ursache` noch `ursache_extern` ist gesetzt. Workflows lesen keine
Uhr (R17): die Fälligkeit hängt am Tagebuch (`v.seit`).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline.modell import SollTicket

QUELLE = "Spec §6.2, §6.4"


def _bezug(v) -> str:
    """Bezug von `defekt` wie in `defekt.py` (R33): das Objekt, sonst die Wohnung."""
    return v.objekt if v.objekt and v.objekt != "wohnung" else v.wohnung_ids[0]


def _vom_gast_behoben(v) -> bool:
    eintrag = v.geltend.get(("defekt", _bezug(v)))
    return (eintrag is not None and eintrag.wert == "nein" and eintrag.rolle == "gast"
            and v.ursache is None and not v.wert("ursache_extern"))


def _rueckfrage_noetig(v) -> bool:
    """Der Gast meldet „geht wieder“, aber der geltende Stand bleibt `defekt=ja`."""
    bezug = _bezug(v)
    if v.wert("defekt", bezug) != "ja":
        return False
    if v.wert("gast_meldet_behoben", v.wohnung_ids[0]) == "ja":
        return True
    geltend = v.geltend.get(("defekt", bezug))
    return geltend is not None and any(
        e.fakt == "defekt" and e.bezug == bezug and e.wert == "nein" and e.rolle == "gast"
        and e.gemeldet_um > geltend.gemeldet_um
        for e in v.tagebuch)


def _rueckfrage_key(v) -> str:
    return f"handwerker/rueckfrage#{v.runde}"


def rueckfrage(v, k) -> list[SollTicket]:
    if not _rueckfrage_noetig(v):
        return []
    return [SollTicket(
        schluessel=_rueckfrage_key(v), abteilung="handwerker", aktion="frage",
        ergebnis="Gast meldet: geht wieder. Termin absagen oder trotzdem kommen?",
        nachweis="antwort")]


def tickets(v, k) -> list[SollTicket]:
    """Wird nur bei `defekt == "nein"` aufgerufen."""
    if not (_vom_gast_behoben(v) and v.wert("handwerker_unterwegs") == "ja"):
        return []
    r = v.runde
    absage = f"handwerker/absage#{r}"
    return [
        SollTicket(schluessel=absage, abteilung="handwerker", aktion="auftrag",
                   ergebnis="Einsatz absagen, die Anfahrt wird berechnet", endgueltig=True),
        SollTicket(schluessel=f"finanzen/anfahrt#{r}", abteilung="finanzen", aktion="buchung",
                   ergebnis="Anfahrt des abgesagten Einsatzes buchen", eltern=absage,
                   betrag_eur=float(k.preise["anfahrt"]), endgueltig=True,
                   details=(("buchungsart", "ausgabe"),)),
    ]


def erledigt(v, k) -> set[str]:
    key = _rueckfrage_key(v)
    return {key} if v.wert("antwort", key) else set()


def folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]:
    out: list[tuple[str, str, datetime | None]] = []
    if _vom_gast_behoben(v):
        seit = v.seit.get(("defekt", _bezug(v)))
        out.append(("gaestekommunikation",
                    f"Beim Gast nachfragen, ob es weiter funktioniert ({v.symptom})",
                    seit + timedelta(hours=4) if seit else None))
        out.append(("reinigung", f"Bei der nächsten Reinigung prüfen: {v.symptom}", None))
    if v.runde >= 2:
        out.append(("objektbetreuung",
                    f"Ursache klären: {v.symptom} zum {v.runde}. Mal in dieser Wohnung", None))
    return out
