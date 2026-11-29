"""Workflow „Wunsch“ (Spec §26): Artikel, Parken, Gepäck, Wäsche-Service.

Anliegen aus Stufe 0 (`art`, `gegenstand`) landen als Fakt `anliegen` (Bezug = Art, Wert = JSON)
im Tagebuch. Das Soll liest alle Anliegen des Vorgangs aus dem Tagebuch und hängt nur von
Stand, Kalender, Reinigungsplan, Preisen und Faktenblatt ab (R17, R47): keine Uhr.

Zahlung für den Stellplatz läuft über `zahlung.link_ticket`.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import datetime, time, timedelta

from pipeline import einstellungen
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import gast_info, zahlung

QUELLE = "Spec §26"
FAKTEN: set[str] = {"anliegen", "bezahlt", "geliefert", "gast_selbsthilfe", "antwort", "erledigt"}

INFO_FRIST = timedelta(minutes=15)
VORLAUF_ANREISE = timedelta(hours=3)        # Reinigung bringt Artikel bis Anreise − 3 Std.
NACH_HAUS = timedelta(hours=2)              # Gast ist schon da: Frist ab Meldung
KAUF_VOR_BRINGEN = timedelta(hours=3)
WAESCHE_FRIST = timedelta(hours=24)

OUT_OF_ORDER = "out_of_order"
_BABY = ("baby", "cot", "crib", "reisebett", "babybett")
_HAUSTIER = ("dog", "pet", "napf", "bowl", "hund", "katze", "cat")
_PARK_GEBUEHR = re.compile(r"garage|parking|parken|stellplatz|parkplatz", re.IGNORECASE)
_FERNBEDIENUNG = re.compile(r"remote|fernbedienung|garage", re.IGNORECASE)

gast_info.VORLAGEN.update({
    "wunsch_vorhanden": {
        "de": "{artikel} ist in {wohnung} bereits vorhanden. Ort: {ort}.",
        "en": "{artikel} is already available in {wohnung}. Location: {ort}.",
    },
    "wunsch_aufbau": {
        "de": "{artikel} wird vor Ihrer Ankunft in {wohnung} für Sie aufgebaut.",
        "en": "{artikel} will be set up for you in {wohnung} before you arrive.",
    },
    "wunsch_bringen": {
        "de": "Wir bringen {artikel} vor Ihrer Ankunft in {wohnung}.",
        "en": "We will bring {artikel} to {wohnung} before you arrive.",
    },
    "wunsch_kauf": {
        "de": "Wir besorgen {artikel} und bringen ihn in {wohnung}. Wir melden uns, sobald er da ist.",
        "en": "We are getting {artikel} and will bring it to {wohnung}. We will let you know "
              "as soon as it is there.",
    },
    "wunsch_absage": {
        "de": "Leider können wir {artikel} nicht bereitstellen. Wir bitten um Verständnis.",
        "en": "Unfortunately we cannot provide {artikel}. Thank you for your understanding.",
    },
    "wunsch_waesche": {
        "de": "Unser Reinigungspartner übernimmt Ihre Wäsche. Wir melden uns mit dem Rückgabetermin.",
        "en": "Our cleaning partner will take care of your laundry. We will let you know when "
              "it will be returned.",
    },
    "parken_hinweis": {
        "de": "Bitte beachten Sie: Die Garagenfernbedienung liegt in {wohnung}, Ort: {ort}. "
              "Gehen Sie zuerst in die Wohnung und holen Sie sie, dann fahren Sie zur Garage.",
        "en": "Please note: the garage remote is inside {wohnung}, location: {ort}. Go to the "
              "apartment first and pick it up, then drive to the garage.",
    },
    "parken_zufahrt": {
        "de": "Ihre Zahlung ist eingegangen. Ihr Stellplatz bei {wohnung} ist bestätigt "
              "({stellplatz}), die Zufahrt ist freigeschaltet.{tipp}",
        "en": "Your payment has arrived. Your parking space at {wohnung} is confirmed "
              "({stellplatz}), access is enabled.{tipp}",
    },
    "parken_absage": {
        "de": "Leider gibt es bei {wohnung} keinen eigenen Stellplatz.{tipp}",
        "en": "Unfortunately there is no parking space at {wohnung}.{tipp}",
    },
    "gepaeck_ja": {
        "de": "Sie können Ihr Gepäck schon abstellen: {wohnung} ist frei und gereinigt.",
        "en": "You can drop your luggage already: {wohnung} is vacant and cleaned.",
    },
    "gepaeck_tipp": {
        "de": "Vor dem Check-in können wir Ihr Gepäck in {wohnung} noch nicht annehmen. {tipp}",
        "en": "We cannot take your luggage in {wohnung} before check-in yet. {tipp}",
    },
})


# ---------- Anliegen, Buchung, Daten ----------

def _anliegen(v) -> list[dict]:
    """Alle Anliegen des Vorgangs aus dem Tagebuch, je (Art, Gegenstand) einmal, mit `seit`."""
    gesehen: dict[tuple[str, str], dict] = {}
    for e in sorted(v.tagebuch, key=lambda e: (e.gemeldet_um, e.nr)):
        if e.fakt != "anliegen":
            continue
        try:
            d = json.loads(e.wert)
        except ValueError:
            continue
        schluessel = (d.get("art", ""), (d.get("gegenstand") or "").strip().lower())
        gesehen.setdefault(schluessel, {"art": d.get("art", ""),
                                        "gegenstand": (d.get("gegenstand") or "").strip(),
                                        "wert": d.get("wert") or "", "seit": e.gemeldet_um})
    return list(gesehen.values())


def _nachfragen(v, art: str) -> list:
    """Spätere Meldungen desselben Anliegens (nach der ersten): Nachfragen des Gastes."""
    eintraege = sorted((e for e in v.tagebuch if e.fakt == "anliegen" and e.bezug == art),
                       key=lambda e: (e.gemeldet_um, e.nr))
    return eintraege[1:]


def _res(v, k):
    rid = v.geschichte or (v.dringlichkeit.reservierung_id if v.dringlichkeit else None)
    if rid is None:
        return None
    try:
        return k.kalender.reservierung(rid)
    except KeyError:
        return None


def _ausstattung(k, w: str) -> list[tuple[str, str, str, str, bool]]:
    return list(getattr(k.welt.wohnung(w), "ausstattung_status", ()) or ())


def _finde(k, w: str, name: str):
    for eintrag in _ausstattung(k, w):
        if eintrag[0].lower() == name.lower():
            return eintrag
    return None


def _braucht(res, name: str) -> bool:
    """Braucht diese Buchung den Artikel? Babybett nur mit Baby, Napf nur mit Haustier."""
    n = name.lower()
    if any(x in n for x in _BABY):
        return res.babys > 0
    if any(x in n for x in _HAUSTIER):
        return res.haustiere > 0
    return True


def _belegung_braucht(res, name: str) -> bool:
    """Wie `_braucht`, aber nur für Artikel, die die Belegung selbst verlangt."""
    n = name.lower()
    if any(x in n for x in _BABY):
        return res.babys > 0
    if any(x in n for x in _HAUSTIER):
        return res.haustiere > 0
    return False


def _nachbarn(k, w: str) -> list[str]:
    """Andere Wohnungen nach Nähe: Haus, Anlage, Stadt."""
    wo = k.welt.wohnung(w)
    reihe: list[str] = []
    for gruppe in (k.welt.im_haus(wo.haus), k.welt.in_anlage(wo.anlage), k.welt.in_stadt(wo.stadt)):
        for c in gruppe:
            if c != w and c not in reihe:
                reihe.append(c)
    return reihe


def _frei_fuer(k, c: str, name: str, von, bis) -> bool:
    """Wohnung `c` kann den Artikel hergeben: im Zeitraum frei oder ohne Gäste, die ihn brauchen."""
    if k.kalender.frei(c, von, bis):
        return True
    belegt = [r for r in k.kalender.reservierungen()
              if r.wohnung_id == c and r.aktiv and r.anreise < bis and r.abreise > von]
    return bool(belegt) and all(not _braucht(r, name) for r in belegt)


def _woher(k, w: str, name: str, res):
    """(Wohnung, Eintrag) einer Nachbarwohnung, die den Abruf-Artikel hergeben kann."""
    for c in _nachbarn(k, w):
        e = _finde(k, c, name)
        if e is None or e[1] == OUT_OF_ORDER or not e[4]:
            continue
        if _frei_fuer(k, c, name, res.anreise, res.abreise):
            return c, e
    return None


def _reinigung_name(k, w: str) -> str:
    partner = k.welt.reinigung(k.welt.wohnung(w).stadt)
    return partner["name"] if partner else ""


def _anreise(res) -> datetime:
    return datetime.combine(res.anreise, time.fromisoformat(res.anreise_zeit or "15:00"), tzinfo=TZ)


def _frist(res, seit: datetime) -> datetime:
    """Anreise − 3 Std.; ist das schon vorbei (Gast da), zwei Stunden ab der Meldung."""
    frist = _anreise(res) - VORLAUF_ANREISE
    return frist if frist > seit else seit + NACH_HAUS


def _tipp(v, tags: set[str], stichworte: tuple[str, ...]) -> str | None:
    """Tipp aus dem Wissen (Faktenblatt): nur Einträge, die die KI nutzen darf."""
    blatt = v.faktenblatt if isinstance(v.faktenblatt, dict) else {}
    for e in blatt.get("wissen", []):
        if not e.get("ki_erlaubt", True) or e.get("gesperrt"):
            continue
        text = (e.get("text") or "")
        gefunden = (e.get("titel") or "") + " " + text
        if set(e.get("tags") or []) & tags or any(s in gefunden.lower() for s in stichworte):
            return text
    return None


def _schwelle() -> float:
    return einstellungen.laden().freigabe_schwelle_eur


def _preis(k, name: str) -> float | None:
    for schluessel, preis in (k.preise or {}).items():
        if schluessel.lower() == name.lower() and isinstance(preis, (int, float)):
            return float(preis)
    return None


def _nachricht(v, k, res, code: str, seit: datetime, slug: str = "", **werte) -> SollTicket:
    s = gast_info.ticket(v, res, code, seit + INFO_FRIST, welt=k.welt,
                         ki=getattr(k, "ki", None), **werte)
    if slug:
        s = _mit_schluessel(s, s.schluessel.replace(f"/{code}#", f"/{code}:{slug}#"))
    return s


def _mit_schluessel(s: SollTicket, schluessel: str) -> SollTicket:
    return replace(s, schluessel=schluessel)


# ---------- Artikel ----------

def _artikel(v, k, res, w: str, a: dict, r: int) -> list[SollTicket]:
    name, seit = a["gegenstand"], a["seit"]
    if not name:
        return []
    eigen = _finde(k, w, name)
    frist = _frist(res, seit)
    partner = _reinigung_name(k, w)
    slug = name
    if eigen is not None and eigen[1] != OUT_OF_ORDER:
        if not eigen[4]:
            return [_nachricht(v, k, res, "wunsch_vorhanden", seit, slug, artikel=eigen[0],
                               ort=eigen[3] or "in der Wohnung")]
        return [_nachricht(v, k, res, "wunsch_aufbau", seit, slug, artikel=eigen[0])]
    nachbar = _woher(k, w, name, res)
    bringen = f"reinigung/bringen/{name}/{res.id}#{r}"
    if nachbar is not None:
        quelle, e = nachbar
        return [
            SollTicket(
                schluessel=bringen, abteilung="reinigung", aktion="auftrag",
                ergebnis=f"{e[0]} aus {k.welt.wohnung(quelle).name} nach {k.welt.wohnung(w).name} "
                         "bringen", frist=frist, vor_ort=True, nachweis="erledigt",
                details=(("an", partner), ("artikel", e[0]), ("von", quelle), ("nach", w),
                         ("ort", e[3]), ("res", res.id))),
            _nachricht(v, k, res, "wunsch_bringen", seit, slug, artikel=e[0]),
        ]
    preis = _preis(k, name)
    if preis is not None:
        kauf = f"lager/kauf/{name}#{r}"
        details = (("artikel", name),)
        if preis >= _schwelle():
            details += (("freigabe", "leitung"),)
        return [
            SollTicket(schluessel=kauf, abteilung="lager", aktion="kauf",
                       ergebnis=f"{name} kaufen", frist=frist - KAUF_VOR_BRINGEN,
                       betrag_eur=preis, nachweis="geliefert", details=details),
            SollTicket(
                schluessel=bringen, abteilung="reinigung", aktion="auftrag",
                ergebnis=f"{name} nach {k.welt.wohnung(w).name} bringen", frist=frist,
                eltern=kauf, startet="nach_erledigung", vor_ort=True, nachweis="erledigt",
                details=(("an", partner), ("artikel", name), ("nach", w), ("res", res.id))),
            _nachricht(v, k, res, "wunsch_kauf", seit, slug, artikel=name),
        ]
    return [_nachricht(v, k, res, "wunsch_absage", seit, slug, artikel=name)]


def _abruf(v, k, res, w: str, anliegen: list[dict], r: int) -> list[SollTicket]:
    """Abruf-Artikel der Wohnung, die die Belegung verlangt (Baby → Bett, Haustier → Napf),
    plus ausdrücklich gewünschte Abruf-Artikel der eigenen Wohnung, als ein Reinigungs-Ticket."""
    gewuenscht = {a["gegenstand"].lower() for a in anliegen if a["art"] == "gegenstand"}
    namen = []
    for name, status, _, _, abruf in _ausstattung(k, w):
        if not abruf or status == OUT_OF_ORDER:
            continue
        if name.lower() in gewuenscht or _belegung_braucht(res, name):
            namen.append(name)
    if not namen:
        return []
    seit = min(a["seit"] for a in anliegen)
    return [SollTicket(
        schluessel=f"reinigung/aufbauen/{res.id}#{r}", abteilung="reinigung", aktion="auftrag",
        ergebnis="Abruf-Artikel in der Wohnung aufbauen", frist=_frist(res, seit), vor_ort=True,
        nachweis="erledigt",
        details=(("an", _reinigung_name(k, w)), ("wohnung", w), ("res", res.id),
                 ("aufbauen", ", ".join(f"{n} aufstellen" for n in namen))))]


# ---------- Parken ----------

def parken_info(welt, w: str) -> dict:
    """Stellplatz laut Wohnung und Haus, Anlage, Stadt (Zugangsinfo, Gebühren); fehlt etwas, leer."""
    wo = welt.wohnung(w)
    ebenen = getattr(welt, "_ebenen", None) or {}
    kette, e = [], ebenen.get(wo.haus)
    while e:
        kette.append(e)
        e = ebenen.get(e.get("parent") or "")
    regel, gebuehr = None, None
    for ebene in kette:
        p = (ebene.get("accessInfo") or {}).get("parking")
        if p and regel is None:
            regel = p
        for fee in (ebene.get("profile") or {}).get("fees") or []:
            if gebuehr is None and _PARK_GEBUEHR.search(fee.get("name") or ""):
                gebuehr = fee
    plaetze = int((regel or {}).get("numberOfSpaces") or 0)
    vorhanden = bool(wo.parken) or plaetze > 0
    inklusive = bool((regel or {}).get("parkingIncluded"))
    betrag, pro_nacht = 0.0, True
    if gebuehr is not None and not inklusive:
        betrag = float(gebuehr.get("amount") or 0.0)
        pro_nacht = gebuehr.get("type") == "per_night"
    return {"vorhanden": vorhanden, "preis": betrag, "pro_nacht": pro_nacht,
            "inklusive": inklusive, "nummer": wo.parken or "",
            "id": f"stellplatz:{w}" if wo.parken else f"stellplatz:{wo.anlage}"}


def _fernbedienung(k, w: str):
    for e in _ausstattung(k, w):
        if _FERNBEDIENUNG.search(e[0]) and e[1] != OUT_OF_ORDER and e[3]:
            return e
    return None


def _bezahlt(v, res, key: str) -> bool:
    return "ja" in {v.wert("bezahlt", res.id), v.wert("bezahlt", ""), v.wert("bezahlt", key)}


def _parken(v, k, res, w: str, a: dict, r: int) -> list[SollTicket]:
    seit = a["seit"]
    if v.wert("gast_selbsthilfe", res.id) == "strasse" or v.wert("gast_selbsthilfe", "") == "strasse":
        return []                                       # der Gast hat selbst geparkt
    info = parken_info(k.welt, w)
    wohnung = k.welt.wohnung(w).name
    if not info["vorhanden"]:
        tipp = _tipp(v, {"parking"}, ("park",))
        out = [_nachricht(v, k, res, "parken_absage", seit, wohnung=wohnung,
                          tipp=f" Tipp: {tipp}" if tipp else "")]
        if not tipp:
            out.append(SollTicket(
                schluessel=f"objektbetreuung/wissen/parken#{r}", abteilung="objektbetreuung",
                aktion="frage", ergebnis=f"Wissenslücke schließen: Wo können Gäste von {wohnung} "
                                         "parken?", nachweis="antwort"))
        return out
    nachte = max((res.abreise - res.anreise).days, 1)
    betrag = info["preis"] * (nachte if info["pro_nacht"] else 1)
    hold = f"zentrale_planung/stellplatz#{r}"
    out = [SollTicket(
        schluessel=hold, abteilung="zentrale_planung", aktion="hold",
        ergebnis=f"Stellplatz bei {wohnung} für die Buchung blockieren",
        nachweis="bezahlt" if betrag > 0 else "erledigt",
        details=(("wohnung", info["id"]), ("von", res.anreise.isoformat()),
                 ("bis", res.abreise.isoformat())))]
    zahlungslink = zahlung.link_key(res.id, "parken", r)
    if betrag > 0:
        out.append(zahlung.link_ticket(res, betrag, "Stellplatz", seit + INFO_FRIST,
                                       zusatz="parken", runde=r, eltern=hold))
    fern = _fernbedienung(k, w)
    if fern is not None:
        out.append(_nachricht(v, k, res, "parken_hinweis", seit, wohnung=wohnung, ort=fern[3]))
        # Nachfrage zum selben Anliegen (z. B. an der Garage): nur antworten, kein neuer Hold,
        # kein neuer Zahlungslink (ABDECKUNG S05#4).
        for n, e in enumerate(_nachfragen(v, "parken"), start=1):
            out.append(_nachricht(v, k, res, "parken_hinweis", e.gemeldet_um,
                                  slug=f"nachfrage{n}", wohnung=wohnung, ort=fern[3]))
    if betrag <= 0 or _bezahlt(v, res, zahlungslink):
        tipp = _tipp(v, {"parking", "garage"}, ("garage", "tor "))
        out.append(_nachricht(v, k, res, "parken_zufahrt", seit, wohnung=wohnung,
                              stellplatz=info["nummer"] or "Stellplatz",
                              tipp=f" Tipp: {tipp}" if tipp else ""))
    return out


# ---------- Gepäck und Wäsche ----------

def _frei_und_sauber(k, res, w: str, seit: datetime) -> bool:
    if seit.date() != res.anreise or k.kalender.anwesend(w, seit) is not None:
        return False
    plan = getattr(k, "reinigungsplan", None)
    if plan is None:
        return True
    return not [j for j in plan.alle()
                if j["wohnung"] == w and j["geplant"] is not None
                and j["geplant"].date() == seit.date()
                and j["status"] not in ("finished", "gestrichen")]


def _gepaeck(v, k, res, w: str, a: dict, r: int) -> list[SollTicket]:
    seit, wohnung = a["seit"], k.welt.wohnung(w).name
    if _frei_und_sauber(k, res, w, seit):
        return [_nachricht(v, k, res, "gepaeck_ja", seit, wohnung=wohnung)]
    tipp = _tipp(v, {"luggage"}, ("gepäck", "luggage"))
    out = [_nachricht(v, k, res, "gepaeck_tipp", seit, wohnung=wohnung,
                      tipp=tipp or "Wir klären eine Möglichkeit in der Nähe und melden uns.")]
    if not tipp:
        out.append(SollTicket(
            schluessel=f"objektbetreuung/wissen/gepaeck#{r}", abteilung="objektbetreuung",
            aktion="frage", ergebnis=f"Wissenslücke schließen: Wo können Gäste von {wohnung} "
                                     "vor dem Check-in Gepäck lassen?", nachweis="antwort"))
    return out


def _waesche(v, k, res, w: str, a: dict, r: int) -> list[SollTicket]:
    seit = a["seit"]
    preis = _preis(k, "waesche_service")
    try:
        frist = datetime.fromisoformat(a["wert"]).replace(tzinfo=TZ) if a["wert"] else None
    except ValueError:
        frist = None
    return [
        SollTicket(
            schluessel=f"reinigung/waesche/{res.id}#{r}", abteilung="reinigung", aktion="auftrag",
            ergebnis="Wäsche des Gastes übernehmen (Wäsche-Service)",
            frist=frist or seit + WAESCHE_FRIST, betrag_eur=preis, nachweis="erledigt",
            details=(("an", _reinigung_name(k, w)), ("wohnung", w), ("res", res.id),
                     ("wunsch", a["wert"]))),
        _nachricht(v, k, res, "wunsch_waesche", seit),
    ]


# ---------- Workflow-Schnittstelle (R47) ----------

def soll(v, k) -> list[SollTicket]:
    res = _res(v, k)
    anliegen = _anliegen(v)
    if res is None or not anliegen:
        return []
    r, w = v.runde, res.wohnung_id
    out: list[SollTicket] = []
    for a in anliegen:
        if a["art"] == "gegenstand":
            out += _artikel(v, k, res, w, a, r)
        elif a["art"] == "parken":
            out += _parken(v, k, res, w, a, r)
        elif a["art"] == "gepaeck":
            out += _gepaeck(v, k, res, w, a, r)
        elif a["art"] == "waesche":
            out += _waesche(v, k, res, w, a, r)
    abruf = _abruf(v, k, res, w, anliegen, r)
    if abruf and not any(s.schluessel.startswith("reinigung/aufbauen/") for s in out):
        out += abruf
    return out


def erledigt(v, k) -> set[str]:
    fertig = {bezug for (fakt, bezug), wert in v.stand.items()
              if (fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")}
    res = _res(v, k)
    if res is not None:
        for s in soll(v, k):
            if s.aktion == "kauf" and v.wert("geliefert", s.detail("artikel")) == "ja":
                fertig.add(s.schluessel)
            if s.aktion == "hold" and s.nachweis == "bezahlt" and _bezahlt(
                    v, res, zahlung.link_key(res.id, "parken", v.runde)):
                fertig.add(s.schluessel)
    return {s for s in fertig if s}


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("lager/kauf/"):
        return [Meldung("geliefert", "ja", schluessel.split("/", 2)[2].rsplit("#", 1)[0])]
    if schluessel.startswith("objektbetreuung/wissen/"):
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def folgeaufgaben(v, k) -> list[tuple[str, str, datetime | None]]:
    """Parken mit Fernbedienung in der Wohnung: die Reinigung legt sie ins Schlüsselfach."""
    res = _res(v, k)
    if res is None or not any(a["art"] == "parken" for a in _anliegen(v)):
        return []
    if not parken_info(k.welt, res.wohnung_id)["vorhanden"] or _fernbedienung(
            k, res.wohnung_id) is None:
        return []
    return [("reinigung", "Garagen-Fernbedienung ins Schlüsselfach legen", None)]


def abgeschlossen(v, k) -> bool:
    if _res(v, k) is None:
        return False
    offen = [s.schluessel for s in soll(v, k) if not s.endgueltig]
    return bool(_anliegen(v)) and all(key in erledigt(v, k) for key in offen)
