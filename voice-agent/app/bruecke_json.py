"""Ableitungen aus einem vollständigen Vorgang (Form von backend/docs/api-beispiel/vorgang.json). Owner: Session 2.

Gilt für den Beispielmodus und den Echtmodus der Brücke gleich: Der Echtmodus baut erst den vollständigen Vorgang
(`vorgang`-Dict wie in der Beispieldatei), alle Listen hier werden daraus abgeleitet. Vertrag: INTEGRATION.md §5.
Felder sind deutsch wie im Backend. Erweiterungen nur durch neue Felder.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Iterator

# Ticket-Status, die noch Arbeit bedeuten (alles außer erledigt und zurückgezogen).
OFFEN = {"offen", "wartet_freigabe", "wartet_beruhigung", "ausgefuehrt", "blockiert"}

LISTEN_FELDER = ("id", "titel", "fallart", "objekt", "status", "stufe", "wohnung", "gast", "dringlichkeit")


def alle_tickets(tickets: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Alle Tickets eines Baums, Eltern vor Kindern."""
    for t in tickets:
        yield t
        yield from alle_tickets(t.get("kinder") or [])


def ticket_finden(vorgaenge: Iterable[dict[str, Any]], ticket_id: str) -> tuple[dict, dict] | None:
    for v in vorgaenge:
        for t in alle_tickets(v.get("tickets") or []):
            if t.get("id") == ticket_id:
                return v, t
    return None


def listeneintrag(v: dict[str, Any]) -> dict[str, Any]:
    """GET /vorgaenge: genau die Felder aus §5, `weg` nur mit `aktuell`."""
    out = {k: v.get(k) for k in LISTEN_FELDER}
    out["weg"] = {"aktuell": (v.get("weg") or {}).get("aktuell")}
    out["offene_tickets"] = sum(1 for t in alle_tickets(v.get("tickets") or []) if t.get("status") in OFFEN)
    out["freigaben_offen"] = list(v.get("freigaben_offen") or [])
    return out


