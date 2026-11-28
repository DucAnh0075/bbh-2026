"""Entschädigung und Bewertungsfrist (Spec §17.6, §30 Kostenträger, A10; Task 36).

Den Betrag entscheidet der Lead Gästeservice, nie die KI und nie der Workflow: Das
Entscheidungs-Ticket trägt nur Forderung und Vorschlag als Details, der Betrag bleibt
offen, bis `freigeben(…, betrag=…)` den Fakt `betrag_entschieden` setzt. Erst dann
entstehen die Buchung (Träger Arbio, eigener Fehler) und die Nachricht an den Gast.
Eine Drohung mit der Bewertung ändert den Betrag nicht; sie öffnet nur einen Plattform-Fall.

Reine Funktionen: Workflows lesen keine Uhr (R17). Die Frist hängt an `bewertung_bis`
(Fakt, sonst Abreise + `regeln.BEWERTUNGSFRIST_TAGE` um 23:59, Spec A10).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, time, timedelta

from pipeline import regeln
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket

QUELLE = "Spec §17.6, §30, A10"
FAKTEN: set[str] = {
    "anliegen", "bewertung_bis", "gefordert_eur", "vorschlag_eur", "betrag_entschieden",
    "ausgezahlt", "bewertung_veroeffentlicht",
}

VORLAUF_FRIST = timedelta(hours=3)         # Entscheidung spätestens 3 Std. vor Ende der Frist
ANTWORT_FRIST = timedelta(hours=24)
GESTEN_FAMILIEN = ("entschaedigung", "gespraech")
ERGEBNIS = "Entschädigung entscheiden: Der Betrag wird von der Leitung Gästeservice festgelegt"

TEXTE = {
    "de": "Wir haben Ihre Rückmeldung ernst genommen und die vereinbarte Entschädigung "
          "veranlasst. Sie erreicht Sie in den nächsten Tagen. Danke für Ihre Geduld.",
    "en": "We took your feedback seriously and have arranged the agreed compensation. "
          "It will reach you in the next few days. Thank you for your patience.",
}
_ZAHLWORT = {"ein": 1, "eine": 1, "einer": 1, "zwei": 2, "drei": 3, "vier": 4, "fuenf": 5}


# ---------- Hilfen ----------

def _zahl(wert: str | None) -> float | None:
    try:
        return float(str(wert).replace(",", ".")) if wert not in (None, "") else None
    except ValueError:
        return None


def _g(x: float) -> str:
    return f"{x:g}"


def _anliegen(v) -> dict:
    roh = v.wert("anliegen", "entschaedigung")
    if not roh:
        return {}
    try:
        daten = json.loads(roh)
    except ValueError:
        return {}
    return daten if isinstance(daten, dict) else {}


def _bezug(v, fakt: str) -> str | None:
    for (f, bezug), wert in v.stand.items():
        if f == fakt and bezug and wert:
            return bezug
    return None


def _res_id(v, k) -> str | None:
    if v.geschichte:
        return v.geschichte
    d = v.dringlichkeit
    res = (d.reservierung_id if d else None) or _bezug(v, "bewertung_bis") \
        or _bezug(v, "bewertung_veroeffentlicht")
    if res:
        return res
    for gast in k.kalender.reservierungen():
        if gast.wohnung_id in v.wohnung_ids and gast.aktiv:
            return gast.id
    return None


def _fakt(v, fakt: str, *bezuege: str) -> str | None:
    for bezug in bezuege:
        wert = v.wert(fakt, bezug)
        if wert not in (None, ""):
            return wert
    return None


def entscheidung_key(res_id: str, runde: int) -> str:
    return f"gaesteservice/entscheidung/{res_id}#{runde}"


def bewertung_bis(v, k, res) -> datetime:
    """Ende der Bewertungsfrist: Fakt, sonst Abreise + 14 Tage um 23:59 (Spec A10)."""
    roh = v.wert("bewertung_bis", res.id)
    if roh:
        zeit = datetime.fromisoformat(roh)
        return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)
    ende = res.abreise + timedelta(days=regeln.BEWERTUNGSFRIST_TAGE)
    return datetime.combine(ende, time(23, 59), tzinfo=TZ)


def _offene_zusagen(v, k, res_id: str) -> list[str]:
    """Zusagen der Gastgeschichte (Vorgang `zusage`), die niemand erfüllt hat."""
    out = []
    for z in k.vorgaenge.values():
        if z.fallart != "zusage" or z.geschichte != res_id:
            continue
        for (fakt, bezug), wert in sorted(z.stand.items()):
            if fakt != "zusage" or z.wert("zusage_erfuellt", bezug):
                continue
            try:
                d = json.loads(wert)
            except ValueError:
                continue
            art = d.get("art") or bezug.split("/")[0]
            out.append(f"{art} ({d.get('abteilung') or 'Abteilung offen'})")
    return out


def _will_geld(v, offene_zusagen: list[str]) -> bool:
    if _anliegen(v) or offene_zusagen:
        return True
    return any(f in ("gefordert_eur", "vorschlag_eur") and w for (f, _), w in v.stand.items())


def _gefordert(v, res, key: str) -> float | None:
    fakt = _zahl(_fakt(v, "gefordert_eur", key, res.id, ""))
    if fakt is not None:
        return fakt
    wert = str(_anliegen(v).get("wert") or "").lower()
    basis = res.bezahlt or res.gesamt
    prozent = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:%|prozent)", wert)
    if prozent and basis:
        return round(float(prozent.group(1).replace(",", ".")) / 100 * basis, 2)
    euro = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:€|eur|euro)", wert)
    if euro:
        return float(euro.group(1).replace(",", "."))
    return _zahl(wert)


def _geste(kurz: str, res) -> float | None:
    """Betrag einer früheren Geste aus ihrem Kurztext (Euro, Prozent oder Nächte)."""
    text = (kurz or "").lower().replace("ä", "ae")
    euro = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:€|eur|euro)", text)
    if euro:
        return float(euro.group(1).replace(",", "."))
    prozent = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:%|prozent)", text)
    if prozent and (res.bezahlt or res.gesamt):
        return round(float(prozent.group(1).replace(",", ".")) / 100 * (res.bezahlt or res.gesamt), 2)
    naechte = re.search(r"\b(\d+|ein|eine|einer|zwei|drei|vier|fuenf)\s+nacht|\bnaechte?\b", text)
    if naechte and naechte.group(1) and res.nachtpreis:
        wort = naechte.group(1)
        return (int(wort) if wort.isdigit() else _ZAHLWORT[wort]) * float(res.nachtpreis)
    return None


def vorschlag(v, k, res, key: str) -> tuple[float, str] | None:
    """Vorschlag für den Lead (Betrag, Grund): Fakt, Extra der Buchung, früheres Beispiel."""
    fakt = _zahl(_fakt(v, "vorschlag_eur", key, res.id, ""))
    if fakt is not None:
        return fakt, "genannt"
    gegenstand = str(_anliegen(v).get("gegenstand") or "").strip().lower()
    if gegenstand:
        for name, betrag, _status in res.extras:
            if name.strip().lower() == gegenstand:
                return float(betrag), f"Extra der Buchung: {name}"
    archiv = getattr(k, "archiv", None)
    if archiv is not None:
        wohnung = res.wohnung_id
        fruehere = sorted((e for e in archiv.alle()
                           if e.wohnung == wohnung and e.familie in GESTEN_FAMILIEN
                           and _geste(e.kurz, res) is not None), key=lambda e: e.zeit)
        if fruehere:
            letzte = fruehere[-1]
            return float(_geste(letzte.kurz, res)), f"frühere Geste ({letzte.zeit:%d.%m.}): {letzte.kurz}"
    return None


def _tickets_geld(v, k, res, key: str, r: int) -> list[SollTicket]:
    entschieden = _zahl(v.wert("betrag_entschieden", key))
    if entschieden is None or entschieden <= 0:
        return []
    buchung = f"finanzen/erstattung/{res.id}#{r}"
    text = TEXTE["de"] if res.sprache == "de" else TEXTE["en"]
    return [
        SollTicket(
            schluessel=buchung, abteilung="finanzen", aktion="buchung",
            ergebnis=f"Entschädigung buchen: {res.id}", eltern=key, betrag_eur=entschieden,
            endgueltig=True,
            details=(("buchungsart", "ausgabe"), ("traeger", "arbio"))),
        SollTicket(
            schluessel=f"gaesteservice/nachricht/{res.id}#{r}", abteilung="gaesteservice",
            aktion="nachricht", ergebnis="Dem Gast die Entschädigung bestätigen",
            eltern=buchung, endgueltig=True, details=(("res", res.id), ("text", text))),
    ]


# ---------- Schnittstelle (R47) ----------

def soll(v, k) -> list[SollTicket]:
    res_id = _res_id(v, k)
    if res_id is None:
        return []
    res = k.kalender.reservierung(res_id)
    r = v.runde
    ende = bewertung_bis(v, k, res)
    out: list[SollTicket] = []
    zusagen = _offene_zusagen(v, k, res_id)

    if _will_geld(v, zusagen):
        key = entscheidung_key(res_id, r)
        entschieden = _zahl(v.wert("betrag_entschieden", key))
        gefordert = _gefordert(v, res, key)
        details = [("res", res_id), ("traeger", "arbio"),
                   ("bewertung_bis", ende.isoformat())]
        if gefordert is not None:
            details.append(("gefordert", _g(gefordert)))
        vorschlag_ = vorschlag(v, k, res, key)
        if vorschlag_ is not None:
            details += [("vorschlag", _g(vorschlag_[0])), ("vorschlag_grund", vorschlag_[1])]
        if zusagen:
            details.append(("offene_zusagen", "; ".join(zusagen)))
        if v.merkmale & {"aerger", "gesundheit"}:
            details.append(("merkmale", ", ".join(sorted(v.merkmale & {"aerger", "gesundheit"}))))
        out.append(SollTicket(
            schluessel=key, abteilung="gaesteservice", aktion="entschaedigung",
            ergebnis=ERGEBNIS, frist=ende - VORLAUF_FRIST,
            betrag_eur=entschieden, betrag_offen=entschieden is None,
            details=tuple(details), nachweis="ausgezahlt"))
        out += _tickets_geld(v, k, res, key, r)
        # Eine Drohung ändert den Betrag nicht (Spec §17.6); sie öffnet nur den Plattform-Fall.
        drohung = bool(v.merkmale & {"bewertung", "ablehnung"})
        if entschieden is not None and drohung and (gefordert is None or entschieden < gefordert):
            out.append(SollTicket(
                schluessel=f"gaesteservice/plattform_fall#{r}", abteilung="gaesteservice",
                aktion="auftrag", frist=ende,
                ergebnis="Plattform-Fall vorbereiten: Der Gast akzeptiert die Entschädigung "
                         "nicht. Verlauf und Zusagen sachlich dokumentieren, Betrag bleibt",
                details=(("res", res_id), ("kanal", res.kanal),
                         ("entschieden", _g(entschieden)),
                         ("gefordert", _g(gefordert) if gefordert is not None else "")),
                nachweis="erledigt"))

    if v.wert("bewertung_veroeffentlicht", res_id):
        seit = v.seit.get(("bewertung_veroeffentlicht", res_id)) or v.eroeffnet_um
        out.append(SollTicket(
            schluessel=f"gaesteservice/bewertung_antworten/{res_id}#{r}",
            abteilung="gaesteservice", aktion="auftrag", frist=seit + ANTWORT_FRIST,
            ergebnis="Öffentlich auf die Bewertung antworten: sachlich, ohne Betrag und "
                     "ohne Vorwurf",
            details=(("res", res_id), ("kanal", res.kanal),
                     ("bewertung", v.wert("bewertung_veroeffentlicht", res_id) or "")),
            nachweis="erledigt"))
    return out


def erledigt(v, k) -> set[str]:
    """Entscheidung, sobald die Auszahlung gemeldet ist; Aufträge per Klick `erledigt`."""
    fertig = set()
    for key in v.tickets:
        if v.wert("ausgezahlt", key) or (
                v.wert("erledigt", key) == "ja" and not key.startswith("gaesteservice/entscheidung/")):
            fertig.add(key)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("gaesteservice/entscheidung/") and text:
        return [Meldung("ausgezahlt", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    res_id = _res_id(v, k)
    if res_id is None:
        return False
    key = entscheidung_key(res_id, v.runde)
    if key in v.tickets:
        return bool(v.wert("ausgezahlt", key)) or (
            _zahl(v.wert("betrag_entschieden", key)) == 0)
    return bool(v.wert("bewertung_veroeffentlicht", res_id))
