"""W6 Frühere Meldungen (Spec §18, §30): ein offener Vorgang mit einem Symptom aus
`regeln.FAMILIE`; im Archiv derselben Wohnung Meldungen derselben Familie in 12 Monaten,
dazu abgeschlossene Wartungsaufträge, deren Ausführende laut Personenverzeichnis das Gewerk
des Symptoms haben (`regeln.GEWERK`, `regeln.VERZEICHNIS_GEWERK`). Ergebnis: Fakt
`fruehere_meldungen` am Vorgang; ab der zweiten Meldung insgesamt (also ab einer früheren)
ein Vorgang `ursache` an der Wohnung."""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline import regeln
from pipeline.modell import Meldung
from pipeline.waechter import aktiv, signal

REGEL = "fruehere"
ZEITRAUM = timedelta(days=365)
OHNE = frozenset({"ursache", "hinweis"})


def familie(symptom: str | None) -> str | None:
    return next((f for f, symptome in regeln.FAMILIE.items() if symptom in symptome), None)


def belege(p, w: str, symptom: str, bis: datetime) -> list[dict]:
    fam = familie(symptom)
    ab = bis - ZEITRAUM
    liste = [{"zeit": e.zeit.isoformat(), "quelle": e.quelle, "kurz": e.kurz}
             for e in p.archiv.fruehere(w, fam, ab) if e.zeit < bis]
    gewerk = regeln.GEWERK.get(symptom)
    personen = {x.get("name"): x for x in p.welt.personen}
    for j in p.reinigungsplan.alle():
        fertig = j.get("fertig")
        if (j.get("wohnung") != w or j.get("art") == "housekeeping" or fertig is None
                or not (ab <= fertig < bis)):
            continue
        wer = [personen[n.strip()] for n in (j.get("wer") or "").split(",") if n.strip() in personen]
        if gewerk and any(gewerk in p.welt.gewerke(x) for x in wer):
            liste.append({"zeit": fertig.isoformat(), "quelle": f"auftrag:{j['id']}",
                          "kurz": j.get("notiz") or j.get("name") or ""})
    return sorted(liste, key=lambda b: b["zeit"])


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    signale = []
    for v in sorted(p.vorgaenge.values(), key=lambda v: v.id):
        fam = familie(v.symptom)
        if (fam is None or v.fallart in OHNE or v.status == "erledigt" or not v.wohnung_ids
                or v.umfang == "haus"):
            continue
        w = v.wohnung_ids[0]
        liste = belege(p, w, v.symptom, v.eroeffnet_um)
        if not liste:
            continue
        n = len(liste)
        zeit = min(v.eroeffnet_um, jetzt)
        signale.append(signal(
            REGEL, f"V{v.id}", zeit, fallart=v.fallart, symptom=v.symptom,
            befund=f"V{v.id}: {n} frühere Meldung(en) der Familie {fam} in 12 Monaten",
            wohnung=w, vorgang=v.id, objekt=v.objekt,
            meldungen=(Meldung("fruehere_meldungen", str(n)),), daten={"belege": liste}))
        signale.append(signal(
            REGEL, f"ursache-{w}-{fam}", zeit, fallart="ursache", symptom=v.symptom,
            befund=f"{n + 1} Meldungen der Familie {fam} in 12 Monaten: Ursache klären",
            wohnung=w, objekt=f"familie:{fam}",
            meldungen=(Meldung("fruehere_meldungen", str(n)),),
            daten={"belege": liste, "anlass": v.id}))
    return signale
