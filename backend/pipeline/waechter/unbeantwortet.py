"""W3 Unbeantworteter Gast (Spec §18): die letzten Gastnachrichten einer Buchung haben keine
Antwort eines Menschen (Auto-Antworten zählen nicht). Frist in der Schicht der
Gästekommunikation 15 Min., außerhalb 15 Min. nach Schichtbeginn (nachts bis 07:15).
Ticket `gaestekommunikation/antworten/<res>#n` an der Gastgeschichte (Workflow `hinweis`).
Antwortet ein Mensch, meldet die Regel das Ticket erledigt.

Quelle ist der Gesprächsverlauf `welt.gespraeche` (Vorlauf); Live-Nachrichten zählen, sobald
der Kern sie dort anhängt (KERN-BEDARF im Bericht von Task 26)."""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline.modell import Meldung
from pipeline.waechter import aktiv, als_json, signal
from pipeline.welt import zeitfenster

REGEL = "unbeantwortet"
ABTEILUNG = "gaestekommunikation"
MASCHINE = frozenset({"gast", "auto_reply", "automatik"})   # keine Antwort eines Menschen
ANTWORTZEIT = timedelta(minutes=15)
FENSTER = timedelta(days=21)
SCHICHT = (time(7, 0), time(23, 0))                          # ohne Personenverzeichnis


def basis(res: str) -> str:
    return f"{ABTEILUNG}/antworten/{res}"


def _in_schicht(p, zeit: datetime, team: dict | None) -> bool:
    verfuegbar = ((team or {}).get("attributes") or {}).get("availability")
    if team is not None and zeitfenster(verfuegbar):
        return p.welt.erreichbar(team, zeit, ohne="on call")   # K5: Rufbereitschaft ist keine Schicht
    return SCHICHT[0] <= zeit.time() < SCHICHT[1]


def frist(p, zeit: datetime, stadt: str) -> datetime:
    team = p.welt.team(ABTEILUNG, stadt)
    if _in_schicht(p, zeit, team):
        return zeit + ANTWORTZEIT
    z = zeit.replace(second=0, microsecond=0)
    z += timedelta(minutes=15 - z.minute % 15)
    for _ in range(4 * 72):
        if _in_schicht(p, z, team):
            return z + ANTWORTZEIT
        z += timedelta(minutes=15)
    return zeit + ANTWORTZEIT


def _offen(nachrichten: list[dict], jetzt: datetime) -> tuple[datetime | None, datetime | None]:
    """(erste unbeantwortete Gastnachricht, letzte Antwort eines Menschen)."""
    offen_seit = antwort = None
    for n in nachrichten:
        zeit = n.get("zeit")
        if zeit is None or zeit > jetzt:
            continue
        if n.get("rolle") == "gast":
            offen_seit = offen_seit or zeit
        elif n.get("rolle") not in MASCHINE:
            offen_seit, antwort = None, zeit
    return offen_seit, antwort


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    signale = []
    for res, nachrichten in sorted((getattr(p.welt, "gespraeche", None) or {}).items()):
        try:
            r = p.kalender.reservierung(res)
        except KeyError:
            continue
        w = r.wohnung_id
        offen_seit, antwort = _offen(nachrichten, jetzt)
        objekt = f"antworten:{res}"
        if offen_seit is not None and offen_seit >= jetzt - FENSTER:
            stadt = p.welt.wohnung(w).stadt if w in p.welt.wohnungen else ""
            bis = frist(p, offen_seit, stadt)
            auftrag = {"abteilung": ABTEILUNG, "frist": bis.isoformat(),
                       "ergebnis": f"Gast {res} antworten (wartet seit {offen_seit:%d.%m. %H:%M})",
                       "details": {"res": res, "seit": offen_seit.isoformat()}}
            signale.append(signal(
                REGEL, f"{res}-{offen_seit:%Y%m%d%H%M}", offen_seit, fallart="hinweis",
                befund=f"Gast {res} wartet seit {offen_seit:%d.%m. %H:%M} auf eine Antwort, "
                       f"Frist {bis:%d.%m. %H:%M}",
                wohnung=w, res=res, objekt=objekt,
                meldungen=(Meldung("auftrag", als_json(auftrag), basis(res)),)))
        elif antwort is not None:
            for v in p.vorgaenge.values():
                if v.fallart != "hinweis" or v.objekt != objekt or v.status == "erledigt":
                    continue
                key = f"{basis(res)}#{v.runde}"
                t = v.tickets.get(key)
                if t is None or t.status == "erledigt" or v.wert("erledigt", key) == "ja":
                    continue
                signale.append(signal(
                    REGEL, f"{res}-antwort-{antwort:%Y%m%d%H%M}", antwort, fallart="hinweis",
                    befund=f"Gast {res} hat um {antwort:%H:%M} eine Antwort bekommen",
                    wohnung=w, res=res, vorgang=v.id, objekt=objekt, fund=False,
                    meldungen=(Meldung("erledigt", "ja", key),)))
    return signale
