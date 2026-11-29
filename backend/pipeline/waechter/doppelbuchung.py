"""W1 Doppelbuchung (Spec §18, §24): zwei aktive Buchungen derselben Wohnung überschneiden
sich in ihren Zeiten (§17.2). Erkennbar seit der Anlage der späteren Buchung; sie zieht um (A1)."""
from __future__ import annotations

from datetime import datetime

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung
from pipeline.waechter import abreise_um, aktiv, als_json, anreise_um, signal

REGEL = "doppelbuchung"
_FRUEH = datetime.min.replace(tzinfo=TZ)


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    je_wohnung: dict[str, list] = {}
    for r in p.kalender.reservierungen():
        if r.aktiv:
            je_wohnung.setdefault(r.wohnung_id, []).append(r)
    signale = []
    for w in sorted(je_wohnung):
        liste = sorted(je_wohnung[w], key=lambda r: (r.anreise, r.id))
        for i, a in enumerate(liste):
            for b in liste[i + 1:]:
                if not (anreise_um(a) < abreise_um(b) and anreise_um(b) < abreise_um(a)):
                    continue
                if max(abreise_um(a), abreise_um(b)) <= jetzt:
                    continue
                spaeter = max((a, b), key=lambda r: (getattr(r, "erstellt", None) or _FRUEH, r.id))
                bleibt = a if spaeter is b else b
                zeit = min(getattr(spaeter, "erstellt", None) or jetzt, jetzt)
                daten = {"bleibt": bleibt.id, "zieht_um": spaeter.id,
                         "reservierungen": sorted([a.id, b.id])}
                befund = (f"{bleibt.id} und {spaeter.id} überschneiden sich in "
                          f"{p.welt.wohnung(w).name if w in p.welt.wohnungen else w}; "
                          f"{spaeter.id} (später angelegt) zieht um")
                signale.append(signal(
                    REGEL, f"{daten['reservierungen'][0]}-{daten['reservierungen'][1]}", zeit,
                    fallart="doppelbuchung", befund=befund, wohnung=w, res=spaeter.id,
                    meldungen=(Meldung("doppelbuchung", als_json(daten)),), daten=daten))
    return signale
