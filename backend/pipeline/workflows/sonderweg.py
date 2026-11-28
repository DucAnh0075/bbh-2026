"""Sonderweg: Überbrückung aus dem festen Katalog (Spec §5.2).

Kein eigener Workflow, sondern eine Ergänzung des Soll für den Storno-Weg. Der Kern ruft
`ergaenzen` nach dem Soll des Workflows. Die KI schlägt nur Namen aus `katalog.KATALOG` vor;
Unbekanntes wird verworfen. Der Vorschlag steht als Fakt `sonderweg` (JSON-Liste von Namen).
"""
from __future__ import annotations

import json

from pipeline import geheim
from pipeline.ki import AufzeichnungFehlt, KIFehler
from pipeline.katalog import KATALOG, KatalogAktion
from pipeline.modell import Meldung, SollTicket
from pipeline.protokoll import zahlenschutz

QUELLE = "Spec §5.2"


def _namen(v) -> list[str]:
    """Gültige Katalog-Namen aus dem Fakt `sonderweg` (ohne Doppelte, in Reihenfolge)."""
    roh = v.wert("sonderweg")
    try:
        liste = json.loads(roh) if roh else []
    except ValueError:
        return []
    if not isinstance(liste, list):
        return []
    out: list[str] = []
    for n in liste:
        if isinstance(n, str) and n in KATALOG and n not in out:
            out.append(n)
    return out


def _betrag(a: KatalogAktion, preise: dict) -> float | None:
    if not a.preis:
        return None
    teile = [preise.get(s) for s in a.preis.split("+")]
    if any(t is None for t in teile):
        return None
    return float(sum(teile))


def _tickets_fuer(namen: list[str], v, k) -> list[SollTicket]:
    r = v.runde
    out: list[SollTicket] = []
    for name in namen:
        a = KATALOG[name]
        key = f"{a.abteilung}/sonderweg/{name}#{r}"
        details: tuple[tuple[str, str], ...] = (("sonderweg", name),)
        if a.traeger:
            details += (("traeger", a.traeger),)
        betrag = _betrag(a, k.preise) if a.geld else None
        out.append(SollTicket(
            schluessel=key, abteilung=a.abteilung, aktion=a.aktion, ergebnis=a.ergebnis,
            betrag_eur=betrag, betrag_offen=a.geld and betrag is None, details=details,
            nachweis="erledigt"))
        if a.geld and a.aktion != "erstattung" and betrag is not None:
            out.append(SollTicket(
                schluessel=f"finanzen/obligo/{name}#{r}", abteilung="finanzen", aktion="buchung",
                ergebnis=f"Obligo für {name} buchen", eltern=key, betrag_eur=betrag,
                endgueltig=True,
                details=(("buchungsart", "obligo"),) + ((("traeger", a.traeger),) if a.traeger else ())))
    return out


def tickets(v, k) -> list[SollTicket]:
    """Tickets aus dem Fakt `sonderweg`; unbekannte Namen fehlen."""
    return _tickets_fuer(_namen(v), v, k)


def _kontext(v, k) -> dict:
    wohnung = ""
    if v.wohnung_ids and v.wohnung_ids[0] in k.welt.wohnungen:
        wohnung = k.welt.wohnung(v.wohnung_ids[0]).name
    kontext = {
        "symptom": v.symptom or "",
        "weg": v.wert("weg") or "",
        "fallart": v.fallart,
        "wohnung": wohnung,
        "katalog": {n: a.ergebnis for n, a in KATALOG.items()},
    }
    return _schuetzen(kontext)


def _schuetzen(wert):
    if isinstance(wert, str):
        return geheim.schutz(wert)
    if isinstance(wert, dict):
        return {a: _schuetzen(b) for a, b in wert.items()}
    return wert


def ergaenzen(p, v, k, soll: list[SollTicket]
              ) -> tuple[list[SollTicket], list[Meldung], list[tuple[str, str]]]:
    """Kern-Haken: `(soll_zusatz, meldungen, zeilen)`.

    Nur wenn das Soll `objektbetreuung/ueberbrueckung#<runde>` enthält. Steht der Fakt
    `sonderweg` schon, kommt die KI nicht noch einmal; das Soll-Zusatz folgt dem Fakt.
    Sonst fragt `p.ki.sonderweg(kontext)`: gültige Namen werden eine Meldung `sonderweg`
    (JSON-Liste), Zeilen `LAGE` (Begründungen) und je unbekanntem Namen `IGNORIERT`.
    Der Kern trägt die Meldungen ein und hängt `soll_zusatz` an das Soll; die Zusatz-Tickets
    für neue Namen stehen schon in diesem Durchlauf im Soll.
    """
    if f"objektbetreuung/ueberbrueckung#{v.runde}" not in {s.schluessel for s in soll}:
        return [], [], []
    if v.wert("sonderweg") is not None:
        return tickets(v, k), [], []
    ki = getattr(p, "ki", None)
    if ki is None:
        return [], [], []
    try:
        schritte = ki.sonderweg(_kontext(v, k))
    except (KIFehler, AufzeichnungFehlt):
        return [], [], []
    namen: list[str] = []
    gruende: list[str] = []
    zeilen: list[tuple[str, str]] = []
    for name, begruendung in schritte:
        if name in KATALOG:
            if name not in namen:
                namen.append(name)
                gruende.append(f"{name}: {begruendung}")
        else:
            zeilen.append(("IGNORIERT", zahlenschutz(f"Sonderweg: unbekannte Aktion {name}")))
    if not schritte:
        return [], [], []
    meldungen = [Meldung("sonderweg", json.dumps(namen))]
    if gruende:
        zeilen.insert(0, ("LAGE", zahlenschutz("Sonderweg: " + " · ".join(gruende))))
    return _tickets_fuer(namen, v, k), meldungen, zeilen
