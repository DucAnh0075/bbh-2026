"""Faktenblatt je Vorgang (Spec §17.3, R35).

Vor Dringlichkeit und Wegwahl baut der Kern hier ein Faktenblatt, nur aus strukturierten
Daten, ohne Gemini. Es ist der einzige Weg, auf dem Workflows Daten der Wohnung sehen (R47).
Schlüssel: `ausstattung, auftraege, wissen, gespraech, schloesser, belegung, zustaendige,
mails`. Alle Texte laufen durch `geheim.schutz` (Codes nur als Token, §21). Zeiten stehen
als ISO-Text, damit das Blatt als JSON in den Baumkopf passt.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline import regeln
from pipeline.geheim import schutz

SCHLUESSEL = ("ausstattung", "auftraege", "wissen", "gespraech", "schloesser", "belegung",
              "zustaendige", "mails")
OFFEN_NICHT = frozenset({"finished", "gestrichen", "cancelled"})
NAECHSTE_ANREISEN = 3
GESPRAECH_MAX = 30


def _iso(z) -> str | None:
    return z.isoformat() if isinstance(z, datetime) else (str(z) if z else None)


def _text(wert) -> str:
    return schutz(str(wert)) if wert else ""


def _wohnungen(v, welt) -> list[str]:
    alle = getattr(welt, "wohnungen", None) or {}
    return [w for w in v.wohnung_ids if w in alle]


def _ausstattung(welt, w: str) -> list[dict]:
    wohnung = welt.wohnungen[w]
    roh = (getattr(welt, "_wohnung_roh", None) or {}).get(w, {})
    notizen = {e.get("name"): e.get("notes") for e in roh.get("equipmentAndAmenities") or []}
    liste = []
    for name, status, notiz, ort, abruf in getattr(wohnung, "ausstattung_status", ()) or ():
        liste.append({"wohnung": w, "name": name, "status": status, "notiz": _text(notiz),
                      "ort": _text(ort), "auf_abruf": bool(abruf),
                      "notizen": _text(notizen.get(name))})
    return liste


def _auftraege(welt, k, w: str) -> list[dict]:
    plan = getattr(k, "reinigungsplan", None)
    if plan is not None:
        jobs = [j for j in plan.alle() if j.get("wohnung") == w]
    else:
        finder = getattr(welt, "auftraege_fuer", None)
        jobs = finder(w) if finder else []
    liste = []
    for j in jobs:
        geplant, fertig = j.get("geplant"), j.get("fertig")
        dauer = (int((fertig - geplant).total_seconds() // 60)
                 if isinstance(geplant, datetime) and isinstance(fertig, datetime) else None)
        liste.append({"wohnung": w, "job": j.get("id"), "art": j.get("art", ""),
                      "name": _text(j.get("name")), "status": j.get("status", ""),
                      "offen": j.get("status", "") not in OFFEN_NICHT,
                      "geplant": _iso(geplant), "fertig": _iso(fertig), "dauer_min": dauer,
                      "res": j.get("res"), "wer": _text(j.get("wer")),
                      "notiz": _text(j.get("notiz"))})
    liste.sort(key=lambda a: (a["geplant"] is None, a["geplant"] or ""))
    return liste


def _wissen(welt, k, w: str) -> list[dict]:
    finder = getattr(welt, "wissen_fuer", None)
    if finder is None:
        return []
    buch = getattr(k, "wissen", None)
    liste = []
    for e in finder(w):
        if buch is not None:
            try:
                e = buch.aktuell(e["id"])
            except KeyError:
                pass
        liste.append({"id": e.get("id"), "titel": _text(e.get("titel")),
                      "text": _text(e.get("text")), "revision": _iso(e.get("revision")),
                      "revision_nr": e.get("revision_nr"),
                      "ki_erlaubt": bool(e.get("ki_erlaubt", True)),
                      "gesperrt": bool(e.get("gesperrt", False)), "tags": list(e.get("tags") or [])})
    return liste


def _res_von(v) -> str | None:
    d = v.dringlichkeit
    return v.geschichte or (d.reservierung_id if d is not None else None)


def _gespraech(welt, v) -> list[dict]:
    res = _res_von(v)
    nachrichten = (getattr(welt, "gespraeche", None) or {}).get(res, []) if res else []
    return [{"zeit": _iso(n.get("zeit")), "rolle": n.get("rolle", ""),
             "absender": _text(n.get("absender")), "text": _text(n.get("text"))}
            for n in nachrichten[-GESPRAECH_MAX:]]


def _schloesser(welt, w: str) -> list[dict]:
    finder = getattr(welt, "schloesser_fuer", None)
    if finder is None:
        return []
    return [{"wohnung": w, "id": s.get("resourceId"), "akku": s.get("batteryLevel"),
             "status": s.get("status", ""), "zuletzt": _iso(s.get("lastSeenAt")),
             "codes": len(s.get("codes") or [])}
            for s in finder(w)]


def _belegung(k, w: str) -> dict:
    kal = k.kalender
    jetzt = k.jetzt
    anwesend = None
    finder = getattr(kal, "anwesend", None)
    if finder is not None and jetzt is not None:
        r = finder(w, jetzt)
        anwesend = r.id if r is not None else None
    anreisen = []
    if jetzt is not None:
        kommend = sorted((r for r in kal.reservierungen()
                          if r.wohnung_id == w and r.aktiv and r.anreise >= jetzt.date()),
                         key=lambda r: r.anreise)
        anreisen = [{"res": r.id, "anreise": r.anreise.isoformat(),
                     "anreise_zeit": r.anreise_zeit, "abreise": r.abreise.isoformat()}
                    for r in kommend[:NAECHSTE_ANREISEN]]
    reinigungen = []
    plan = getattr(k, "reinigungsplan", None)
    if plan is not None and jetzt is not None:
        ab = jetzt - timedelta(days=1)
        reinigungen = [{"job": j["id"], "geplant": _iso(j["geplant"]), "status": j["status"],
                        "res": j.get("res")}
                       for j in plan.alle()
                       if j.get("wohnung") == w and isinstance(j.get("geplant"), datetime)
                       and j["geplant"] >= ab and j["status"] != "gestrichen"]
        reinigungen.sort(key=lambda j: j["geplant"])
    return {"wohnung": w, "anwesend": anwesend, "anreisen": anreisen, "reinigungen": reinigungen}


def _zustaendige(welt, v, k, w: str) -> dict:
    try:
        stadt = welt.wohnung(w).stadt
    except (KeyError, AttributeError):
        return {}
    gewerk = regeln.GEWERK.get(v.symptom or "", "objektbetreuung")
    ergebnis = {"stadt": stadt, "gewerk": gewerk, "dienstleister": None, "erreichbar": None,
                "objektbetreuung": None}
    finder = getattr(welt, "dienstleister", None)
    if finder is not None:
        p = finder(stadt, gewerk, k.jetzt)
        if p is not None:
            ergebnis["dienstleister"] = p.get("name")
            erreichbar = getattr(welt, "erreichbar", None)
            if erreichbar is not None and k.jetzt is not None:
                ergebnis["erreichbar"] = bool(erreichbar(p, k.jetzt))
    team = getattr(welt, "team", None)
    if team is not None:
        t = team("objektbetreuung", stadt)
        ergebnis["objektbetreuung"] = t.get("name") if t else None
    return ergebnis


def _mails(k, wohnungen: list[str]) -> list[dict]:
    """Mails, deren Stufe-0-Ergebnis eine der Wohnungen nennt (vom Kern gesammelt)."""
    return [{"zeit": _iso(m.get("zeit")), "absender": _text(m.get("absender")),
             "betreff": _text(m.get("betreff")), "signal": m.get("signal")}
            for m in getattr(k, "postfach", None) or []
            if set(m.get("wohnungen") or ()) & set(wohnungen)]


def abrufen(v, k) -> dict:
    """Faktenblatt für den Vorgang `v` im Kontext `k`. Fehlende Quellen bleiben leer."""
    welt = k.welt
    wohnungen = _wohnungen(v, welt)
    blatt: dict = {s: [] for s in SCHLUESSEL}
    blatt["belegung"] = {}
    blatt["zustaendige"] = {}
    for w in wohnungen:
        blatt["ausstattung"] += _ausstattung(welt, w)
        blatt["auftraege"] += _auftraege(welt, k, w)
        blatt["wissen"] += [e for e in _wissen(welt, k, w)
                            if all(e["id"] != x["id"] for x in blatt["wissen"])]
        blatt["schloesser"] += _schloesser(welt, w)
        blatt["belegung"][w] = _belegung(k, w)
    blatt["gespraech"] = _gespraech(welt, v)
    if wohnungen:
        blatt["zustaendige"] = _zustaendige(welt, v, k, wohnungen[0])
    blatt["mails"] = _mails(k, wohnungen)
    from pipeline.workflows import wissenskonflikt   # spät: Workflows importieren fakten
    blatt["stammdaten"] = wissenskonflikt.stammdaten(welt, wohnungen)
    return blatt
