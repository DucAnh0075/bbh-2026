"""Vorlauf: die Vergangenheit bis zum Schnappschuss lesen (Spec §18 „Vorlauf“).

Strukturiert (immer): Aufträge → Archiv, Schlösser → Gerätestand, Gespräche als Zeitreihe.
Mit `text=True` zusätzlich Stufe 0: Nachrichten laufender und künftiger Aufenthalte der
letzten 21 Tage und ungelesene Mails gehen durch `einliefern`; Nachrichten abgeschlossener
Aufenthalte gehen ins Archiv. Ohne Text (Tests, Szenarien) steht im Archiv nur die
Zeitreihe ohne Inhalt. Danach der Wissensabgleich (Stufe 5, §22 Quelle 3) und die Wächter;
ab `p.vorlauf_um` sind die Wächter scharf.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline import eingang
from pipeline.einstellungen import TZ
from pipeline.protokoll import Zeile
from pipeline.workflows import wissenskonflikt

TEXT_FENSTER = timedelta(days=21)


def _abreise(r) -> datetime:
    try:
        uhr = time.fromisoformat(r.abreise_zeit)
    except (TypeError, ValueError):
        uhr = time(11, 0)
    return datetime.combine(r.abreise, uhr, tzinfo=TZ)


def _auftraege(p, jetzt: datetime) -> int:
    n = 0
    for j in p.reinigungsplan.alle():
        zeit = j.get("fertig") or j.get("geplant")
        if zeit is None or zeit > jetzt or not j.get("wohnung"):
            continue
        familie = "reinigung" if j.get("art") == "housekeeping" else "wartung"
        p.archiv.eintragen(j["wohnung"], zeit, familie, f"auftrag:{j.get('art', '')}",
                           j.get("notiz") or j.get("name") or "")
        n += 1
    return n


def _schloesser(p) -> int:
    for sid, g in (getattr(p.welt, "schloesser", None) or {}).items():
        p.geraete[sid] = {"akku": g.get("batteryLevel"), "status": g.get("status", ""),
                          "zuletzt": g.get("lastSeenAt"),
                          "wohnung": p._wohnung_des_schlosses(sid)}
    return len(p.geraete)


def _gespraeche(p, jetzt: datetime, text: bool) -> tuple[int, int]:
    archiviert = verstanden = 0
    welt = p.welt
    for res, nachrichten in (getattr(welt, "gespraeche", None) or {}).items():
        try:
            r = p.kalender.reservierung(res)
        except KeyError:
            continue
        abgeschlossen = _abreise(r) <= jetzt
        for i, n in enumerate(nachrichten):
            zeit = n.get("zeit")
            if zeit is None or zeit > jetzt:
                continue
            if text and not abgeschlossen and zeit >= jetzt - TEXT_FENSTER:
                p.einliefern(eingang.aus_verlauf(welt, res, i))
                verstanden += 1
            else:
                p.archiv.eintragen(r.wohnung_id, zeit, "gespraech", n.get("rolle", ""),
                                   n.get("text", "") if text else "")
                archiviert += 1
    return archiviert, verstanden


def _mails(p, jetzt: datetime) -> int:
    n = 0
    for m in getattr(p.welt, "mails", None) or []:
        if m.get("read", True):
            continue
        zeit = eingang._zeit(m.get("receivedAt")) or jetzt
        if zeit > jetzt:
            continue
        absender = (m.get("from") or {}).get("name") or "Postfach"
        p.einliefern(eingang.nachricht(zeit, "aussenwelt", absender,
                                       f"{m.get('subject', '')}\n{m.get('body', '')}", p.welt,
                                       quelle="mail"))
        n += 1
    return n


def vorlauf(p, text: bool) -> list[Zeile]:
    start = len(p.protokoll.zeilen)
    jetzt = p.uhr.jetzt()
    auftraege = _auftraege(p, jetzt)
    schloesser = _schloesser(p)
    archiviert, verstanden = _gespraeche(p, jetzt, text)
    mails = _mails(p, jetzt) if text else 0
    p.protokoll.schreiben(
        "EINGANG", f"vorlauf: {auftraege} Aufträge und {archiviert} Nachrichten im Archiv, "
                   f"{schloesser} Schlösser im Gerätestand, {verstanden} Nachrichten und "
                   f"{mails} Mails verstanden")
    p.vorlauf_um = jetzt
    for s in wissenskonflikt.abgleich(p, jetzt):
        p.einliefern(s)
    p._waechter(jetzt)
    return p.protokoll.zeilen[start:]
