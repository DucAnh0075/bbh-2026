"""Workflow „Nicht sauber“ (Spec §6, Task 18; R17).

Das Soll hängt nur vom Stand ab. „Heute“ ist der Tag, seit dem `defekt` gilt (R17),
nie die Uhr. Ein neuer Scan „bereit“ (`bezugsfertig=ja`) erledigt die Nacharbeit.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import gast_info

QUELLE = "Spec §6"
FAKTEN: set[str] = {"defekt", "bezugsfertig", "nachscan"}

ANREISE_UHR = time(15, 0)       # Übergabe an den Gast, Frist 3 Stunden davor


def _nacharbeit(v) -> str:
    art = "nachkontrolle" if v.symptom == "unsauber_verdacht" else "nacharbeit"
    return f"reinigung/{art}#{v.runde}"


def _nachscan(v, raum: str) -> str:
    return f"reinigung/nachscan/{raum}#{v.runde}"


def _raeume(v) -> list[str]:
    """Räume, für die ein Nachscan gilt (R41: Fakt `nachscan=ja`, Bezug Raum oder `allgemein`)."""
    return sorted(b for (f, b), x in v.stand.items() if f == "nachscan" and x == "ja")


def _frist(v, k, w: str, seit: datetime, res) -> datetime:
    if res is not None:
        return seit + timedelta(hours=2)
    anreise = k.kalender.naechste_anreise(w, seit.date())
    if anreise is not None:
        return datetime.combine(anreise, ANREISE_UHR, tzinfo=seit.tzinfo) - timedelta(hours=3)
    return v.eroeffnet_um + timedelta(hours=24)


def _seit(v, w: str) -> datetime:
    return v.seit.get(("defekt", w)) or v.eroeffnet_um


def _gast(v, k, w: str):
    """Reservierung, die zum Zeitpunkt des Befunds in der Wohnung wohnt."""
    return k.kalender.anwesend(w, _seit(v, w))


def _info(v, k, res, code, seit):
    return gast_info.ticket(v, res, code, seit + timedelta(minutes=15), welt=k.welt)


def soll(v, k) -> list[SollTicket]:
    w = v.wohnung_ids[0]
    seit = _seit(v, w)
    res = _gast(v, k, w)
    wert = v.wert("defekt", w)
    out: list[SollTicket] = []

    if wert == "ja":
        stadt = k.welt.wohnung(w).stadt
        reinigung = k.welt.reinigung(stadt)
        frist = _frist(v, k, w, seit, res)
        out.append(SollTicket(
            schluessel=_nacharbeit(v), abteilung="reinigung", aktion="auftrag",
            ergebnis="Wohnung nacharbeiten und mit neuem Scan bestätigen", frist=frist,
            details=(("an", reinigung["name"] if reinigung else ""), ("wohnung", w)),
            nachweis="bezugsfertig"))
        if res is not None:
            out.append(_info(v, k, res, "wir_klaeren", seit))
    elif wert == "nein" and res is not None:
        out.append(_info(v, k, res, "behoben", seit))

    raeume = _raeume(v)
    if raeume and wert != "nein":
        reinigung = k.welt.reinigung(k.welt.wohnung(w).stadt)
        frist = _frist(v, k, w, seit, res)
        for raum in raeume:
            out.append(SollTicket(
                schluessel=_nachscan(v, raum), abteilung="reinigung", aktion="auftrag",
                ergebnis=(f"Raum {raum} war im Scan nicht zu beurteilen: nachsehen und "
                          "mit neuem Scan bestätigen") if raum != "allgemein" else
                         "Scan war nicht eindeutig: Wohnung nachsehen und mit neuem Scan bestätigen",
                frist=frist,
                details=(("an", reinigung["name"] if reinigung else ""), ("wohnung", w), ("raum", raum)),
                nachweis="bezugsfertig"))
    return out


def erledigt(v, k) -> set[str]:
    w = v.wohnung_ids[0]
    key = _nacharbeit(v)
    fertig: set[str] = set()
    if v.wert("bezugsfertig", w) == "ja" or v.wert("erledigt", key) == "ja":
        fertig.add(key)
    for raum in _raeume(v):
        k2 = _nachscan(v, raum)
        if v.wert("bezugsfertig", w) == "ja" or v.wert("erledigt", k2) == "ja":
            fertig.add(k2)
    for key2, t in v.tickets.items():
        if key2.startswith("gaestekommunikation/info/") and t.status in ("ausgefuehrt", "erledigt"):
            fertig.add(key2)       # R36: gesendete Gast-Informationen bleiben erledigt
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    w = v.wohnung_ids[0]
    if v.wert("bezugsfertig", w) == "ja" and v.wert("defekt", w) == "ja":
        return [(v.id, Meldung("defekt", "nein", w))]
    return []


def abgeschlossen(v, k) -> bool:
    w = v.wohnung_ids[0]
    defekt = v.wert("defekt", w)
    if defekt == "nein":
        return True
    # R41: reiner Nachscan ohne Befund endet mit dem bestätigenden Scan
    return defekt is None and bool(_raeume(v)) and v.wert("bezugsfertig", w) == "ja"
