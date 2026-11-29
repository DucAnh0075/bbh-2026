"""Storno-Angebot als Standardweg, Entschädigung nach Selbsthilfe (Spec §4.2, §4.3, §6.3).

Reine Funktionen: alles Nötige steht im Stand, in der Kette und im Kalender (R17).
Nach dem Ausführen steht die ursprüngliche Abreise nicht mehr im Kalender; sie wird
deshalb aus dem Beleg des Verkürzen-Tickets gelesen und nirgends zwischengespeichert.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import gast_info, zahlung

QUELLE = "Spec §4.2, §4.3, §6.3"
ANGEBOT_FRIST = timedelta(minutes=30)
INFO_FRIST = timedelta(minutes=15)
SPERRE_STANDARD_TAGE = 14


def _bezug(v, fakt: str) -> str | None:
    for (f, bezug), wert in v.stand.items():
        if f == fakt and bezug and wert:
            return bezug
    return None


def _res_id(v) -> str | None:
    d = v.dringlichkeit
    return _bezug(v, "storno_zustimmung") or (d.reservierung_id if d else None)


def _repariert(v) -> bool:
    obj = v.objekt if v.objekt and v.objekt != "wohnung" else v.wohnung_ids[0]
    return v.wert("defekt", obj) == "nein"


def _verkuerzen_key(res_id: str, r: int) -> str:
    return f"zentrale_planung/verkuerzen/{res_id}#{r}"


def _angebot_key(res_id: str, r: int) -> str:
    return f"gaestekommunikation/storno_angebot/{res_id}#{r}"


def _zahl(wert: str | None) -> float | None:
    try:
        return float(str(wert).replace(",", ".")) if wert not in (None, "") else None
    except ValueError:
        return None


def _urspruengliche_abreise(v, res, r: int) -> date:
    t = v.tickets.get(_verkuerzen_key(res.id, r))
    if t is not None and t.status in ("ausgefuehrt", "erledigt") and t.beleg:
        return date.fromisoformat(t.beleg[:10])
    return res.abreise


def _kette_nach_zustimmung(v, k, res) -> list[SollTicket]:
    r = v.runde
    w = v.wohnung_ids[0]
    zeit = v.seit.get(("storno_zustimmung", res.id)) or v.stufe_seit or v.eroeffnet_um
    ab_alt = _urspruengliche_abreise(v, res, r)
    neu = min(res.abreise, zeit.date() + timedelta(days=1))
    rest = (ab_alt - neu).days
    verkuerzen = _verkuerzen_key(res.id, r)
    reinigung = k.welt.reinigung(k.welt.wohnung(w).stadt)
    nachtpreis = res.nachtpreis
    anreise = k.kalender.naechste_anreise(w, neu)
    bis = anreise if anreise is not None else neu + timedelta(days=SPERRE_STANDARD_TAGE)
    out = [
        SollTicket(
            schluessel=verkuerzen, abteilung="zentrale_planung", aktion="verkuerzen",
            ergebnis=f"Buchung auf den {neu:%d.%m.} verkürzen", endgueltig=True,
            details=(("res", res.id), ("abreise", neu.isoformat()))),
        SollTicket(
            schluessel=f"reinigung/abreise_vorziehen#{r}", abteilung="reinigung", aktion="auftrag",
            ergebnis=f"Abreise-Reinigung auf den {neu:%d.%m.} vorziehen", eltern=verkuerzen,
            details=(("an", reinigung["name"] if reinigung else ""), ("datum", neu.isoformat())),
            nachweis="erledigt"),
        SollTicket(
            schluessel=f"zentrale_planung/sperre#{r}", abteilung="zentrale_planung",
            aktion="sperre", ergebnis="Wohnung sperren, bis die Reparatur erledigt ist",
            eltern=verkuerzen,
            details=(("wohnung", w), ("von", neu.isoformat()), ("bis", bis.isoformat()))),
    ]
    if res.zahlstatus == "awaiting_charge":
        # Spec §27: noch nichts eingezogen -> Abbuchung stoppen statt erstatten.
        for s in zahlung.storno_tickets(v, k, res, r, zeit):
            out.append(replace(s, eltern=verkuerzen) if s.aktion == "abbuchung_stoppen" else s)
    else:
        out.append(SollTicket(
            schluessel=f"gaesteservice/erstattung/{res.id}#{r}", abteilung="gaesteservice",
            aktion="erstattung", ergebnis=f"Restnächte erstatten: {rest}", eltern=verkuerzen,
            betrag_eur=rest * float(nachtpreis) if nachtpreis else None,
            betrag_offen=not nachtpreis, nachweis="erledigt"))
        out.append(gast_info.ticket(v, res, "storno_bestaetigt", zeit + INFO_FRIST, welt=k.welt))
    return out


def tickets(v, k) -> list[SollTicket]:
    r = v.runde
    weg = v.wert("weg")
    if weg == "entschaedigen":
        res_id = _bezug(v, "gast_selbsthilfe")
        if res_id is None:
            return []
        auslage = _zahl(v.wert("auslage_eur"))
        out = [SollTicket(
            schluessel=f"gaesteservice/erstattung/{res_id}#{r}", abteilung="gaesteservice",
            aktion="erstattung", ergebnis="Auslage des Gastes prüfen und entscheiden",
            betrag_eur=auslage, betrag_offen=auslage is None, nachweis="erledigt")]
        if not _repariert(v):
            frist = v.stufe_seit + INFO_FRIST if v.stufe_seit else None
            out.append(gast_info.ticket(v, k.kalender.reservierung(res_id), "wir_klaeren", frist,
                                        welt=k.welt))
        return out
    if weg != "storno":
        return []
    res_id = _res_id(v)
    if res_id is None:
        return []
    res = k.kalender.reservierung(res_id)
    z = v.wert("storno_zustimmung", res.id)
    if _repariert(v):
        # Die Sperre endet mit der Reparatur, die Erstattung bleibt.
        if z != "ja":
            return []
        return [s for s in _kette_nach_zustimmung(v, k, res)
                if s.aktion in ("verkuerzen", "erstattung", "abbuchung_stoppen")]

    out = [SollTicket(
        schluessel=f"objektbetreuung/ueberbrueckung#{r}", abteilung="objektbetreuung",
        aktion="auftrag",
        ergebnis="Überbrückung für den Gast organisieren (Ersatzgerät, Hotel oder Teilerstattung "
                 "laut Katalog)",
        nachweis="erledigt")]
    if z is None:
        seit = v.seit.get(("weg", "")) or v.stufe_seit or v.eroeffnet_um
        angebot = _angebot_key(res.id, r)
        text = gast_info.text("storno_angebot", res.sprache,
                              wohnung=k.welt.wohnung(v.wohnung_ids[0]).name)
        out.append(SollTicket(
            schluessel=angebot, abteilung="gaestekommunikation", aktion="angebot",
            ergebnis="Dem Gast das Storno der Restnächte anbieten", frist=seit + ANGEBOT_FRIST,
            details=(("res", res.id), ("text", text))))
        if v.wert("frist_abgelaufen", angebot) == "ja":
            out.append(SollTicket(
                schluessel=f"gaestekommunikation/nachfassen_storno/{res.id}#{r}",
                abteilung="gaestekommunikation", aktion="auftrag",
                ergebnis="Gast anrufen und Antwort zum Storno-Angebot einholen",
                nachweis="storno_zustimmung"))
    elif z == "ja":
        out += _kette_nach_zustimmung(v, k, res)
    return out


def erledigt(v, k) -> set[str]:
    """Angebot (und Nachfassen), sobald der Gast geantwortet hat."""
    res_id = _bezug(v, "storno_zustimmung")
    if res_id is None or v.wert("storno_zustimmung", res_id) is None:
        return set()
    r = v.runde
    return {_angebot_key(res_id, r), f"gaestekommunikation/nachfassen_storno/{res_id}#{r}"}


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def folgevorgaenge(v, k) -> list[dict]:
    kette = v.kette
    if kette is None or not kette.gefaehrdet:
        return []
    meldungen = [Meldung("betrifft_res", kette.naechste_res or ""),
                 Meldung("anreise", kette.naechste_anreise.isoformat())]
    if kette.reparatur_fruehestens is not None:
        meldungen.append(Meldung("reparatur_fruehestens", kette.reparatur_fruehestens.isoformat()))
    return [{"fallart": "anreise_gefaehrdet", "symptom": v.symptom,
             "wohnung_ids": [v.wohnung_ids[0]], "meldungen": meldungen}]
