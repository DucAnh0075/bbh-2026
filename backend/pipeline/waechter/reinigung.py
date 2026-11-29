"""W8 Reinigung plausibel (Spec §18): eine Abreise-Reinigung ist in weniger als
`regeln.PLAUSIBEL_ANTEIL` (40 %) des Medians der Wohnung „fertig“ → Vorgang `nicht_sauber`
mit Symptom `unsauber_verdacht` (Nachkontrolle mit Scan vor der nächsten Anreise).
Median aus den anderen abgeschlossenen Abreise-Reinigungen der Wohnung; ohne sie keine Aussage."""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta

from pipeline import regeln
from pipeline.modell import Meldung
from pipeline.waechter import aktiv, anreise_um, signal

REGEL = "reinigung"
FERTIG = "finished"
FENSTER = timedelta(days=7)


def _dauer(j) -> timedelta | None:
    if j.get("fertig") is None or j.get("geplant") is None or j["fertig"] <= j["geplant"]:
        return None
    return j["fertig"] - j["geplant"]


def _min(d: timedelta) -> str:
    m = int(d.total_seconds() // 60)
    return f"{m} Min." if m < 120 or m % 60 else f"{m // 60} Std."


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    plan = p.reinigungsplan
    signale = []
    for j in sorted(plan.alle(), key=lambda j: j["id"]):
        w, fertig, dauer = j.get("wohnung"), j.get("fertig"), _dauer(j)
        if (not w or dauer is None or fertig > jetzt or fertig < jetzt - FENSTER
                or not plan.ist_abreise(j)):
            continue
        andere = [d for o in plan.alle()
                  if o is not j and o.get("wohnung") == w and o.get("status") == FERTIG
                  and plan.ist_abreise(o) and (d := _dauer(o)) is not None]
        if not andere:
            continue
        median = statistics.median(sorted(andere))
        if dauer >= median * regeln.PLAUSIBEL_ANTEIL:
            continue
        naechste = sorted((anreise_um(r), r.id) for r in p.kalender.reservierungen()
                          if r.aktiv and r.wohnung_id == w and anreise_um(r) >= fertig)
        res = naechste[0][1] if naechste else None
        befund = (f"Reinigung „{j.get('name') or 'Abreise'}“ am {j['geplant']:%d.%m.} nach {_min(dauer)} fertig, Median {_min(median)}: "
                  "Verdacht, Nachkontrolle mit Scan vor der Anreise"
                  + (f" {res}" if res else ""))
        signale.append(signal(
            REGEL, j["id"], fertig, fallart="nicht_sauber", symptom="unsauber_verdacht",
            befund=befund, wohnung=w, res=res, meldungen=(Meldung("defekt", "ja", w),),
            daten={"job": j["id"], "dauer_min": dauer.total_seconds() / 60,
                   "median_min": median.total_seconds() / 60}))
    return signale
