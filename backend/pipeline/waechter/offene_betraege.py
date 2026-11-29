"""W5 Offener Betrag (Spec §18, §27): ein Extra unbezahlt oder `paymentState` in `pending`,
`partially_paid`, und die Anreise ist in 24 Std. (oder der Gast ist da) oder eine
Verlängerung ist angefragt → Vorgang `zahlung`. Kanalseitige Einzüge (`awaiting_charge`)
zählen nicht."""
from __future__ import annotations

from datetime import datetime, timedelta

from pipeline.modell import Meldung
from pipeline.waechter import abreise_um, aktiv, als_json, anreise_um, signal

REGEL = "offene_betraege"
OFFEN_STATUS = frozenset({"pending", "partially_paid"})
EXTRA_BEZAHLT = frozenset({"paid", "bezahlt", "charged", "waived"})
VORLAUF = timedelta(hours=24)


def offen(r) -> tuple[float, list[str]]:
    """Offener Betrag und Gründe; `awaiting_charge` zieht der Kanal selbst ein."""
    betrag, gruende = 0.0, []
    for name, wert, status in getattr(r, "extras", ()) or ():
        if (status or "").lower() not in EXTRA_BEZAHLT:
            betrag += wert
            gruende.append(f"{name} {wert:g} € {status or 'offen'}")
    zahlstatus = getattr(r, "zahlstatus", "paid")
    if zahlstatus in OFFEN_STATUS:
        rest = max(0.0, getattr(r, "gesamt", 0.0) - getattr(r, "bezahlt", 0.0))
        if rest > 0:
            betrag += rest
            gruende.append(f"Buchung {zahlstatus}, offen {rest:g} €")
    return betrag, gruende


def pruefen(p, jetzt: datetime) -> list:
    if not aktiv(p):
        return []
    signale = []
    for r in sorted(p.kalender.reservierungen(), key=lambda r: r.id):
        if not r.aktiv or abreise_um(r) <= jetzt:
            continue
        betrag, gruende = offen(r)
        if betrag <= 0:
            continue
        verlaengerung = next((v for v in p.vorgaenge.values()
                              if v.fallart == "verlaengerung" and v.geschichte == r.id
                              and v.status != "erledigt"), None)
        if anreise_um(r) - VORLAUF <= jetzt:
            zeit, anlass = anreise_um(r) - VORLAUF, f"Anreise {anreise_um(r):%d.%m. %H:%M}"
        elif verlaengerung is not None:
            zeit, anlass = verlaengerung.eroeffnet_um, f"Verlängerung angefragt (V{verlaengerung.id})"
        else:
            continue
        daten = {"res": r.id, "betrag_eur": betrag, "gruende": gruende,
                 "zahlstatus": getattr(r, "zahlstatus", "")}
        signale.append(signal(
            REGEL, r.id, min(zeit, jetzt), fallart="zahlung",
            befund=f"{r.id}: offen {betrag:g} € ({'; '.join(gruende)}), {anlass}",
            wohnung=r.wohnung_id, res=r.id,
            meldungen=(Meldung("offener_betrag", als_json(daten), r.id),), daten=daten))
    return signale
