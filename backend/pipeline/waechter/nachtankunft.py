"""W9 Nachtankunft (Spec §18): Anreise-ETA zwischen 23:00 und 06:00. Ist laut
Personenverzeichnis zur Ankunft niemand im Nachtdienst, fehlt ein Dienst → Ticket
`lead_gaesteservice/nachtdienst/<anreisetag>#n` (Workflow `hinweis`). Das Schloss der
Wohnung steht als Detail im Ticket. Eine ETA vor 06:00 heißt die Nacht nach dem Anreisetag."""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline import regeln
from pipeline.modell import Meldung
from pipeline.waechter import aktiv, als_json, signal, zeitpunkt

REGEL = "nachtankunft"
ABTEILUNG = "lead_gaesteservice"
NACHT = (time(23, 0), time(6, 0))
VORHER = timedelta(hours=6)


def ankunft(r, eta: str | None = None) -> datetime | None:
    """`eta` (Fakt `ankunft_eta` des Gastes) geht vor der ETA der Buchung (K4)."""
    eta = eta or getattr(r, "eta", None)
    if not eta:
        return None
    try:
        uhr = time.fromisoformat(eta)
    except ValueError:
        return None
    if NACHT[1] <= uhr < NACHT[0]:
        return None
    zeit = zeitpunkt(r.anreise, eta)
    return zeit + timedelta(days=1) if uhr < NACHT[1] else zeit


def _schloss(p, w: str) -> str:
    teile = []
    for s in p.welt.schloesser_fuer(w):
        akku, status = s.get("batteryLevel"), s.get("status") or ""
        schwach = akku is not None and akku <= regeln.AKKU_SCHWELLE
        teile.append(f"{s.get('resourceId')} {status}" + (f", Akku {akku} %" if akku is not None else "")
                     + (" (schwach)" if schwach else ""))
    return "; ".join(teile) or "kein Smart Lock"


def _gemeldete_eta(p) -> dict[str, str]:
    """Jüngster Fakt `ankunft_eta` je Reservierung (Bezug = Reservierung), über alle Vorgänge."""
    eintraege = sorted(((e.gemeldet_um, e.nr, e.bezug, e.wert)
                        for v in p.vorgaenge.values() for e in v.tagebuch
                        if e.fakt == "ankunft_eta" and e.bezug and e.wert),
                       key=lambda x: (x[0], x[1]))
    return {bezug: wert for _, _, bezug, wert in eintraege}


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    gemeldet = _gemeldete_eta(p)
    je_tag: dict = {}
    for r in sorted(p.kalender.reservierungen(), key=lambda r: r.id):
        an = ankunft(r, gemeldet.get(r.id)) if r.aktiv else None
        if an is None or an <= jetzt or p.welt.nachtdienst(an) is not None:
            continue
        je_tag.setdefault(r.anreise, []).append((an, r))
    signale = []
    for tag in sorted(je_tag):
        liste = sorted(je_tag[tag], key=lambda x: (x[0], x[1].id))
        erste_an, erste = liste[0]
        w = erste.wohnung_id
        bezug = f"{ABTEILUNG}/nachtdienst/{tag.isoformat()}"
        details = {"ankunft": ", ".join(f"{r.id} {a:%d.%m. %H:%M}" for a, r in liste),
                   "schloss": "; ".join(f"{r.wohnung_id}: {_schloss(p, r.wohnung_id)}" for _, r in liste)}
        auftrag = {"abteilung": ABTEILUNG, "frist": (erste_an - VORHER).isoformat(),
                   "ergebnis": f"Nachtdienst für die Ankunft am {tag:%d.%m.} organisieren: "
                               "laut Personenverzeichnis ist zur Ankunft niemand erreichbar",
                   "details": details}
        erstellt = min((getattr(r, "erstellt", None) or jetzt) for _, r in liste)
        offen = next((v.id for v in p.vorgaenge.values()
                      if v.fallart == "hinweis" and v.objekt == f"nachtdienst:{tag.isoformat()}"
                      and v.status != "erledigt"), None)
        signale.append(signal(
            REGEL, f"{tag.isoformat()}-" + "-".join(r.id for _, r in liste), min(erstellt, jetzt),
            fallart="hinweis",
            befund=f"Ankunft {details['ankunft']} ohne Nachtdienst",
            wohnung=w, res=erste.id, vorgang=offen, objekt=f"nachtdienst:{tag.isoformat()}",
            meldungen=(Meldung("auftrag", als_json(auftrag), bezug),)))
    return signale