def abteilung(vorgaenge: Iterable[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """GET /abteilung/{name}: Tickets dieser Abteilung oder Person über alle Vorgänge, flach, gleiche Ticket-Form,
    dazu `vorgang_id` und `vorgang_titel`. Dazu Tickets, die bei ihr auf Freigabe warten (`freigabe_bei`)."""
    n = name.strip().lower()
    out = []
    for v in vorgaenge:
        for t in alle_tickets(v.get("tickets") or []):
            if n in {str(t.get("abteilung") or "").lower(), str(t.get("an") or "").lower(),
                     str(t.get("freigabe_bei") or "").lower()}:
                out.append({**t, "vorgang_id": v.get("id"), "vorgang_titel": v.get("titel")})
    return out


def _naechster_schritt(v: dict[str, Any]) -> tuple[str | None, str | None]:
    """(was als Nächstes passiert, bis wann) aus Gast-Sicht: letzte Gastnachricht, früheste offene Frist."""
    nachrichten = [t for t in alle_tickets(v.get("tickets") or [])
                   if t.get("aktion") in ("nachricht", "angebot") and t.get("status") != "zurueckgezogen"]
    schritt = nachrichten[-1].get("ergebnis") if nachrichten else None
    fristen = sorted(t["frist"] for t in alle_tickets(v.get("tickets") or [])
                     if t.get("frist") and t.get("status") in OFFEN)
    return schritt, (fristen[0] if fristen else None)


def _basis(ticket_id: str) -> str:
    """Nachrichten-ID ohne Versions-Anhang ('…#1.v3' oder '…#1.70e2d1' -> '…#1')."""
    kopf, raute, rest = (ticket_id or "").rpartition("#")
    return f"{kopf}{raute}{rest.split('.', 1)[0]}" if raute else ticket_id


def gast(vorgaenge: Iterable[dict[str, Any]], reservierung_id: str) -> dict[str, Any]:
    """GET /gast/{reservierung_id}: nur was der Gast sehen darf. Keine Abteilungen, keine Beträge, keine Codes."""
    sicht: list[dict[str, Any]] = []
    nachrichten: list[dict[str, Any]] = []
    for v in vorgaenge:
        if (v.get("gast") or {}).get("reservierung_id") != reservierung_id:
            continue
        schritt, bis = _naechster_schritt(v)
        sicht.append({"titel": v.get("titel"), "status": v.get("status"), "naechster_schritt": schritt,
                      "naechstes_update": bis})
        tagebuch = v.get("tagebuch") or []
        ersatz_zeit = tagebuch[-1].get("zeit") if tagebuch else None  # Ticket ohne Sendezeit: letzter Eintrag
        for t in alle_tickets(v.get("tickets") or []):
            if t.get("aktion") in ("nachricht", "angebot") and t.get("status") in ("ausgefuehrt", "erledigt"):
                m = re.search(r"\.v(\d+)$", t.get("id", ""))
                nachrichten.append({"zeit": t.get("gesendet_um") or ersatz_zeit,
                                    "text": t.get("text") or t.get("ergebnis"),
                                    "version": t.get("version") or (int(m.group(1)) if m else None),
                                    "ticket": t.get("id"), "gesendet_um": t.get("gesendet_um"),
                                    "_basis": _basis(t.get("id", ""))})
    nachrichten.sort(key=lambda n: n.get("zeit") or "")
    zaehler: dict[str, int] = {}
    for n in nachrichten:  # Version = laufende Nummer je Nachricht, wenn die ID keine `.vN` trägt
        zaehler[n["_basis"]] = zaehler.get(n["_basis"], 0) + 1
        if n["version"] is None:
            n["version"] = zaehler[n["_basis"]]
        del n["_basis"]
    return {"reservierung_id": reservierung_id, "vorgaenge": sicht, "nachrichten": nachrichten}


def finanzen(vorgaenge: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """GET /finanzen: alle Buchungen (mit `vorgang_id`) und der Saldo je Vorgang."""
    buchungen: list[dict[str, Any]] = []
    je_vorgang: list[dict[str, Any]] = []
    for v in vorgaenge:
        f = v.get("finanzen") or {}
        je_vorgang.append({"vorgang_id": v.get("id"), "titel": v.get("titel"),
                           "zugesagt_eur": f.get("zugesagt_eur", 0), "gebucht_eur": f.get("gebucht_eur", 0)})
        buchungen += [{**b, "vorgang_id": v.get("id")} for b in f.get("buchungen") or []]
    buchungen.sort(key=lambda b: b.get("zeit") or "")
    return {"buchungen": buchungen, "je_vorgang": je_vorgang,
            "summe": {"zugesagt_eur": sum(x["zugesagt_eur"] or 0 for x in je_vorgang),
                      "gebucht_eur": sum(x["gebucht_eur"] or 0 for x in je_vorgang)}}


_ZEILE = re.compile(r"^(\d{1,2}:\d{2})\s+(\S+)\s+(.*)$")


def protokoll_zeile(nr: int, text: str, vorgang_id: int | None = None) -> dict[str, Any]:
    """'09:00  EINGANG   Gast M1: Dusche nur kalt' -> {nr, zeit, art, text, vorgang_id}."""
    m = _ZEILE.match(text.strip())
    if not m:
        return {"nr": nr, "zeit": None, "art": None, "text": text.strip(), "vorgang_id": vorgang_id}
    return {"nr": nr, "zeit": m.group(1), "art": m.group(2), "text": m.group(3), "vorgang_id": vorgang_id}


def protokoll(zeilen: list[dict[str, Any]], seit: int = 0) -> dict[str, Any]:
    """GET /protokoll?seit=n: Zeilen ab Nummer n, dazu die Nummer für die nächste Abfrage."""
    neu = [z for z in zeilen if z["nr"] >= seit]
    letzte = zeilen[-1]["nr"] if zeilen else 0
    return {"zeilen": neu, "naechste": letzte + 1}
