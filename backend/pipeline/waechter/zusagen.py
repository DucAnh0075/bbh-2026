"""W4 Zusage fällig (Spec §18, §19, A10): eine Zusage am Vorgang `zusage` ist überfällig,
oder die Bewertungsfrist der Buchung endet in 24 Std. und die Zusage ist offen.
Eskalation: Ticket `<abteilung>/zusage_faellig/<zusage>#n` an die Abteilung der Zusage,
bei Geld an `lead_gaesteservice` (Workflow `hinweis`)."""
from __future__ import annotations

import json
from datetime import datetime, time, timedelta

from pipeline import regeln
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung
from pipeline.waechter import aktiv, als_json, signal, zeit_aus

REGEL = "zusagen"
GELD = frozenset({"entschaedigung_pruefen"})
LEAD_GELD = "lead_gaesteservice"
VOR_BEWERTUNG = timedelta(hours=24)
PUFFER = timedelta(hours=3)          # Entscheidung 3 Std. vor Ende der Bewertungsfrist
SOFORT = timedelta(hours=2)


def bewertung_bis(p, res: str | None) -> datetime | None:
    if not res:
        return None
    try:
        r = p.kalender.reservierung(res)
    except KeyError:
        return None
    tag = r.abreise + timedelta(days=regeln.BEWERTUNGSFRIST_TAGE)
    return datetime.combine(tag, time(23, 59), tzinfo=TZ)


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    signale = []
    for v in sorted(p.vorgaenge.values(), key=lambda v: v.id):
        if v.fallart != "zusage" or v.status == "erledigt":
            continue
        for (fakt, key), wert in sorted(v.stand.items()):
            if fakt != "zusage" or not wert or v.wert("zusage_erfuellt", key):
                continue
            try:
                z = json.loads(wert)
            except ValueError:
                continue
            res = v.geschichte or (key.split("/", 1)[1] if "/" in key else None)
            faellig = zeit_aus(z.get("faellig"))
            ende = bewertung_bis(p, res)
            if faellig is not None and faellig <= jetzt:
                zeit, grund = faellig, f"überfällig seit {faellig:%d.%m. %H:%M}"
            elif ende is not None and ende - VOR_BEWERTUNG <= jetzt < ende:
                zeit, grund = ende - VOR_BEWERTUNG, f"Bewertungsfrist endet {ende:%d.%m. %H:%M}"
            else:
                continue
            art = z.get("art", "sonstiges")
            an = LEAD_GELD if art in GELD else (z.get("abteilung") or "gaesteservice")
            frist = ende - PUFFER if ende is not None and ende - PUFFER > jetzt else jetzt + SOFORT
            auftrag = {"abteilung": an, "frist": frist.isoformat(),
                       "ergebnis": f"Zusage „{art}“ an {res or 'den Gast'} einlösen oder "
                                   f"entscheiden ({grund})",
                       "details": {"zusage": key, "res": res or "", "vorgang": f"V{v.id}",
                                   "von": z.get("von") or ""}}
            signale.append(signal(
                REGEL, f"V{v.id}-{key.replace('/', '-')}", min(zeit, jetzt), fallart="hinweis",
                befund=f"Zusage {art} an V{v.id} {grund}, Eskalation an {an}",
                wohnung=v.wohnung_ids[0] if v.wohnung_ids else None, res=res,
                objekt=f"zusage:{key}",
                meldungen=(Meldung("auftrag", als_json(auftrag), f"{an}/zusage_faellig/{key}"),),
                daten={"zusage_vorgang": v.id, "zusage": key}))
    return signale
