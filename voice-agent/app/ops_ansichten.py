"""Kalender und Zuständige für das Owner-Dashboard (Aufbau wie das ArbioOS-Dashboard), aus echten Daten.

    GET /api/ops/kalender?tag=YYYY-MM-DD   Termine des Tages pro Wohnung + Buchungen der Woche
    GET /api/ops/zustaendige               Zuständige pro Wohnung, Personen nach Gruppe, Kontakte der AI heute

Quellen: das Datenpaket (Reservierungen, Reinigungsplan `store.turnover`, Zuständigkeit `store.responsible`,
people.json) und die laufende Ticket-Pipeline (offene Aufträge mit Frist, Freigaben, Rückfragen). Nichts ist erfunden:
fehlt eine Angabe, bleibt sie leer.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter

from app.arbio import store
from app.sim.clock import now

router = APIRouter(prefix="/api/ops")

OFFEN = {"offen", "wartet_freigabe", "wartet_beruhigung", "ausgefuehrt", "versendet", "angenommen", "in_arbeit"}


# ------------------------------------------------------------------------------------------------ Hilfen

def _stunde(hhmm: str | None) -> float | None:
    m = re.match(r"(\d{1,2}):(\d{2})", hhmm or "")
    return int(m.group(1)) + int(m.group(2)) / 60 if m else None


def _hhmm(h: float) -> str:
    return f"{int(h):02d}:{int(round((h % 1) * 60)) % 60:02d}"


def _kurz(name: str) -> str:
    """„Lindenhof Studio 11“ -> „Studio 11“, „Kanalblick Work and Stay“ -> „Work and Stay“."""
    teile = name.split(" ", 1)
    return teile[1] if len(teile) == 2 and " " in teile[1] or (len(teile) == 2 and any(c.isdigit() for c in teile[1])) else name


def _wohnungen() -> list[dict[str, Any]]:
    out = []
    for uid in store.data().units:
        name = store.unit_name(uid) or uid
        out.append({"id": uid, "name": name, "kurz": _kurz(name), "stadt": store.city_of(uid)})
    return sorted(out, key=lambda w: (w["stadt"] != "Berlin", w["name"]))


def _pipeline() -> Any | None:
    try:
        from app import bruecke

        return bruecke.echt()
    except Exception:  # noqa: BLE001  ohne Backend: nur Datenpaket
        return None


def _alle_tickets(tickets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for t in tickets or []:
        out.append(t)
        out += _alle_tickets(t.get("kinder") or [])
    return out


def _pipeline_vorgaenge() -> list[dict[str, Any]]:
    e = _pipeline()
    if e is None:
        return []
    out = []
    for kurzinfo in e.vorgaenge():
        try:
            out.append(e.vorgang(kurzinfo["id"]))
        except Exception:  # noqa: BLE001
            continue
    return out


# ------------------------------------------------------------------------------------------------ Kalender

ABTEILUNG_LABEL = {"objektbetreuung": "Objektbetreuung", "gaestekommunikation": "Gästekommunikation",
                   "gaesteservice": "Gästeservice", "reinigung": "Reinigung", "handwerker": "Handwerker",
                   "zentrale_planung": "Zentrale Planung", "lager": "Lager", "finanzen": "Finanzen",
                   "hausverwaltung": "Hausverwaltung", "lead_objektbetreuung": "Lead Objektbetreuung",
                   "lead_gaesteservice": "Lead Gästeservice"}


def _wer(t: dict[str, Any], wid: str) -> str:
    """Name statt interner Kennung: Team/Abteilung -> zuständige Person der Wohnung, sonst lesbare Abteilung."""
    an = t.get("an") or ""
    if an and an != t.get("abteilung") and not re.match(r"^[a-z_]+$", an):
        return an
    abt = t.get("abteilung") or an
    rolle = {"objektbetreuung": "field_ops", "reinigung": "cleaning", "hausverwaltung": "building_management"}.get(abt)
    if rolle or an.startswith("property_management"):
        try:
            name = (store.responsible(wid, rolle or "field_ops") or {}).get("name")
            if name:
                return name
        except Exception:  # noqa: BLE001
            pass
    return ABTEILUNG_LABEL.get(abt, abt.replace("_", " ").title())


ART_ABTEILUNG = {"handwerker": "technik", "objektbetreuung": "fieldops", "reinigung": "reinigung",
                 "hausverwaltung": "technik"}


def _termine_aus_paket(tag: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for uid in store.data().units:
        t = store.turnover(uid, tag)
        ab = t.get("departing") or {}
        an = t.get("arriving") or {}
        rein = t.get("cleaning") or {}
        if ab:
            h = _stunde(ab.get("check_out")) or 11
            out.append({"id": f"ab-{uid}", "wohnung": uid, "art": "abreise", "titel": "Abreise", "wer": ab.get("guest"),
                        "start": h - 0.5, "ende": h, "status": "geplant"})
        if rein.get("start"):
            s = _stunde(rein["start"]) or 11
            e = _stunde(rein.get("ready_by")) or s + (t.get("cleaning_hours") or 2)
            out.append({"id": f"rein-{uid}", "wohnung": uid, "art": "reinigung", "titel": "Reinigung",
                        "wer": " · ".join(x for x in (rein.get("partner"), rein.get("cleaner")) if x),
                        "start": s, "ende": e, "status": "bestätigt" if rein.get("cleaner") else "offen"})
        if an:
            h = _stunde(an.get("eta")) or _stunde(an.get("check_in")) or 15
            out.append({"id": f"an-{uid}", "wohnung": uid, "art": "anreise", "titel": "Anreise", "wer": an.get("guest"),
                        "start": h, "ende": h + 0.75, "status": "geplant"})
    for j in store.jobs(open_only=True):
        if j.get("scheduledDate") != tag or j.get("department") == "housekeeping":
            continue
        s = _stunde(j.get("scheduledTime")) or 9
        out.append({"id": f"job-{j['jobId']}", "wohnung": j["unitResourceId"], "art": "technik",
                    "titel": j.get("name") or "Auftrag", "wer": ", ".join(j.get("assignees") or []),
                    "start": s, "ende": s + 1, "status": "bestätigt" if j.get("assignees") else "offen"})
    return out


def _termine_aus_pipeline(tag: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for v in _pipeline_vorgaenge():
        wid = (v.get("wohnung") or {}).get("id")
        if not wid:
            continue
        for t in _alle_tickets(v.get("tickets") or []):
            art = ART_ABTEILUNG.get(t.get("abteilung") or "")
            frist = t.get("frist")
            if not art or not frist or t.get("status") not in OFFEN or t.get("aktion") not in (
                    "auftrag", "termin", "frage"):
                continue
            if not str(frist).startswith(tag):
                continue
            ende = _stunde(str(frist)[11:16]) or 12
            freigabe = t.get("status") == "wartet_freigabe"
            out.append({
                "id": f"t-{t['id']}", "wohnung": wid, "art": "freigabe" if freigabe else art,
                "titel": (v.get("titel") or t.get("ergebnis") or "Auftrag"),
                "wer": _wer(t, wid),
                "start": max(6.0, ende - 1), "ende": ende, "status": "Freigabe" if freigabe else "bestätigt",
                "vorgang_id": v.get("id"), "live": True,
            })
    return out


def _woche(tag: str) -> dict[str, Any]:
    start = date.fromisoformat(tag)
    tage = [start + timedelta(days=i) for i in range(7)]
    buchungen = []
    for r in store.all_reservations():
        if store.stay_phase(r) == "cancelled":
            continue
        an, ab = date.fromisoformat(r["arrivalDate"]), date.fromisoformat(r["departureDate"])
        if ab <= start or an >= tage[-1] + timedelta(days=1):
            continue
        von = max(0.0, (an - start).days + 0.6)   # Anreise nachmittags
        bis = min(7.0, (ab - start).days + 0.45)  # Abreise vormittags
        buchungen.append({"wohnung": r["unitResourceId"], "gast": r["guest"].get("fullName"),
                          "kanal": r.get("channelName") or "", "von": von, "bis": bis})
    return {"tage": [d.isoformat() for d in tage], "buchungen": buchungen}


@router.get("/kalender")
def kalender(tag: str | None = None) -> dict[str, Any]:
    jetzt = now()
    tag = tag or jetzt.date().isoformat()
    termine = _termine_aus_paket(tag) + _termine_aus_pipeline(tag)
    termine.sort(key=lambda x: (x["start"], x["wohnung"]))
    for x in termine:
        x["von"], x["bis"] = _hhmm(x["start"]), _hhmm(x["ende"])
    return {"tag": tag, "jetzt": jetzt.isoformat(timespec="minutes"),
            "jetzt_stunde": jetzt.hour + jetzt.minute / 60, "wohnungen": _wohnungen(),
            "termine": termine, "woche": _woche(tag)}


# ------------------------------------------------------------------------------------------------ Zuständige

ROLLEN = [
    ("reinigung", "Reinigung", "cleaning", None),
    ("fieldops", "Field Ops", "field_ops", None),
    ("heizung", "Heizung", "technician", "heating"),
    ("sanitaer", "Sanitär", "technician", "plumbing"),
    ("elektro", "Elektro", "technician", "electric"),
    ("hausverwaltung", "Hausverwaltung", "building_management", None),
    ("pm", "Property Manager", "property_management", None),
]


def _eigentuemer(uid: str) -> dict[str, Any]:
    prop = store._layer(uid, "property")
    pname = ((prop.get("profile") or {}).get("name") or "").split()[0][:6].lower() if prop else ""
    owner = next((p for p in store.data().people_list
                  if p["type"] == "Owner" and pname and pname in (p.get("description") or "").lower()), None)
    notes = ((prop.get("operationalInfo") or {}).get("notes") or "") if prop else ""
    saetze = [x.strip() for x in re.split(r"(?<=[.!])\s+|\n", notes) if x.strip()]
    regel = ""
    for i, satz in enumerate(saetze):
        if satz.lower().startswith("owner"):
            # „Owner: Lindenhof GmbH (Frau Weiß). Wants a call …“ -> die Regel steht im nächsten Satz
            regel = saetze[i + 1] if satz.lower().startswith("owner:") and i + 1 < len(saetze) else satz
            break
    return {"name": owner["name"] if owner else None, "regel": regel or (owner or {}).get("description") or ""}


def _zustaendig(uid: str) -> list[dict[str, Any]]:
    out = []
    for key, label, rolle, gewerk in ROLLEN:
        try:
            wer = store.responsible(uid, rolle, trade=gewerk) or {}
        except Exception:  # noqa: BLE001
            wer = {}
        if wer.get("name"):
            out.append({"key": key, "label": label, "name": wer["name"],
                        "zusatz": wer.get("cleaner") if key == "reinigung" else None})
    return out


GRUPPE = {"Technician": "Partner", "Cleaner": "Partner", "Employee": "Arbio-Team", "Owner": "Eigentümer",
          "Tool": "Extern", "System": "Extern"}


def _gruppe(p: dict[str, Any]) -> str | None:
    if p["type"] == "Team":
        d = (p.get("description") or "").lower()
        return "Partner" if "cleaning partner" in d else "Arbio-Team"
    return GRUPPE.get(p["type"])


def _personen() -> list[dict[str, Any]]:
    out = []
    for p in store.data().people_list:
        g = _gruppe(p)
        if not g or p["type"] == "System":
            continue
        a = p.get("attributes") or {}
        out.append({"name": p["name"], "gruppe": g, "rolle": (p.get("description") or "")[:140],
                    "region": a.get("city") or "", "erreichbar": a.get("availability") or "",
                    "sprachen": a.get("languages") or []})
    # Hausverwaltungen stehen in den Häusern, nicht in people.json
    gesehen = set()
    for uid in store.data().units:
        hv = (store.responsible(uid, "building_management") or {}).get("name")
        if hv and hv not in gesehen:
            gesehen.add(hv)
            out.append({"name": hv, "gruppe": "Hausverwaltung", "rolle": "Hausverwaltung: Gemeinschaftsflächen, "
                        "Zentralheizung, Haustür", "region": store.city_of(uid), "erreichbar": "", "sprachen": []})
    return out


def _kontakte() -> dict[str, Any]:
    """Kontakte der AI heute aus der Pipeline: jedes Ticket an eine Person oder Abteilung zählt."""
    kontakte, bestaetigt, rueckfragen = 0, 0, []
    kanaele = {"Anruf": 0, "SMS / Nachricht": 0, "Aufgabe im Dashboard": 0}
    for v in _pipeline_vorgaenge():
        for t in _alle_tickets(v.get("tickets") or []):
            if t.get("status") == "zurueckgezogen" or t.get("aktion") in ("buchung",):
                continue
            kontakte += 1
            if t.get("status") in ("erledigt", "ausgefuehrt"):
                bestaetigt += 1
            if t.get("aktion") == "nachricht":
                kanaele["SMS / Nachricht"] += 1
            elif t.get("abteilung") in ("handwerker", "hausverwaltung", "reinigung"):
                kanaele["Anruf"] += 1
            else:
                kanaele["Aufgabe im Dashboard"] += 1
            if t.get("aktion") == "frage" and t.get("status") in OFFEN:
                wid = (v.get("wohnung") or {}).get("id") or ""
                wer = _wer(t, wid) if wid else ABTEILUNG_LABEL.get(t.get("abteilung") or "", t.get("abteilung"))
                if wer not in rueckfragen:
                    rueckfragen.append(wer)
    return {"kontakte": kontakte, "bestaetigt": bestaetigt, "rueckfragen": rueckfragen,
            "kanaele": [{"label": k, "wert": n} for k, n in kanaele.items()]}


@router.get("/zustaendige")
def zustaendige() -> dict[str, Any]:
    wohnungen = []
    for w in _wohnungen():
        wohnungen.append({**w, "rollen": _zustaendig(w["id"]), "eigentuemer": _eigentuemer(w["id"])})
    return {"wohnungen": wohnungen, "personen": _personen(), **_kontakte()}
