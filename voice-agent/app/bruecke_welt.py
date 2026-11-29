"""Die Welt hinter den Vorgängen für den Reiter „Wohnungen“ (GET /api/pipeline/welt).

Liest zur Laufzeit aus dem Arbio-Datenpaket, das die Pipeline schon geladen hat (`p.welt`), und aus dem
laufenden Zustand (`p.kalender`, `p.vorgaenge`). Im Repo liegt davon nichts.

Je Wohnung das Lexikon: Stammdaten, Ausstattung mit Status, Check-in-Schritte, Schlösser mit Akku,
Wissen (Wohnung → Haus → Anlage → Stadt), FAQs und Notizen, Reinigungs- und Reparaturplan, Buchungskette,
offene Vorgänge und die Arbio-Situationen (S01–S14), die diese Wohnung betreffen.
Dazu Personen/Teams und das Ops-Postfach.

Geheimnisse: Codes und WLAN-Passwörter entfernt die Welt schon beim Einlesen. Jeder freie Text geht hier
zusätzlich durch `sichten.sauber` (Ziffernfolgen maskiert); Platzhalter werden zu „••••“.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

_PLATZHALTER = re.compile(r"\[(?:geheim|per SMS)[^\]]*\]")
# Passwörter und Codes, die im Fließtext stehen und nicht nur aus Ziffern bestehen („Passwort: **Abc2020**“).
_KENNWORT = re.compile(r"(?i)\b(passw(?:or|ö)[dt]|kennwort|pass ?code|pin|code|wlan-?key|wifi key)"
                       r"(\*{0,2}\s*(?:[:=]|\s(?:is|ist|lautet))\s*\*{0,2}\s*)([^\s,;)*]{3,})")


def _sauber(text: Any) -> str | None:
    if text is None or text == "":
        return None
    from pipeline import sichten  # noqa: PLC0415

    t = _PLATZHALTER.sub("••••", sichten.sauber(str(text)) or "")
    return _KENNWORT.sub(lambda m: m.group(1) + m.group(2) + "••••", t)


def _iso(t: Any) -> str | None:
    if isinstance(t, (datetime, date)):
        return t.isoformat()
    return t or None


def _ebenen_namen(welt: Any) -> dict[str, str]:
    """pmsId → lesbarer Name (Anlage mit Namen, Haus über seinen Namen oder die Anlage)."""
    namen: dict[str, str] = {}
    for pms, e in welt._ebenen.items():
        profil = e.get("profile") or {}
        namen[pms] = profil.get("name") or e.get("name") or e.get("city") or pms
    return namen


def _res_kurz(r: Any, heute: date) -> dict[str, Any]:
    if r.anreise <= heute < r.abreise:
        lage = "jetzt"
    elif r.anreise == heute:
        lage = "anreise_heute"
    elif r.abreise == heute:
        lage = "abreise_heute"
    elif r.anreise > heute:
        lage = "kommt"
    else:
        lage = "war"
    return {
        "id": r.id,
        "gast": r.gast_name,
        "anreise": _iso(r.anreise),
        "abreise": _iso(r.abreise),
        "anreise_zeit": r.anreise_zeit,
        "abreise_zeit": r.abreise_zeit,
        "eta": r.eta,
        "personen": r.erwachsene + r.kinder,
        "babys": r.babys,
        "haustiere": r.haustiere,
        "sprache": r.sprache,
        "kanal": r.kanal,
        "zahlstatus": r.zahlstatus,
        "aktiv": r.aktiv,
        "lage": lage,
        "notizen": _sauber(r.notizen),
    }


def _autor(welt: Any, person_id: str | None) -> str | None:
    for p in welt.personen:
        if p.get("_id") == person_id:
            return p.get("name")
    return None


def _ebene_des_wissens(welt: Any, eintrag: dict, w: Any) -> str:
    if w.id in eintrag["links"]:
        return "wohnung"
    for e in welt._kette(w.id):
        if e.get("resourceId") in eintrag["links"]:
            return {"building": "haus", "property": "anlage", "city": "stadt"}.get(e.get("layer"), "haus")
    return "haus"


def _wissen_roh(welt: Any) -> dict[str, dict]:
    """resourceId → Rohdaten (für Autor); nur zur Laufzeit gelesen."""
    if not hasattr(welt, "_wissen_autor"):
        from pipeline.welt import _lesen  # noqa: PLC0415

        welt._wissen_autor = {
            k.get("resourceId", ""): (k.get("latestRevision") or {}).get("createdBy")
            for k in _lesen(welt.ordner, "knowledge.json")
        }
    return welt._wissen_autor


def _mails_der_wohnung(welt: Any, w: Any) -> list[str]:
    """Mails sind nicht über IDs verknüpft (README des Pakets). Treffer wie ein Mensch liest: Straße oder Name
    der Anlage, dann eingeschränkt durch „Top N“, Vorder-/Hinterhaus und Stockwerk, wenn die Mail sie nennt."""
    anlage = welt._ebenen.get(w.anlage) or {}
    adresse = (anlage.get("profile") or {}).get("address") or {}
    strasse = (adresse.get("street") or "").lower().replace("straße", "str")
    anlage_name = ((anlage.get("profile") or {}).get("name") or "").lower().split(" ")[0]
    profil = (welt._wohnung_roh.get(w.id) or {}).get("profile") or {}
    lage = (profil.get("locationInBuilding") or "").lower()
    nummer = str(profil.get("unitNumber") or "").lower()
    treffer = []
    for m in welt.mails:
        text = f"{m.get('subject') or ''}\n{m.get('body') or ''}".lower().replace("straße", "str")
        if w.name.lower() in text:
            treffer.append(m.get("id"))
            continue
        if not ((strasse and strasse.split(" ")[0][:8] in text) or (anlage_name and anlage_name in text)):
            continue
        top = re.findall(r"\btop (\d+)\b", text)
        if top and nummer.replace("top ", "") not in top:
            continue
        if re.search(r"vorderhaus|front building", text) and "front" not in lage:
            continue
        if re.search(r"hinterhaus|\bhh\b|back building", text) and "back" not in lage:
            continue
        og = re.search(r"\b(\d)\.\s?og\b", text)
        if og and w.stockwerk is not None and int(og.group(1)) != w.stockwerk:
            continue
        treffer.append(m.get("id"))
    return treffer


def _wohnung(p: Any, w: Any, jetzt: datetime, namen: dict[str, str], situationen: dict[str, list[str]],
             autoren: dict[str, str | None]) -> dict[str, Any]:
    welt = p.welt
    roh = welt._wohnung_roh.get(w.id) or {}
    profil = roh.get("profile") or {}
    heute = jetzt.date()

    alle = sorted((r for r in p.kalender.reservierungen() if r.wohnung_id == w.id), key=lambda r: r.anreise)
    kette = [_res_kurz(r, heute) for r in alle if r.abreise >= heute - timedelta(days=1)][:8]
    da = p.kalender.anwesend(w.id, jetzt) if hasattr(p.kalender, "anwesend") else None
    naechste = next((r for r in alle if r.aktiv and r.anreise >= heute and (da is None or r.id != da.id)), None)

    vorgaenge = [
        {"id": vid, "symptom": v.symptom, "fallart": getattr(v, "fallart", None), "status": v.status}
        for vid, v in p.vorgaenge.items() if w.id in (v.wohnung_ids or [])
    ]

    ausstattung = [
        {"name": n, "status": s, "notiz": _sauber(no), "ort": o, "auf_abruf": a}
        for (n, s, no, o, a) in w.ausstattung_status
    ]
    schloesser = [
        {"id": s.get("resourceId"), "name": s.get("name"), "art": s.get("deviceKind") or s.get("type"),
         "anbieter": s.get("provider"), "status": s.get("status"), "akku": s.get("batteryLevel"),
         "zuletzt": s.get("lastSeenAt"), "codes_aktiv": sum(1 for c in s.get("codes") or [] if c.get("status") == "active")}
        for s in welt.schloesser_fuer(w.id)
    ]
    check_in = []
    for s in welt.check_in_schritte(w.id):
        wege = [_sauber(m.get("instructions")) for m in s.get("accessMethods") or [] if m.get("instructions")]
        check_in.append({"name": s.get("name"), "ort": s.get("accessPoint"), "text": _sauber(s.get("description")),
                         "anleitung": wege, "schloss": (s.get("lock") or {}).get("smartLockResourceId")})
    wissen = [
        {"id": k["id"], "titel": _sauber(k["titel"]), "text": _sauber(k["text"]), "ebene": _ebene_des_wissens(welt, k, w),
         "datum": _iso(k["revision"]), "revision": k["revision_nr"], "tags": k["tags"], "ki_erlaubt": k["ki_erlaubt"],
         "autor": autoren.get(k["id"])}
        for k in welt.wissen_fuer(w.id)
    ]
    info = roh.get("operationalInfo") or {}
    faqs = [{"titel": _sauber(f.get("title")), "text": _sauber(f.get("description")), "fuer": f.get("category")}
            for f in info.get("faqs") or []]
    plan = [
        {"id": a["id"], "art": a["art"], "name": a["name"], "status": a["status"], "geplant": _iso(a["geplant"]),
         "fertig": _iso(a["fertig"]), "wer": a["wer"], "notiz": _sauber(a["notiz"]), "res": a["res"]}
        for a in welt.auftraege_fuer(w.id)
    ]
    return {
        "id": w.id,
        "name": w.name,
        "nummer": profil.get("unitNumber"),
        "typ": profil.get("unitType"),
        "lage": profil.get("locationInBuilding"),
        "flaeche": profil.get("area"),
        "stadt": w.stadt,
        "land": w.land,
        "anlage": namen.get(w.anlage, w.anlage),
        "haus": w.haus,
        "stockwerk": w.stockwerk,
        "plaetze": w.plaetze,
        "betten": w.betten,
        "haustiere_max": w.haustiere_max,
        "babys_max": w.babys_max,
        "heizung": w.heizung,
        "warmwasser": w.warmwasser,
        "parken": w.parken,
        "checkout_zeit": w.checkout_zeit,
        "bewertung": roh.get("avgRating"),
        "beschreibung": _sauber(profil.get("description")),
        "gast_jetzt": _res_kurz(da, heute) if da else None,
        "gespraech": [
            {"zeit": _iso(n["zeit"]), "rolle": n["rolle"], "absender": n["absender"], "text": _sauber(n["text"])}
            for n in (welt.gespraeche.get(da.id) or [])[-8:]
        ] if da else [],
        "naechste_anreise": _res_kurz(naechste, heute) if naechste else None,
        "kette": kette,
        "vorgaenge": vorgaenge,
        "situationen": situationen.get(w.id, []),
        "ausstattung": ausstattung,
        "stoerungen": [a for a in ausstattung if a["status"] and a["status"] != "operational"],
        "schloesser": schloesser,
        "check_in": check_in,
        "notizen": _sauber(info.get("notes")),
        "faqs": faqs,
        "wissen": wissen,
        "plan": plan,
        "mails": _mails_der_wohnung(welt, w),
    }


def _personen(welt: Any) -> list[dict[str, Any]]:
    teams = {p.get("_id"): p.get("name") for p in welt.personen if p.get("type") == "Team"}
    ergebnis = []
    for p in welt.personen:
        a = p.get("attributes") or {}
        ergebnis.append({
            "id": p.get("_id"),
            "typ": p.get("type"),
            "name": p.get("name"),
            "beschreibung": _sauber(p.get("description")),
            "team": teams.get(p.get("parent")),
            "stadt": a.get("city"),
            "sprachen": a.get("languages") or [],
            "verfuegbar": _sauber(a.get("availability")),
            "status": p.get("status"),
        })
    return ergebnis


def _mails(welt: Any) -> list[dict[str, Any]]:
    return [
        {"id": m.get("id"), "zeit": m.get("receivedAt"), "von": (m.get("from") or {}).get("name"),
         "betreff": _sauber(m.get("subject")), "text": _sauber(m.get("body")), "gelesen": bool(m.get("read")),
         "anhaenge": [a.get("name") or a.get("filename") for a in m.get("attachments") or [] if isinstance(a, dict)]}
        for m in sorted(welt.mails, key=lambda m: m.get("receivedAt") or "", reverse=True)
    ]


def welt_daten(p: Any) -> dict[str, Any]:
    welt = p.welt
    jetzt = p.uhr.jetzt()
    namen = _ebenen_namen(welt)
    autoren = {kid: _autor(welt, pid) for kid, pid in _wissen_roh(welt).items()}

    je_wohnung: dict[str, list[str]] = {}
    situationen = []
    for sid, s in sorted(welt.situationen.items()):
        refs = s.get("refs") or {}
        wohnungen = list(refs.get("unitResourceIds") or [])
        for res in refs.get("reservationResourceIds") or []:
            r = welt._res_index.get(res)
            if r and r.wohnung_id not in wohnungen:
                wohnungen.append(r.wohnung_id)
        for wid in wohnungen:
            je_wohnung.setdefault(wid, []).append(sid)
        situationen.append({"id": sid, "titel": s.get("title"), "lage": _sauber(s.get("whatIsGoingOn")),
                            "wohnungen": wohnungen, "ereignisse": len(s.get("whatCanStillHappen") or [])})

    wohnungen = [_wohnung(p, w, jetzt, namen, je_wohnung, autoren)
                 for w in sorted(welt.wohnungen.values(), key=lambda w: (w.stadt, w.name))]
    return {
        "jetzt": jetzt.isoformat(),
        "schnappschuss": _iso(welt.schnappschuss),
        "wohnungen": wohnungen,
        "personen": _personen(welt),
        "mails": _mails(welt),
        "situationen": situationen,
        "zahlen": {
            "wohnungen": len(wohnungen),
            "reservierungen": len(welt.reservierungen),
            "wissen": len(welt.wissen),
            "plan": len(welt.auftraege),
            "schloesser": len(welt.schloesser),
            "personen": len(welt.personen),
            "mails": len(welt.mails),
            "gespraeche": len(welt.gespraeche),
            "situationen": len(situationen),
        },
    }
