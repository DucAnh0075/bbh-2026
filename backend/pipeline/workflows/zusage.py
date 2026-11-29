"""Workflow „Zusage“ (Spec §19, §17.4).

Jede Zusage aus einer ausgehenden Nachricht (Team, Auto-Antwort) ist ein Fakt `zusage`
am Vorgang der Gastgeschichte, Bezug `<art>/<res>`, Wert JSON mit `art, wert, abteilung,
faellig, von`. Die Zusage gilt (Schritt 6): Spät-Checkout und Früh-Check-in werden sofort
umgesetzt (Rechnung aus `workflows/checkzeiten.py`), jede andere Zusage bekommt ein Ticket
bei ihrem Besitzer mit der Fälligkeit als Frist. Ist eine Zusage umgesetzt, meldet der
Workflow `zusage_erfuellt=ja` (für den Wächter W4).
"""
from __future__ import annotations

import json
from datetime import datetime

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import checkzeiten

QUELLE = "Spec §19"
FAKTEN: set[str] = {"reinigung_frueheste_start", "ergebnis", "ankunft_eta"}

ZEITEN = ("spaet_checkout", "frueh_checkin")
NAMEN = {
    "rueckmeldung": "Rückmeldung an den Gast", "entschaedigung_pruefen": "Entschädigung prüfen",
    "rueckruf": "Gast zurückrufen", "spaete_anreise_ok": "Späte Anreise ermöglichen",
    "sonstiges": "Zusage einhalten",
}


def _zusagen(v) -> list[tuple[str, dict]]:
    """(Schlüssel `<art>/<res>`, Daten) je Zusage, in Reihenfolge der Schlüssel."""
    liste = []
    for (fakt, bezug), wert in sorted(v.stand.items()):
        if fakt != "zusage" or not wert:
            continue
        try:
            daten = json.loads(wert)
        except ValueError:
            daten = {"art": bezug.split("/", 1)[0], "wert": ""}
        liste.append((bezug, daten))
    return liste


def _res(k, schluessel: str):
    res_id = schluessel.split("/")[1] if "/" in schluessel else ""   # `<art>/<res>[/<n>]`
    try:
        return k.kalender.reservierung(res_id)
    except KeyError:
        return None


def _faellig(daten: dict) -> datetime | None:
    roh = daten.get("faellig")
    if not roh:
        return None
    try:
        z = datetime.fromisoformat(roh)
    except ValueError:
        return None
    return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)


def _besitzer_key(v, schluessel: str, daten: dict) -> str:
    abteilung = daten.get("abteilung") or "gaestekommunikation"
    return f"{abteilung}/zusage/{schluessel}#{v.runde}"


def _plaene(v, k):
    """(Zusage-Schlüssel, Plan) für Spät-Checkout und Früh-Check-in."""
    out = []
    for schluessel, daten in _zusagen(v):
        art = daten.get("art") or schluessel.split("/", 1)[0]
        if art not in ZEITEN:
            continue
        res = _res(k, schluessel)
        if res is None:
            continue
        rechnen = checkzeiten.spaet if art == "spaet_checkout" else checkzeiten.frueh
        out.append((schluessel, rechnen(v, k, res, daten.get("wert", ""), gegeben=True)))
    return out


def _besitzer(v) -> list[tuple[str, SollTicket]]:
    """Andere Zusagen: Ticket beim Besitzer (Abteilung der Zusage), Frist = Fälligkeit."""
    out = []
    for schluessel, daten in _zusagen(v):
        art = daten.get("art") or schluessel.split("/", 1)[0]
        if art in ZEITEN:
            continue
        abteilung = daten.get("abteilung") or "gaestekommunikation"
        wert = daten.get("wert") or ""
        out.append((schluessel, SollTicket(
            schluessel=_besitzer_key(v, schluessel, daten), abteilung=abteilung, aktion="auftrag",
            ergebnis=f"Zusage einhalten: {NAMEN.get(art, art)}" + (f" ({wert})" if wert else ""),
            frist=_faellig(daten), details=(("zusage", schluessel),),
            nachweis="zusage_erfuellt")))
    return out


def _umgesetzt(v, k, plan) -> bool:
    """Die Zusage ist umgesetzt, wenn ihre sofortigen Tickets (Verschieben, Nachricht)
    erledigt sind; Aufträge wie die Zusatzkraft haben ihren eigenen Nachweis."""
    for s in plan.tickets:
        if s.aktion in ("auftrag", "sperre"):
            continue
        t = v.tickets.get(s.schluessel)
        if t is None or t.status != "erledigt":
            return False
    return True


# ---------------------------------------------------------------- Schnittstelle (T9, R47)


def soll(v, k) -> list[SollTicket]:
    out = [s for _, p in _plaene(v, k) for s in p.tickets]
    out += [s for _, s in _besitzer(v)]
    return out


def erledigt(v, k) -> set[str]:
    fertig: set[str] = set()
    for _, p in _plaene(v, k):
        fertig |= checkzeiten.plan_erledigt(v, k, p)
    for schluessel, s in _besitzer(v):
        if (v.wert("zusage_erfuellt", schluessel) == "ja" or v.wert("erledigt", s.schluessel) == "ja"
                or v.wert("ergebnis", s.schluessel)):
            fertig.add(s.schluessel)
    return fertig


def widersprueche(v, k) -> list[str]:
    """Texte für `WIDERSPR` (KERN-BEDARF: der Kern schreibt sie einmal je Vorgang)."""
    return [t for _, p in _plaene(v, k) if (t := checkzeiten.widerspruch(v, k, p)) is not None]


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    """Klick „erledigt“ auf ein Besitzer-Ticket erfüllt die Zusage."""
    for t in v.tickets.values():
        if t.soll.schluessel == schluessel and t.soll.detail("zusage"):
            return [Meldung("zusage_erfuellt", "ja", t.soll.detail("zusage"))]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    """Umgesetzte Zeit-Zusagen melden `zusage_erfuellt=ja` (einmal)."""
    out = []
    for schluessel, p in _plaene(v, k):
        if v.wert("zusage_erfuellt", schluessel) != "ja" and _umgesetzt(v, k, p):
            out.append((v.id, Meldung("zusage_erfuellt", "ja", schluessel)))
    return out


def abgeschlossen(v, k) -> bool:
    for schluessel, p in _plaene(v, k):
        if not checkzeiten.plan_fertig(v, k, p):
            return False
    return all(v.wert("zusage_erfuellt", schluessel) == "ja"
               or v.wert("erledigt", s.schluessel) == "ja" for schluessel, s in _besitzer(v))
