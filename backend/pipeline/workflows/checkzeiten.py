"""Workflow „Check-in- und Check-out-Zeiten“ (Spec §19, HOW_WE_WORK §1–§2, A2).

Anliegen `spaet_checkout` und `frueh_checkin` eines Gastes. Alle Zeiten kommen aus dem
Reinigungsplan (Dauer = Median der abgeschlossenen Abreise-Reinigungen, sonst 3 Std.),
dem Kalender (Anreise am selben Tag) und den Fakten `reinigung_frueheste_start`,
`reinigung_start`, `reinigung_ende`, `bezugsfertig`. Workflows lesen keine Uhr (R17):
„jetzt“ ist immer der Zeitpunkt der Anfrage aus dem Tagebuch.

Die Rechnung für Spät-Checkout und Früh-Check-in steht hier und wird von
`workflows/zusage.py` mitbenutzt (Zusage schon gegeben, §19 Schritt 6).
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, Reservierung, SollTicket

QUELLE = "Spec §19"
FAKTEN: set[str] = {"reinigung_frueheste_start", "ergebnis", "ankunft_eta"}

DAUER_STANDARD = timedelta(hours=3)          # §19 Schritt 1: ohne Historie
SPAETESTER_OHNE_ANREISE = time(14, 0)        # §19 Schritt 3
PREIS_STUNDE_STANDARD = 15.0                 # `preise.spaet_checkout_stunde` (Task 29 trägt ihn ein)
ARTEN = ("spaet_checkout", "frueh_checkin")
# Offene Vorgänge, die den Gast belastet haben: Spät-Checkout dann immer kostenlos (A2).
BELASTEND = frozenset({"defekt", "gebaeude", "nicht_sauber", "zugang"})

TEXTE: dict[str, dict[str, str]] = {
    "spaet_ja": {
        "de": "Gern, Sie können am {tag} bis {zeit} Uhr in der Wohnung bleiben.",
        "en": "Sure, you can stay in the apartment until {zeit} on {tag}.",
    },
    "spaet_gegenangebot": {
        "de": "Bis {wunsch} Uhr geht es leider nicht: {grund}. Wir können Ihnen einen "
              "Check-out am {tag} bis {zeit} Uhr anbieten.",
        "en": "Unfortunately {wunsch} is not possible: {grund}. We can offer you a check-out "
              "until {zeit} on {tag}.",
    },
    "grund_anreise": {
        "de": "um {anreise} Uhr reisen die nächsten Gäste an und die Reinigung dauert {dauer}",
        "en": "the next guests arrive at {anreise} and cleaning takes {dauer}",
    },
    "grund_ohne_anreise": {
        "de": "später als {zeit} Uhr ist ein Check-out bei uns nicht möglich",
        "en": "we cannot offer a check-out later than {zeit}",
    },
    "gebuehr": {
        "de": " Für den späten Check-out fällt eine Gebühr an, den Zahlungslink schicken wir "
              "Ihnen gleich.",
        "en": " A fee applies for the late check-out; we will send you a payment link shortly.",
    },
    "frueh_ja": {
        "de": "Gern, Ihre Wohnung ist am {tag} ab {zeit} Uhr bereit.",
        "en": "Sure, your apartment will be ready from {zeit} on {tag}.",
    },
    "frueh_spaeter": {
        "de": "Um {wunsch} Uhr ist die Wohnung leider noch nicht fertig. Sie ist am {tag} "
              "ab {zeit} Uhr bereit, wir schreiben Ihnen, sobald alles fertig ist.",
        "en": "Unfortunately the apartment is not ready at {wunsch}. It will be ready from "
              "{zeit} on {tag}; we will message you as soon as everything is done.",
    },
    "tipp": {
        "de": " Tipp für Ihr Gepäck: {tipp}",
        "en": " Tip for your luggage: {tipp}",
    },
    "bezugszeit": {
        "de": "Die Reinigung vor Ihrer Anreise dauert heute länger. Ihre Wohnung ist am {tag} "
              "voraussichtlich ab {zeit} Uhr bereit, wir schreiben Ihnen, sobald alles "
              "fertig ist.",
        "en": "Cleaning before your arrival takes longer today. Your apartment will be ready "
              "from about {zeit} on {tag}; we will message you as soon as everything is done.",
    },
    "bezugszeit_normal": {
        "de": "Gute Nachricht: Ihre Wohnung ist am {tag} doch schon ab {zeit} Uhr bereit.",
        "en": "Good news: your apartment will be ready from {zeit} on {tag} after all.",
    },
    "bereit": {
        "de": "Ihre Wohnung ist fertig gereinigt und bereit. Herzlich willkommen!",
        "en": "Your apartment has been cleaned and is ready. Welcome!",
    },
}


# ---------------------------------------------------------------- Zeiten


def _uhr(text: str | None, tag: date | None) -> datetime | None:
    """`"12:30"` (am Tag `tag`) oder ISO-Zeitpunkt → datetime in Europe/Berlin."""
    if not text:
        return None
    text = str(text).strip()
    try:
        if "T" in text or len(text) > 8:
            z = datetime.fromisoformat(text)
            return z.replace(tzinfo=TZ) if z.tzinfo is None else z.astimezone(TZ)
        if tag is None:
            return None
        return datetime.combine(tag, time.fromisoformat(text), tzinfo=TZ)
    except ValueError:
        return None


def _hm(z: datetime | None) -> str:
    return f"{z:%H:%M}" if z is not None else ""


def _tag_text(z: date) -> str:
    return f"{z:%d.%m.}"


def _dauer_text(d: timedelta, sprache: str) -> str:
    stunden = d.total_seconds() / 3600
    zahl = f"{stunden:g}".replace(".", ",") if sprache == "de" else f"{stunden:g}"
    return f"{zahl} Stunden" if sprache == "de" else f"{zahl} hours"


def _text(code: str, sprache: str, **werte) -> str:
    eintrag = TEXTE[code]
    return (eintrag["de"] if sprache == "de" else eintrag["en"]).format(**werte)


# ---------------------------------------------------------------- Daten


def dauer(k, w: str, tag: date | None = None) -> timedelta:
    """§19 Schritt 1: Median der abgeschlossenen Abreise-Reinigungen, ohne die Reinigungen
    am Tag der Anfrage (sonst ändert die eigene, gerade verschobene Reinigung die Dauer)."""
    plan = k.reinigungsplan
    if plan is None:
        return DAUER_STANDARD
    dauern = sorted(j["fertig"] - j["geplant"] for j in plan.alle()
                    if j.get("wohnung") == w and j.get("status") == "finished"
                    and plan.ist_abreise(j) and j.get("fertig") is not None
                    and j.get("geplant") is not None and j["fertig"] > j["geplant"]
                    and (tag is None or j["geplant"].date() != tag))
    return statistics.median(dauern) if dauern else DAUER_STANDARD


def _ankunft(r: Reservierung) -> datetime:
    """Check-in-Zeit der Buchung. Die ETA zählt nicht: Eine frühere kommt nicht vor der
    Check-in-Zeit rein, auf eine spätere verlassen wir uns nicht."""
    return _uhr(r.anreise_zeit, r.anreise)


def _abreise(r: Reservierung) -> datetime:
    return _uhr(r.abreise_zeit, r.abreise)


def anreise_am(k, w: str, tag: date, ausser: str | None = None) -> Reservierung | None:
    treffer = [r for r in k.kalender.reservierungen()
               if r.aktiv and r.wohnung_id == w and r.anreise == tag and r.id != ausser]
    return min(treffer, key=_ankunft) if treffer else None


def abreise_am(k, w: str, tag: date, ausser: str | None = None) -> Reservierung | None:
    treffer = [r for r in k.kalender.reservierungen()
               if r.aktiv and r.wohnung_id == w and r.abreise == tag and r.id != ausser]
    return max(treffer, key=_abreise) if treffer else None


def _job(k, res_id: str | None) -> dict | None:
    plan = k.reinigungsplan
    if plan is None or res_id is None:
        return None
    job_id = plan.job_fuer_abreise(res_id)
    return plan.job(job_id) if job_id else None


def _ursprung(k, job: dict) -> datetime | None:
    """Geplante Zeit vor jeder Verschiebung: Beleg des ersten ausgeführten Verschiebe-Tickets
    (der Beleg ist die alte Zeit), sonst die geplante Zeit des Auftrags."""
    erste = None
    for o in k.vorgaenge.values():
        for t in o.tickets.values():
            if (t.soll.aktion == "reinigung_verschieben" and t.soll.detail("job") == job["id"]
                    and t.beleg and t.ausgefuehrt_um is not None
                    and (erste is None or t.ausgefuehrt_um < erste.ausgefuehrt_um)):
                erste = t
    if erste is not None:
        return _uhr(erste.beleg, None)
    return job.get("geplant")


def _fakt_wohnung(v, k, fakt: str, w: str) -> tuple[str | None, datetime | None]:
    """Fakt mit Bezug Wohnung: eigener Vorgang zuerst, sonst der jüngste andere offene."""
    wert = v.wert(fakt, w)
    if wert is not None:
        return wert, v.seit.get((fakt, w))
    beste: tuple[str | None, datetime | None] = (None, None)
    for o in k.vorgaenge.values():
        if o.id == v.id or o.status == "erledigt" or w not in o.wohnung_ids:
            continue
        x = o.wert(fakt, w)
        seit = o.seit.get((fakt, w))
        if x is not None and (beste[1] is None or (seit is not None and seit > beste[1])):
            beste = (x, seit)
    return beste


def _zusage(k, art: str, res_id: str) -> dict | None:
    """Zusage des Teams (Vorgang `zusage`) für diese Art und Buchung."""
    for o in k.vorgaenge.values():
        if o.fallart != "zusage":
            continue
        roh = o.wert("zusage", f"{art}/{res_id}")
        if roh:
            try:
                return json.loads(roh)
            except ValueError:
                return {"art": art, "wert": ""}
    return None


def _belastet(v, k, res_id: str) -> bool:
    return any(o.id != v.id and o.status != "erledigt" and o.fallart in BELASTEND
               and o.geschichte == res_id for o in k.vorgaenge.values())


def _preis(k) -> float:
    return float((k.preise or {}).get("spaet_checkout_stunde", PREIS_STUNDE_STANDARD))


def _wissen_tipp(v, tag: str) -> str:
    blatt = v.faktenblatt if isinstance(v.faktenblatt, dict) else {}
    for e in blatt.get("wissen", []):
        if tag in (e.get("tags") or []) and e.get("ki_erlaubt", True) and not e.get("gesperrt"):
            return e.get("text") or ""
    return ""


# ---------------------------------------------------------------- Tickets


def _version(stand: dict) -> str:
    return hashlib.sha256(json.dumps(stand, sort_keys=True).encode("utf-8")).hexdigest()[:6]


def nachricht(v, res: Reservierung, code: str, stand: dict, text: str) -> SollTicket:
    """Gast-Information mit Mitteilungsstand (§17.5, R36)."""
    schluessel = f"gaestekommunikation/info/{res.id}/{code}#{v.runde}.{_version(stand)}"
    return SollTicket(
        schluessel=schluessel, abteilung="gaestekommunikation", aktion="nachricht",
        ergebnis=f"Gast informieren: {code}", endgueltig=True,
        details=(("res", res.id), ("text", text), ("stand", json.dumps(stand, sort_keys=True))))


def _nr(key: str, basis: str) -> int:
    rest = key[len(basis) + 1:]
    return int(rest) if rest.isdigit() else 1


def _bisherige(v, praefixe: tuple[str, ...]) -> list[SollTicket]:
    """Soll der vorhandenen Tickets mit diesen Schlüssel-Anfängen (eingefrorener Plan)."""
    return [t.soll for key, t in v.tickets.items()
            if key.startswith(praefixe) and t.status != "zurueckgezogen"]


def _gesendet(v, res_id: str, code: str) -> dict | None:
    """Mitteilungsstand der zuletzt gesendeten Nachricht `code` an `res_id`."""
    praefix = f"gaestekommunikation/info/{res_id}/{code}#"
    stand = None
    for key, t in v.tickets.items():
        if key.startswith(praefix) and t.status in ("ausgefuehrt", "erledigt"):
            try:
                stand = json.loads(t.soll.detail("stand") or "{}")
            except ValueError:
                stand = None
    return stand


def _versioniert(v, basis: str, passt) -> str:
    """Schlüssel eines endgültigen Tickets, dessen Ziel sich ändern kann: die jüngste
    Version, wenn sie passt oder noch änderbar ist, sonst `basis.<n>` (alte bleiben erledigt)."""
    vorhanden = sorted(((key, t) for key, t in v.tickets.items()
                        if key == basis or key.startswith(basis + ".")),
                       key=lambda kt: _nr(kt[0], basis))
    if not vorhanden:
        return basis
    key, t = vorhanden[-1]
    if passt(t) or t.status not in ("erledigt", "zurueckgezogen"):
        return key
    return f"{basis}.{len(vorhanden) + 1}"


@dataclass
class Plan:
    """Ergebnis der Rechnung für eine Buchung."""
    art: str
    res: Reservierung
    w: str
    tag: date
    gegeben: bool
    d: timedelta
    wunsch: datetime | None = None
    angebot: datetime | None = None          # Spät: zugesagter Auszug; Früh: Bezugszeit
    spaetester: datetime | None = None
    ankunft: Reservierung | None = None      # Spät: wer am selben Tag anreist
    job: dict | None = None
    ziel: datetime | None = None             # neue Startzeit der Reinigung
    bezug: datetime | None = None            # realistische Bezugszeit nach der Reinigung
    gebuehr: float = 0.0
    sperre: bool = False
    tickets: list[SollTicket] = field(default_factory=list)


def spaet(v, k, res: Reservierung, wunsch_text: str, gegeben: bool) -> Plan:
    """§19 Schritte 1–7 für den Spät-Checkout von `res`."""
    w, tag = res.wohnung_id, res.abreise
    standard = _abreise(res)
    p = Plan("spaet_checkout", res, w, tag, gegeben, dauer(k, w, tag))
    p.wunsch = _uhr(wunsch_text, tag)
    p.job = _job(k, res.id)
    ursprung = _ursprung(k, p.job) if p.job else None
    frueh_wert, _ = _fakt_wohnung(v, k, "reinigung_frueheste_start", w)
    start_frueh = _uhr(frueh_wert, tag) or ursprung                     # Schritt 2
    p.ankunft = anreise_am(k, w, tag, ausser=res.id)
    if p.ankunft is not None:                                           # Schritt 3
        p.spaetester = _ankunft(p.ankunft) - p.d
    else:
        p.spaetester = datetime.combine(tag, SPAETESTER_OHNE_ANREISE, tzinfo=TZ)
    if gegeben:                                                         # Schritt 6
        p.angebot = p.wunsch or standard
    else:                                                               # Schritt 4
        p.angebot = max(standard, min(p.wunsch or p.spaetester, p.spaetester))
        gesendet = _gesendet(v, res.id, "spaet_checkout")
        if gesendet and _uhr(gesendet.get("angebot"), tag) is not None:
            p.angebot = _uhr(gesendet["angebot"], tag)        # gesagt ist gesagt
    spaeter = p.angebot > standard
    p.sperre = spaeter and p.ankunft is None
    if (not gegeben and p.sperre and not _belastet(v, k, res.id)):      # A2
        stunden = math.ceil((p.angebot - standard).total_seconds() / 3600)
        p.gebuehr = stunden * _preis(k)
    if p.job is not None:
        p.ziel = max(x for x in (p.angebot, start_frueh) if x is not None)
        p.bezug = p.ziel + p.d
    elif spaeter:
        p.bezug = p.angebot + p.d

    r = v.runde
    out = p.tickets
    fertig = p.job is not None and p.job.get("status") == "finished"
    if _ausgezogen(v, k, p) or fertig:
        # Eingefroren: Gast ist raus oder die Reinigung fertig. Keine neuen Versionen,
        # vorhandene Tickets bleiben im Soll (sonst würden sie zurückgezogen).
        praefixe = tuple(f"{a}/{res.id}#" for a in (
            "reinigung/verschieben", "reinigung/zusatzkraft", "zentrale_planung/sperre",
            "finanzen/zusatz", "gaestekommunikation/zahlungslink", "reinigung/plan_beachten"))
        praefixe += (f"gaestekommunikation/info/{res.id}/spaet_checkout#",)
        if p.ankunft is not None:
            praefixe += (f"gaestekommunikation/info/{p.ankunft.id}/bezugszeit#",)
        out += _bisherige(v, praefixe)
        return p
    if p.job is not None:                                               # Schritt 5
        basis = f"reinigung/verschieben/{res.id}#{r}"
        ziel_iso = p.ziel.isoformat()
        schon = any(key == basis or key.startswith(basis + ".") for key in v.tickets)
        if schon or (ursprung is None or p.ziel != ursprung):
            key = _versioniert(v, basis, lambda t: t.soll.detail("neu") == ziel_iso)
            out.append(SollTicket(
                schluessel=key, abteilung="reinigung", aktion="reinigung_verschieben",
                ergebnis=f"Reinigung am {_tag_text(tag)} auf {_hm(p.ziel)} verschieben "
                         f"(Auszug {_hm(p.angebot)})",
                endgueltig=True, details=(("job", p.job["id"]), ("neu", ziel_iso))))
    zu_knapp = (p.ankunft is not None and p.bezug is not None
                and p.bezug > _ankunft(p.ankunft))
    if zu_knapp:
        out.append(SollTicket(                                          # Schritt 6
            schluessel=f"reinigung/zusatzkraft/{res.id}#{r}", abteilung="reinigung",
            aktion="auftrag",
            ergebnis=f"Zweite Reinigungskraft am {_tag_text(tag)} ab {_hm(p.ziel or p.angebot)}: "
                     f"Anreise {_hm(_ankunft(p.ankunft))}, Reinigung bis {_hm(p.bezug)}",
            frist=_ankunft(p.ankunft), details=(("wohnung", w), ("res", p.ankunft.id)),
            nachweis="ergebnis"))
    an = p.ankunft
    if an is not None and p.bezug is not None and (zu_knapp or any(
            key.startswith(f"gaestekommunikation/info/{an.id}/bezugszeit#") for key in v.tickets)):
        # Wer eine Bezugszeit erfahren hat, erfährt auch jede Änderung (§17.5).
        zeit = max(p.bezug, _ankunft(an))
        vorlage = "bezugszeit" if zu_knapp else "bezugszeit_normal"
        out.append(nachricht(v, an, "bezugszeit", {"bezugszeit": _hm(zeit)},
                             _text(vorlage, an.sprache, tag=_tag_text(tag), zeit=_hm(zeit))))
    if p.sperre:                                                        # Schritt 3
        out.append(SollTicket(
            schluessel=f"zentrale_planung/sperre/{res.id}#{r}", abteilung="zentrale_planung",
            aktion="sperre",
            ergebnis=f"Wohnung am {_tag_text(tag)} ab der Abreise sperren (Spät-Checkout "
                     f"{_hm(p.angebot)})",
            details=(("wohnung", w), ("von", tag.isoformat()),
                     ("bis", (tag + timedelta(days=1)).isoformat())),
            nachweis="ausgezogen"))
    if not gegeben:                                                     # Schritt 4
        out.append(_spaet_nachricht(v, p, standard))
    if p.gebuehr > 0:                                                   # A2
        betrag = f"{p.gebuehr:g}"
        out.append(SollTicket(
            schluessel=f"finanzen/zusatz/{res.id}#{r}", abteilung="finanzen", aktion="buchung",
            ergebnis=f"Gebühr Spät-Checkout bis {_hm(p.angebot)} als Forderung buchen",
            betrag_eur=p.gebuehr, endgueltig=True, details=(("buchungsart", "forderung"),
                                                            ("res", res.id))))
        out.append(SollTicket(
            schluessel=f"gaestekommunikation/zahlungslink/{res.id}#{r}",
            abteilung="gaestekommunikation", aktion="zahlungslink",
            ergebnis="Zahlungslink für den Spät-Checkout senden", betrag_eur=p.gebuehr,
            endgueltig=True, eltern=f"finanzen/zusatz/{res.id}#{r}",
            details=(("res", res.id), ("betrag", betrag))))
    plan_beachten = _plan_beachten(v, k, p, standard)                    # Schritt 7
    if plan_beachten is not None:
        out.append(plan_beachten)
    return p


def _spaet_nachricht(v, p: Plan, standard: datetime) -> SollTicket:
    res, sprache = p.res, p.res.sprache
    tag = _tag_text(p.tag)
    if p.wunsch is not None and p.angebot < p.wunsch:
        if p.ankunft is not None:
            grund = _text("grund_anreise", sprache, anreise=_hm(_ankunft(p.ankunft)),
                          dauer=_dauer_text(p.d, sprache))
        else:
            grund = _text("grund_ohne_anreise", sprache, zeit=_hm(p.spaetester))
        text = _text("spaet_gegenangebot", sprache, wunsch=_hm(p.wunsch), grund=grund,
                     tag=tag, zeit=_hm(p.angebot))
    else:
        text = _text("spaet_ja", sprache, tag=tag, zeit=_hm(p.angebot))
    if p.gebuehr > 0:
        text += _text("gebuehr", sprache)
    stand = {"angebot": _hm(p.angebot), "wunsch": _hm(p.wunsch), "gebuehr": p.gebuehr > 0}
    return nachricht(v, res, "spaet_checkout", stand, text)


def _start(v, k, w: str, tag: date) -> datetime | None:
    wert, _ = _fakt_wohnung(v, k, "reinigung_start", w)
    z = _uhr(wert, tag)
    return z if z is not None and z.date() == tag else None


def widerspruch(v, k, p: Plan) -> str | None:
    """§19 Schritt 7: die Reinigung beginnt laut Plan-Ereignis vor dem zugesagten Auszug."""
    standard = _abreise(p.res)
    if p.art != "spaet_checkout" or p.angebot is None or p.angebot <= standard:
        return None
    start = _start(v, k, p.w, p.tag)
    if start is None or start >= p.angebot:
        return None
    if v.wert("ausgezogen", p.res.id) == "ja":
        return None
    return (f"Reinigung begann {_hm(start)}, zugesagter Auszug {_hm(p.angebot)} "
            f"({p.res.id}): Plan beachten")


def _plan_beachten(v, k, p: Plan, standard: datetime) -> SollTicket | None:
    text = widerspruch(v, k, p)
    if text is None:
        return None
    return SollTicket(
        schluessel=f"reinigung/plan_beachten/{p.res.id}#{v.runde}", abteilung="reinigung",
        aktion="auftrag",
        ergebnis=f"Reinigung begann {_hm(_start(v, k, p.w, p.tag))}, der Gast darf bis "
                 f"{_hm(p.angebot)} bleiben: Reinigung unterbrechen und den Plan beachten",
        frist=p.angebot, details=(("wohnung", p.w), ("res", p.res.id)), nachweis="ergebnis")


def frueh(v, k, res: Reservierung, wunsch_text: str, gegeben: bool) -> Plan:
    """Früh-Check-in: frühestens Reinigungsende plus bestätigte Bezugsbereitschaft."""
    w, tag = res.wohnung_id, res.anreise
    p = Plan("frueh_checkin", res, w, tag, gegeben, dauer(k, w, tag))
    p.wunsch = _uhr(wunsch_text, tag)
    ende_wert, _ = _fakt_wohnung(v, k, "reinigung_ende", w)
    ende = _uhr(ende_wert, tag)
    if ende is None or ende.date() != tag:
        vorher = abreise_am(k, w, tag, ausser=res.id)
        job = _job(k, vorher.id) if vorher is not None else None
        geplant = job.get("geplant") if job else None
        frueh_wert, _ = _fakt_wohnung(v, k, "reinigung_frueheste_start", w)
        start = max((x for x in (geplant, _uhr(frueh_wert, tag),
                                 _abreise(vorher) if vorher is not None else None)
                     if x is not None), default=None)
        ende = start + p.d if start is not None else None
    p.bezug = ende
    standard = _ankunft(res)
    if ende is None:
        p.angebot = p.wunsch or standard
    else:
        p.angebot = max(ende, p.wunsch) if p.wunsch is not None else ende
    out = p.tickets
    tag_text = _tag_text(tag)
    ende_gemeldet = _uhr(_fakt_wohnung(v, k, "reinigung_ende", w)[0], tag)
    if ende_gemeldet is not None and ende_gemeldet.date() == tag:
        # Nach dem Reinigungsende keine neue Antwort mehr: „bereit“ bringt die Nachricht.
        out += _bisherige(v, (f"gaestekommunikation/info/{res.id}/frueh_checkin#",
                              f"gaestekommunikation/info/{res.id}/bezugszeit#",
                              f"reinigung/zusatzkraft/{res.id}#"))
    elif not gegeben:
        tipp = _wissen_tipp(v, "luggage")
        code = ("frueh_ja" if p.wunsch is None or p.angebot <= p.wunsch else "frueh_spaeter")
        text = _text(code, res.sprache, tag=tag_text, zeit=_hm(p.angebot),
                     wunsch=_hm(p.wunsch))
        if tipp and code == "frueh_spaeter":
            text += _text("tipp", res.sprache, tipp=tipp)
        out.append(nachricht(v, res, "frueh_checkin",
                             {"bezugszeit": _hm(p.angebot), "wunsch": _hm(p.wunsch)}, text))
    elif p.wunsch is not None and ende is not None and ende > p.wunsch:
        out.append(SollTicket(
            schluessel=f"reinigung/zusatzkraft/{res.id}#{v.runde}", abteilung="reinigung",
            aktion="auftrag",
            ergebnis=f"Zweite Reinigungskraft am {tag_text}: Früh-Check-in {_hm(p.wunsch)} "
                     f"zugesagt, Reinigung bis {_hm(ende)}",
            frist=p.wunsch, details=(("wohnung", w), ("res", res.id)), nachweis="ergebnis"))
        out.append(nachricht(v, res, "bezugszeit", {"bezugszeit": _hm(ende)},
                             _text("bezugszeit", res.sprache, tag=tag_text, zeit=_hm(ende))))
    if bereit(v, k, w, tag):
        out.append(nachricht(v, res, "bereit", {"bereit": tag.isoformat()},
                             _text("bereit", res.sprache)))
    return p


def bereit(v, k, w: str, tag: date) -> bool:
    """HOW_WE_WORK §2: Reinigung fertig und danach ein gültiger Scan „bereit“ (§17.11)."""
    ende_wert, _ = _fakt_wohnung(v, k, "reinigung_ende", w)
    ende = _uhr(ende_wert, tag)
    if ende is None or ende.date() != tag:
        return False
    if v.wert("bezugsfertig", w) != "ja":
        return False
    seit = v.seit.get(("bezugsfertig", w))
    return seit is not None and seit >= ende


def _ausgezogen(v, k, p: Plan) -> bool:
    if v.wert("ausgezogen", p.res.id) == "ja":
        return True
    ende_wert, _ = _fakt_wohnung(v, k, "reinigung_ende", p.w)
    ende = _uhr(ende_wert, p.tag)
    return ende is not None and ende.date() == p.tag


def plan_erledigt(v, k, p: Plan) -> set[str]:
    """Nachweise der Tickets eines Plans (§17.7)."""
    fertig: set[str] = set()
    vorbei = _ausgezogen(v, k, p) if p.art == "spaet_checkout" else False
    ende_da = v.wert("reinigung_ende", p.w) is not None or vorbei
    for s in p.tickets:
        key = s.schluessel
        if v.wert("erledigt", key) == "ja" or v.wert("ergebnis", key):
            fertig.add(key)
        elif s.aktion == "sperre" and vorbei:
            fertig.add(key)
        elif s.aktion == "auftrag" and ende_da:
            fertig.add(key)
    return fertig


def plan_fertig(v, k, p: Plan) -> bool:
    """Ist die Anfrage durch? Spät: Gast ist ausgezogen oder die Reinigung fertig.
    Früh: der Gast hat „bereit“ bekommen oder ist eingezogen."""
    if p.art == "spaet_checkout":
        return _ausgezogen(v, k, p)
    return v.wert("eingezogen", p.res.id) == "ja" or bereit(v, k, p.w, p.tag)


# ---------------------------------------------------------------- Anliegen


def _anfragen(v) -> list[tuple[str, dict, datetime]]:
    liste = []
    for art in ARTEN:
        roh = v.wert("anliegen", art)
        if not roh:
            continue
        try:
            daten = json.loads(roh)
        except ValueError:
            daten = {"art": art, "wert": ""}
        liste.append((art, daten, v.seit.get(("anliegen", art)) or v.eroeffnet_um))
    return liste


def _res_fuer(v, k, art: str, um: datetime) -> Reservierung | None:
    """Für wen gilt die Anfrage? Spät: wer zur Zeit der Anfrage da ist, sonst die
    Gastgeschichte, sonst die nächste Abreise. Früh: die Gastgeschichte, wenn sie noch
    anreist, sonst die nächste Anreise nach der Anfrage."""
    if not v.wohnung_ids:
        return None
    w = v.wohnung_ids[0]
    kal = k.kalender
    eigene = None
    if v.geschichte:
        try:
            eigene = kal.reservierung(v.geschichte)
        except KeyError:
            eigene = None
    if eigene is not None and (eigene.wohnung_id != w or not eigene.aktiv):
        eigene = None
    alle = [r for r in kal.reservierungen() if r.aktiv and r.wohnung_id == w]
    if art == "spaet_checkout":
        da = kal.anwesend(w, um)
        if da is not None:
            return da
        if eigene is not None and _abreise(eigene) >= um:
            return eigene
        kommend = [r for r in alle if _abreise(r) >= um]
        return min(kommend, key=_abreise) if kommend else None
    if eigene is not None and _ankunft(eigene) > um and kal.anwesend(w, um) is not eigene:
        return eigene
    kommend = [r for r in alle if _ankunft(r) > um]
    return min(kommend, key=_ankunft) if kommend else None


def plaene(v, k) -> list[Plan]:
    out = []
    for art, daten, um in _anfragen(v):
        res = _res_fuer(v, k, art, um)
        if res is None:
            continue
        if _zusage(k, art, res.id) is not None:     # das Team hat schon zugesagt: Vorgang zusage
            continue
        rechnen = spaet if art == "spaet_checkout" else frueh
        out.append(rechnen(v, k, res, daten.get("wert", ""), gegeben=False))
    return out


# ---------------------------------------------------------------- Schnittstelle (T9, R47)


def soll(v, k) -> list[SollTicket]:
    return [s for p in plaene(v, k) for s in p.tickets]


def erledigt(v, k) -> set[str]:
    fertig: set[str] = set()
    for p in plaene(v, k):
        fertig |= plan_erledigt(v, k, p)
    return fertig


def widersprueche(v, k) -> list[str]:
    """Texte für `WIDERSPR` (KERN-BEDARF: der Kern schreibt sie einmal je Vorgang)."""
    return [t for p in plaene(v, k) if (t := widerspruch(v, k, p)) is not None]


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    return []          # `ergebnis` aus dem Klick-Text trägt der Kern ein (KLICK_NACHWEIS)


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    return all(plan_fertig(v, k, p) for p in plaene(v, k))
