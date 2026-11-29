"""W2 Schloss-Akku (Spec §18, §23): Akku ≤ `regeln.AKKU_SCHWELLE` oder Schloss offline, und
jemand ist da oder reist in 48 Std. an → Vorgang `zugang` am Zugangspunkt des Schlosses."""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline import regeln
from pipeline.modell import Meldung
from pipeline.waechter import aktiv, anreise_um, signal, zeit_aus

REGEL = "akku"
VORLAUF = timedelta(hours=48)


def _wohnung(p, schloss: str) -> str | None:
    codes = getattr(p, "zugangscodes", None)
    if hasattr(codes, "wohnung_des_schlosses"):
        return codes.wohnung_des_schlosses(schloss)
    zuordnung = getattr(codes, "schloesser", None) or {}
    return next((w for w, s in zuordnung.items() if s == schloss), None)


def _zugangspunkt(p, schloss: str, w: str) -> str:
    for schritt in p.welt.check_in_schritte(w):
        if (schritt.get("lock") or {}).get("smartLockResourceId") == schloss:
            return f"zugang:{schritt.get('accessPoint') or 'apartment_door'}"
    return "zugang:apartment_door"


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    signale = []
    for sid, g in sorted((getattr(p.welt, "schloesser", None) or {}).items()):
        prozent = g.get("batteryLevel")
        offline = g.get("status") == "offline"
        schwach = prozent is not None and prozent <= regeln.AKKU_SCHWELLE
        if not (schwach or offline):
            continue
        w = _wohnung(p, sid)
        if w is None:
            continue
        da = p.kalender.anwesend(w, jetzt)
        anreisen = sorted((anreise_um(r), r) for r in p.kalender.reservierungen()
                          if r.aktiv and r.wohnung_id == w and jetzt < anreise_um(r) <= jetzt + VORLAUF)
        if da is None and not anreisen:
            continue
        gesehen = zeit_aus(g.get("lastSeenAt")) or jetzt
        ab = gesehen if da is not None else max(gesehen, anreisen[0][0] - VORLAUF)
        zeit = min(ab, jetzt)
        grund = "offline" if offline and not schwach else f"Akku {prozent} %"
        wer = (f"{da.id} ist da" if da is not None
               else f"Anreise {anreisen[0][1].id} am {anreisen[0][0]:%d.%m. %H:%M}")
        meldungen = [Meldung("defekt", "ja")]
        if prozent is not None:
            meldungen.append(Meldung("akku_prozent", str(prozent), sid))
        signale.append(signal(
            REGEL, sid, zeit, fallart="zugang", symptom="schloss_akku" if schwach else "zugang_fehlgeschlagen",
            befund=f"Schloss {sid}: {grund}, {wer}", wohnung=w,
            res=da.id if da is not None else None, objekt=_zugangspunkt(p, sid, w),
            meldungen=meldungen, daten={"schloss": sid, "prozent": prozent, "offline": offline}))
    return signale
