"""Workflow „Befall“ (Spec §29; A4, A5, A13; R10, R47).

Sperre sofort über alle Kanäle bis `befall_frei`; erst der Eigentümer-Anruf, dann der
Schädlingsbekämpfer (`nach_erledigung`); Reinigung der Wohnung gestrichen, Hygiene-Reinigung
durch den Partner mit der Kraft, die zuletzt drin war, und ihren anderen Einsätzen am selben
Tag; jede Anreise bis zur Freigabe bekommt einen Vorgang „Anreise gefährdet“.
Workflows lesen keine Uhr (R17): „jetzt“ ist der Zeitpunkt der Meldung im Tagebuch.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from pipeline import regeln
from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import gast_info

QUELLE = "Spec §29, A4, A5, A13"
FAKTEN: set[str] = {
    "defekt", "erledigt", "antwort", "frist_abgelaufen", "ausgezahlt",
    "befall_frei", "termin", "termin2", "beleg_fotos",
    "eigentuemer_anwesend_noetig", "eigentuemer_zustimmung_bis_eur", "eigentuemer_lehnt_ab",
    "gast_selbsthilfe", "auslage_eur",
}

GEWERK = "schaedlinge"
SPERRE_STANDARD = timedelta(days=14)      # ohne Termin der Firma: zwei Wochen (wie storno.py)
ZWEITER_BESUCH = timedelta(days=14)       # A4: zweiter Besuch, Standardabstand
FRUEHERE_FENSTER = timedelta(days=365)    # Spec §30: 12 Monate
INFO_FRIST = timedelta(minutes=15)


# ---------- Hilfen ----------

def _w(v) -> str:
    return v.wohnung_ids[0]


def _seit(v) -> datetime:
    return v.seit.get(("defekt", _w(v))) or v.eroeffnet_um


def _tag(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text[:10]) if text else None
    except ValueError:
        return None


def _zahl(wert: str | None) -> float | None:
    try:
        return float(str(wert).replace(",", ".")) if wert not in (None, "") else None
    except ValueError:
        return None


def _frei(v) -> bool:
    return v.wert("befall_frei") == "ja"


def _termine(v) -> tuple[date | None, date | None]:
    t1 = _tag(v.wert("termin"))
    t2 = _tag(v.wert("termin2")) or (t1 + ZWEITER_BESUCH if t1 else None)
    return t1, t2


def _sperre_bis(v) -> date:
    """A4: buchbar nach dem ersten Besuch und der Freigabe der Firma."""
    t1, _ = _termine(v)
    return t1 + timedelta(days=1) if t1 else _seit(v).date() + SPERRE_STANDARD


def _gast(v, k):
    """Die Buchung, die zum Zeitpunkt der Meldung in der Wohnung wohnt."""
    return k.kalender.anwesend(_w(v), _seit(v))


def _key(v, name: str) -> str:
    return f"{name}#{v.runde}"


def _familie(symptom: str | None) -> set[str]:
    for name, symptome in regeln.FAMILIE.items():
        if symptom in symptome:
            return {name, *symptome}
    return {GEWERK, *regeln.FAMILIE.get(GEWERK, ())}


def _betrieb(k, stadt: str, zeit: datetime) -> dict | None:
    """Schädlingsbekämpfer der Stadt, sonst der erste mit dem Gewerk (Spezialbetrieb)."""
    betrieb = k.welt.dienstleister(stadt, GEWERK, zeit)
    if betrieb is not None:
        return betrieb
    for p in getattr(k.welt, "personen", []):
        if p.get("type") == "Technician" and GEWERK in k.welt.gewerke(p):
            return p
    return None


# ---------- Reinigung (A13) ----------

def _zu_streichen(v, k) -> list[dict]:
    """Reinigungen der Wohnung ab der Meldung bis zum Ende der Sperre."""
    plan = k.reinigungsplan
    if plan is None:
        return []
    von, bis = _seit(v).date(), _sperre_bis(v)
    out = []
    for j in plan.alle():
        g = j.get("geplant")
        if (j.get("wohnung") != _w(v) or j.get("art") != "housekeeping" or g is None
                or not (von <= g.date() < bis) or j.get("status") == "finished"):
            continue
        if j.get("status") == "gestrichen" and _key(v, f"reinigung/streichen/{j['id']}") not in v.tickets:
            continue                                    # von jemand anderem gestrichen
        out.append(j)
    return sorted(out, key=lambda j: j["geplant"])


def _zuletzt_drin(v, k, gestrichen: list[dict]) -> str:
    """Kraft der letzten fertigen Reinigung vor der Meldung, sonst die der gestrichenen."""
    plan = k.reinigungsplan
    seit = _seit(v)
    fertig = [j for j in (plan.alle() if plan else [])
              if j.get("wohnung") == _w(v) and j.get("fertig") is not None
              and j["fertig"] <= seit and j.get("wer")]
    if fertig:
        return max(fertig, key=lambda j: j["fertig"])["wer"]
    return next((j["wer"] for j in gestrichen if j.get("wer")), "")


def _umplanen(v, k, kraft: str, gestrichen: list[dict]) -> list[str]:
    """Andere Einsätze der Kraft am selben Tag (A13: an dem Tag in keine andere Wohnung)."""
    plan = k.reinigungsplan
    if plan is None or not kraft:
        return []
    tage = sorted({_seit(v).date()} | {j["geplant"].date() for j in gestrichen})
    out = []
    for tag in tage:
        for j in plan.jobs_von(kraft, tag):
            if j.get("wohnung") == _w(v):
                continue
            name = (k.welt.wohnung(j["wohnung"]).name
                    if j.get("wohnung") in getattr(k.welt, "wohnungen", {}) else j.get("wohnung"))
            out.append(f"{j['geplant']:%d.%m. %H:%M} {name}: {j.get('name') or 'Reinigung'}")
    return out


def _reinigung(v, k) -> list[SollTicket]:
    w = _w(v)
    gestrichen = _zu_streichen(v, k)
    out = [SollTicket(
        schluessel=_key(v, f"reinigung/streichen/{j['id']}"), abteilung="reinigung",
        aktion="reinigung_streichen",
        ergebnis=f"Reinigung am {j['geplant']:%d.%m. %H:%M} streichen: Befall, Wohnung gesperrt",
        endgueltig=True, details=(("job", j["id"]), ("wohnung", w)))
        for j in gestrichen]
    partner = k.welt.reinigung(k.welt.wohnung(w).stadt)
    kraft = _zuletzt_drin(v, k, gestrichen)
    kraefte = list(dict.fromkeys(x for x in (kraft, *(j.get("wer") for j in gestrichen)) if x))
    umplanen = list(dict.fromkeys(u for x in kraefte for u in _umplanen(v, k, x, gestrichen)))
    ergebnis = f"Hygiene-Reinigung nach Befall in {k.welt.wohnung(w).name}"
    if kraefte:
        ergebnis += (f". Betroffene Kräfte: {', '.join(kraefte)}" if len(kraefte) > 1
                     else f". Zuletzt drin: {kraefte[0]}")
        if umplanen:
            ergebnis += f", am selben Tag in keine andere Wohnung: {'; '.join(umplanen)} umplanen"
    out.append(SollTicket(
        schluessel=_key(v, "reinigung/hygiene"), abteilung="reinigung", aktion="auftrag",
        ergebnis=ergebnis,
        details=(("an", partner["name"] if partner else ""), ("wohnung", w),
                 ("zuletzt_drin", kraft), ("umplanen", "; ".join(umplanen))),
        nachweis="erledigt"))
    return out


# ---------- Soll ----------

def soll(v, k) -> list[SollTicket]:
    w = _w(v)
    seit = _seit(v)
    stadt = k.welt.wohnung(w).stadt
    t1, t2 = _termine(v)
    out: list[SollTicket] = []

    # 1. Sperre sofort, alle Kanäle, bis zur Freigabe der Firma (A4).
    out.append(SollTicket(
        schluessel=_key(v, "zentrale_planung/sperre"), abteilung="zentrale_planung",
        aktion="sperre", ergebnis="Wohnung wegen Befall sperren, bis die Firma sie freigibt",
        details=(("wohnung", w), ("von", seit.date().isoformat()),
                 ("bis", _sperre_bis(v).isoformat())),
        nachweis="befall_frei"))
    if t2 is not None:
        out.append(SollTicket(
            schluessel=_key(v, "zentrale_planung/sperre2"), abteilung="zentrale_planung",
            aktion="sperre", ergebnis=f"Wohnung für den zweiten Besuch am {t2:%d.%m.} sperren",
            details=(("wohnung", w), ("von", t2.isoformat()),
                     ("bis", (t2 + timedelta(days=1)).isoformat())),
            nachweis="befall_frei"))

    # 2. Eigentümer zuerst, dann die Firma (A5); Bedingungen als Fakten im Auftrag.
    anruf = _key(v, "objektbetreuung/eigentuemer_anruf")
    out.append(SollTicket(
        schluessel=anruf, abteilung="objektbetreuung", aktion="frage",
        ergebnis="Eigentümer anrufen: Befall melden, Bedingungen (Anwesenheit, Firmenwahl) "
                 "klären und eintragen",
        frist=seit + timedelta(hours=2), nachweis="antwort"))
    betrieb = _betrieb(k, stadt, seit)
    details: tuple[tuple[str, str], ...] = (("an", betrieb["name"] if betrieb else ""),
                                            ("wohnung", w), ("symptom", v.symptom or GEWERK))
    for fakt in ("eigentuemer_anwesend_noetig", "eigentuemer_zustimmung_bis_eur"):
        if v.wert(fakt) is not None:
            details += ((fakt, v.wert(fakt)),)
    if t1 is not None:
        details += (("termin", t1.isoformat()),)
    if t2 is not None:
        details += (("termin2", t2.isoformat()),)
    out.append(SollTicket(
        schluessel=_key(v, "objektbetreuung/schaedlingsbekaempfung"), abteilung="objektbetreuung",
        aktion="auftrag",
        ergebnis=f"Schädlingsbekämpfung in {k.welt.wohnung(w).name} beauftragen, Termin eintragen "
                 "und die schriftliche Freigabe der Firma melden",
        eltern=anruf, startet="nach_erledigung", details=details, nachweis="befall_frei"))

    # 3. Reinigung gestrichen, Hygiene-Reinigung (A13).
    out += _reinigung(v, k)

    # 4. Gast: informieren; Selbsthilfe → Auslage und Restnächte erstatten.
    res = _gast(v, k)
    if res is not None and not _frei(v):
        out.append(gast_info.ticket(v, res, "wir_klaeren", seit + INFO_FRIST, welt=k.welt,
                                    ki=getattr(k, "ki", None)))
    out += _selbsthilfe(v, k)
    return out


def _selbsthilfe_res(v) -> str | None:
    for (fakt, bezug), wert in v.stand.items():
        if fakt == "gast_selbsthilfe" and bezug and wert:
            return bezug
    return None


def _selbsthilfe(v, k) -> list[SollTicket]:
    res_id = _selbsthilfe_res(v)
    if res_id is None:
        return []
    res = k.kalender.reservierung(res_id)
    auslage = _zahl(v.wert("auslage_eur"))
    ab = (v.seit.get(("gast_selbsthilfe", res_id)) or _seit(v)).date()
    rest = max(0, (res.abreise - ab).days)
    out = [SollTicket(
        schluessel=_key(v, f"gaesteservice/erstattung/{res_id}"), abteilung="gaesteservice",
        aktion="erstattung", ergebnis="Auslage des Gastes (Selbsthilfe) erstatten",
        betrag_eur=auslage, betrag_offen=auslage is None, nachweis="erledigt",
        details=(("res", res_id),))]
    if rest:
        preis = res.nachtpreis
        out.append(SollTicket(
            schluessel=_key(v, f"gaesteservice/erstattung_restnaechte/{res_id}"),
            abteilung="gaesteservice", aktion="erstattung",
            ergebnis=f"Restnächte erstatten: {rest}",
            betrag_eur=rest * float(preis) if preis else None, betrag_offen=not preis,
            nachweis="erledigt", details=(("res", res_id),)))
    return out


# ---------- Erledigt, Meldungen, Folgen ----------

def erledigt(v, k) -> set[str]:
    fertig: set[str] = set()
    for (fakt, bezug), wert in v.stand.items():
        if bezug and ((fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")
                      or (fakt == "ausgezahlt" and wert)):
            fertig.add(bezug)
    if _frei(v):                                       # R10: Sperre bei `befall_frei`
        fertig |= {_key(v, "zentrale_planung/sperre"), _key(v, "zentrale_planung/sperre2"),
                   _key(v, "objektbetreuung/schaedlingsbekaempfung")}
    for key, t in v.tickets.items():                   # R36
        if key.startswith("gaestekommunikation/info/") and t.status in ("ausgefuehrt", "erledigt"):
            fertig.add(key)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("objektbetreuung/eigentuemer_anruf#"):
        return [Meldung("antwort", text, schluessel)]
    if schluessel.startswith("objektbetreuung/schaedlingsbekaempfung#"):
        return [Meldung("befall_frei", "ja")]          # Klick = schriftliche Freigabe der Firma
    return []


def fruehere(v, k) -> int:
    """Frühere Meldungen derselben Symptomfamilie in der Wohnung, 12 Monate (Archiv, Vorgänge)."""
    w, seit = _w(v), _seit(v)
    namen = _familie(v.symptom)
    n = 0
    if k.archiv is not None:
        n += sum(1 for e in k.archiv.alle()
                 if e.wohnung == w and e.familie in namen and seit - FRUEHERE_FENSTER <= e.zeit < seit)
    n += sum(1 for o in k.vorgaenge.values()
             if o.id != v.id and o.ursache != v.id and w in o.wohnung_ids
             and o.symptom in namen and o.eroeffnet_um < seit)
    return n


def folgen(v, k) -> list[tuple[int, Meldung]]:
    out: list[tuple[int, Meldung]] = []
    n = fruehere(v, k)
    if n and v.wert("fruehere_meldungen") != str(n):
        out.append((v.id, Meldung("fruehere_meldungen", str(n))))
    if _frei(v) and v.wert("defekt", _w(v)) != "nein":
        out.append((v.id, Meldung("defekt", "nein", _w(v))))   # Anreise-Vorgänge schließen
    return out


def folgevorgaenge(v, k) -> list[dict]:
    """Jede Anreise bis zur Freigabe: Vorgang „Anreise gefährdet“ (dort `vorab_umzug`, T39).
    Der Kern legt je Fallart und `betrifft_res` einen Folge-Vorgang an (K3)."""
    if _frei(v):
        return []
    w, von, bis = _w(v), _seit(v).date(), _sperre_bis(v)
    gast = _gast(v, k)
    out = []
    for r in sorted(k.kalender.reservierungen(), key=lambda r: r.anreise):
        if (r.wohnung_id != w or not r.aktiv or (gast is not None and r.id == gast.id)
                or not (von <= r.anreise < bis)):
            continue
        out.append({"fallart": "anreise_gefaehrdet", "symptom": v.symptom, "wohnung_ids": [w],
                    "meldungen": [Meldung("betrifft_res", r.id),
                                  Meldung("anreise", r.anreise.isoformat()),
                                  Meldung("reparatur_fruehestens", bis.isoformat())]})
    return out


def abgeschlossen(v, k) -> bool:
    return _frei(v)
