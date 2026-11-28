"""Zuordnen: welcher Vorgang bekommt ein Signal (Spec §3.3, §17.1; R15, R33).

Regeln in dieser Reihenfolge:
1. Das Signal nennt einen Vorgang → dieser.
2. `kein_vorgang` → keiner.
3. Wohnungen = `[signal.wohnung_id]`, sonst `vs.wohnung_ids` (R15). Leer oder nicht
   verstanden → neuer Vorgang `sonstiges` (der Kern trägt `gast_unbekannt` ein).
4. Gleiche Wohnung, gleiche Fallart, gleiches Objekt (R33), offen oder letzter Eintrag
   höchstens 7 Tage alt → dieser.
5. Sonst neuer Vorgang.

Task 17 ersetzt diese Datei um die Haus-Regeln.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from pipeline.modell import Signal, Verstaendnis, Vorgang

NEU_GRUND = "neuer Vorgang"
FENSTER = timedelta(days=7)


def _zuletzt(v: Vorgang) -> datetime:
    return max((e.gemeldet_um for e in v.tagebuch), default=v.eroeffnet_um)


def zuordnen_mit_grund(signal: Signal, vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt,
                       jetzt: datetime, neu: Callable[..., Vorgang],
                       objekt: str = "wohnung") -> list[tuple[Vorgang, str, bool]]:
    """Wie `zuordnen`, je Vorgang mit Grund und ob er neu angelegt wurde."""
    if signal.vorgang_id is not None and signal.vorgang_id in vorgaenge:
        return [(vorgaenge[signal.vorgang_id], "Signal nennt den Vorgang", False)]
    if vs.fallart == "kein_vorgang":
        return []

    wohnungen = [signal.wohnung_id] if signal.wohnung_id else list(vs.wohnung_ids)
    if not wohnungen or vs.klar is False:
        grund = ("nicht verstanden" if vs.klar is False else "keine Wohnung erkennbar")
        v = neu("sonstiges", None, wohnungen, "", objekt="wohnung")
        return [(v, f"{NEU_GRUND} „Sonstiges“: {grund}", True)]

    erste = wohnungen[0]
    passend = [
        v for v in vorgaenge.values()
        if erste in v.wohnung_ids and v.fallart == vs.fallart and v.objekt == objekt
        and (v.status == "offen" or jetzt - _zuletzt(v) <= FENSTER)
    ]
    if passend:
        offen = [v for v in passend if v.status == "offen"]
        v = max(offen or passend, key=lambda x: x.id)
        return [(v, f"gleiche Wohnung, Fallart {v.fallart}, Objekt {v.objekt}", False)]

    haus = welt.wohnung(erste).haus if erste in welt.wohnungen else ""
    v = neu(vs.fallart, vs.symptom, wohnungen, haus, objekt=objekt)
    return [(v, NEU_GRUND, True)]


def zuordnen(signal: Signal, vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt, jetzt: datetime,
             neu: Callable[..., Vorgang], objekt: str = "wohnung") -> list[Vorgang]:
    """Vorgänge, die die Meldungen des Signals bekommen (Spec §3.3)."""
    return [v for v, _, _ in zuordnen_mit_grund(signal, vs, vorgaenge, welt, jetzt, neu, objekt)]
