"""Runde (Spec §31): eine Anfahrt für alle Vor-Ort-Aufgaben einer Anlage.

Alle offenen Tickets mit `vor_ort=ja` derselben Anlage mit Frist in 12 Std. werden Stopps
eines Vorgangs `runde` mit einem Ticket `objektbetreuung/runde/<anlage>#r`. Der Kern ruft
`planen(p, jetzt)` nach dem Ressourcen-Fixpunkt (`Pipeline._kaskade`). Der Aufruf ist
idempotent: ohne Änderung der Stopps passiert nichts.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from pipeline.modell import Meldung, Vorgang, Weg
from pipeline.protokoll import zahlenschutz
from pipeline.workflows import runde as workflow

FENSTER = timedelta(hours=12)
OFFEN = frozenset({"offen", "wartet_freigabe", "wartet_beruhigung", "ausgefuehrt", "blockiert"})
MIN_STOPPS = 2          # eine Runde entsteht ab zwei Stopps, bleibt aber mit einem bestehen


def _anlage(p, v: Vorgang, t) -> str:
    wohnung = t.soll.detail("wohnung") or (v.wohnung_ids[0] if v.wohnung_ids else "")
    w = p.welt.wohnungen.get(wohnung)
    return w.anlage if w is not None else ""


def _anlagenname(p, anlage: str) -> str:
    ebene = (getattr(p.welt, "_ebenen", None) or {}).get(anlage) or {}
    return (ebene.get("profile") or {}).get("name") or anlage


def _zustaendig(p, anlage: str, jetzt: datetime) -> str:
    ids = p.welt.in_anlage(anlage)
    stadt = p.welt.wohnung(ids[0]).stadt if ids else ""
    person = p.welt.rufbereitschaft(stadt, jetzt) if stadt else None
    return (person or {}).get("name") or ""


def _stopp(p, v: Vorgang, key: str, t) -> dict:
    wohnung = t.soll.detail("wohnung") or (v.wohnung_ids[0] if v.wohnung_ids else "")
    name = p.welt.wohnungen[wohnung].name if wohnung in p.welt.wohnungen else wohnung
    mitnehmen = t.soll.detail("mitnehmen") or t.soll.detail("teil")
    return {"wohnung": wohnung, "name": name, "was": t.soll.ergebnis,
            "frist": t.soll.frist.isoformat() if t.soll.frist else None,
            "mitnehmen": [x.strip() for x in mitnehmen.split(";") if x.strip()]}


def _aufgaben(p) -> dict[str, tuple[Vorgang, str, object]]:
    """Ticket-ID → (Vorgang, Schlüssel, Ticket) aller Tickets außerhalb von Runden."""
    return {t.id: (v, key, t) for v in p.vorgaenge.values() if v.fallart != "runde"
            for key, t in v.tickets.items()}


def _offene_runde(p, anlage: str) -> Vorgang | None:
    for v in p.vorgaenge.values():
        if v.fallart == "runde" and v.status != "erledigt" and v.wert("anlage") == anlage:
            return v
    return None


def _eintragen(p, o: Vorgang, fakt: str, wert: str, bezug: str = "") -> bool:
    if o.wert(fakt, bezug) == wert:
        return False
    p._eintragen(o, Meldung(fakt, wert, bezug), p._system_signal(o))
    return True


def _kostenkarte(p, o: Vorgang) -> None:
    stopps = [s for s in workflow.stopps(o) if s["zustand"] != "entfallen"]
    n = len(stopps)
    anfahrt = float(p.preise.get("anfahrt", 0))
    wort = "Stopp" if n == 1 else "Stopps"
    weg = Weg(name="runde", grund=f"eine Anfahrt für {n} {wort} statt {n} Einzelfahrten",
              entscheider="objektbetreuung", wer="objektbetreuung",
              kosten=((f"Anfahrt (eine für {n} {wort})", anfahrt),))
    o.karte = [weg]
    o.weg = weg


def planen(p, jetzt: datetime) -> None:
    """Pflegt die Runden aller Anlagen. Vom Kern nach dem Fixpunkt gerufen."""
    aufgaben = _aufgaben(p)
    in_runde = {bezug for o in p.vorgaenge.values() if o.fallart == "runde" and o.status != "erledigt"
                for (fakt, bezug) in o.stand if fakt == "stopp"}

    # 1. Neue Kandidaten je Anlage: offen, vor Ort, Frist im Fenster, noch in keiner Runde.
    neue: dict[str, list[tuple[str, Vorgang, str, object]]] = {}
    for tid, (v, key, t) in aufgaben.items():
        if not t.soll.vor_ort or t.status not in OFFEN or tid in in_runde:
            continue
        if t.soll.frist is None or t.soll.frist > jetzt + FENSTER:
            continue
        anlage = _anlage(p, v, t)
        if anlage:
            neue.setdefault(anlage, []).append((tid, v, key, t))

    geaendert: list[Vorgang] = []
    for anlage, liste in sorted(neue.items()):
        o = _offene_runde(p, anlage)
        if o is None:
            if len(liste) < MIN_STOPPS:
                continue
            vid = max(p.vorgaenge, default=0) + 1
            haus = p.welt.wohnung(liste[0][1].wohnung_ids[0]).haus if liste[0][1].wohnung_ids else ""
            o = Vorgang(id=vid, fallart="runde", symptom=None, wohnung_ids=[], haus_id=haus,
                        eroeffnet_um=jetzt)
            p.vorgaenge[vid] = o
            p._schreiben("RUNDE", f"V{vid} Runde {_anlagenname(p, anlage)} geplant", vid)
            _eintragen(p, o, "anlage", anlage)
            _eintragen(p, o, "anlage_name", _anlagenname(p, anlage))
        _eintragen(p, o, "zustaendig", _zustaendig(p, anlage, jetzt))
        for tid, v, key, t in liste:
            _eintragen(p, o, "stopp", json.dumps(_stopp(p, v, key, t), ensure_ascii=False,
                                                 sort_keys=True), tid)
            p._schreiben("RUNDE", zahlenschutz(f"{tid} wird Stopp in V{o.id} "
                                               f"({_anlagenname(p, anlage)})"), o.id)
        if o not in geaendert:
            geaendert.append(o)

    # 2. Stopps nachführen: Aufgabe erledigt oder zurückgezogen.
    for o in list(p.vorgaenge.values()):
        if o.fallart != "runde" or o.status == "erledigt":
            continue
        for s in workflow.stopps(o):
            if s["zustand"] != "offen":
                continue
            eintrag = aufgaben.get(s["ticket"])
            status = eintrag[2].status if eintrag else "zurueckgezogen"
            ende = "erledigt" if status == "erledigt" else (
                "entfallen" if status not in OFFEN else None)
            if ende and _eintragen(p, o, "stopp_ende", ende, s["ticket"]):
                p._schreiben("RUNDE", zahlenschutz(f"{s['ticket']} {ende}, Stopp in V{o.id}"), o.id)
                if o not in geaendert:
                    geaendert.append(o)

    # 3. Durchrechnen (Abgleich meldet GEÄNDERT, wenn sich die Stopps geändert haben).
    for o in geaendert:
        _kostenkarte(p, o)
        p._rechnen(o, jetzt)
