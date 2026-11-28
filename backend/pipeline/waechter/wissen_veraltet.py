"""W10 Wissen veraltet (Spec §18, §22): ein Wissenseintrag zu einem Gerät
(`regeln.THEMA_GERAET`: Tag → Gerät) ist älter als die letzte abgeschlossene Wartung an
diesem Gerät in einer verknüpften Wohnung → Vorgang `wissenskonflikt` am Objekt
`geraet:<Gerät>`. Ein Wartungsauftrag gilt dem Gerät, wenn sein Name oder seine Notiz den
Gerätenamen der Ausstattung nennt (strukturierte Auftragsdaten, kein Gast- oder Mailtext)."""
from __future__ import annotations

from datetime import datetime

from pipeline import regeln
from pipeline.modell import Meldung
from pipeline.waechter import aktiv, als_json, signal

REGEL = "wissen_veraltet"


def _wartung(p, w: str, geraet: str, jetzt: datetime) -> dict | None:
    name = geraet.lower()
    treffer = [j for j in p.reinigungsplan.alle()
               if j.get("wohnung") == w and j.get("art") != "housekeeping"
               and j.get("fertig") is not None and j["fertig"] <= jetzt
               and name in f"{j.get('name', '')} {j.get('notiz', '')}".lower()]
    return max(treffer, key=lambda j: j["fertig"]) if treffer else None


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    signale = []
    eintraege = p.wissen.eintraege() if getattr(p, "wissen", None) is not None else p.welt.wissen
    for e in sorted(eintraege, key=lambda e: e["id"]):
        geraete = sorted({regeln.THEMA_GERAET[t] for t in e.get("tags") or [] if t in regeln.THEMA_GERAET})
        revision = e.get("revision")
        if not geraete or revision is None:
            continue
        for w in sorted(p.welt.wohnungen):
            if all(x["id"] != e["id"] for x in p.welt.wissen_fuer(w)):
                continue
            for geraet in geraete:
                j = _wartung(p, w, geraet, jetzt)
                if j is None or j["fertig"] <= revision:
                    continue
                daten = {"eintrag": e["id"], "revision": revision.isoformat(), "geraet": geraet,
                         "wartung": j.get("name") or "Wartung", "wartung_fertig": j["fertig"].isoformat()}
                signale.append(signal(
                    REGEL, f"{e['id']}-{w}", min(j["fertig"], jetzt), fallart="wissenskonflikt",
                    befund=f"Wissen {e['id']} ({geraet}, Stand {revision:%d.%m.%Y}) ist älter als "
                           f"der Wartung „{j.get('name') or 'Wartung'}“ vom {j['fertig']:%d.%m.%Y}",
                    wohnung=w, objekt=f"geraet:{geraet}",
                    meldungen=(Meldung("veraltet", als_json(daten), e["id"]),),
                    daten={**daten, "job": j["id"]}))
    return signale
