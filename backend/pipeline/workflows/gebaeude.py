"""Workflow „Haus-Störung“ (Spec §6, §3.3 Regeln 4–7; Task 17).

Der Haus-Vorgang ist Eltern, die betroffenen Wohnungs-Vorgänge sind Kinder (`ursache`).
Arbio fasst die Haustechnik nicht an: Die Hausverwaltung repariert, wir fragen nach,
eskalieren und informieren jeden Gast. Die Uhrzeit wirkt nur über `frist_abgelaufen` (R17).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from pipeline import kostentraeger
from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import gast_info

QUELLE = "Spec §6 Haus-Störung, §3.3 Regeln 4–7"
# `dauer_bis` ist die erwartete Dauer, die die Hausverwaltung nennt (V2); sie geht in die Gast-Info.
FAKTEN: set[str] = {"gebaeude_behoben", "umfang_bestaetigt", "proaktiv_geprueft", "defekt", "dauer_bis"}

HAUSVERWALTUNG = "objektbetreuung/hausverwaltung#"
NACHHAKEN = "objektbetreuung/nachhaken#"
LEITUNG = "objektbetreuung/leitung#"


# ---------- Hilfen ----------

def kinder(v, k) -> list:
    """Vorgänge, die an diesem Haus-Vorgang hängen."""
    return [o for o in k.vorgaenge.values() if o.ursache == v.id]


def _bezugstag(v) -> date:
    """„Heute“ (R17): der Tag, an dem der Umfang bestätigt wurde (sonst Eröffnung).
    Er springt nicht, wenn später weitere Meldungen kommen."""
    return (v.seit.get(("umfang_bestaetigt", "")) or v.eroeffnet_um).date()


def _info_frist(v) -> datetime:
    seit = v.seit.get(("umfang_bestaetigt", "")) or v.eroeffnet_um
    return seit + timedelta(minutes=15)


def _frist_abgelaufen(v, key: str) -> bool:
    return v.wert("frist_abgelaufen", key) == "ja"


def _gaeste_im_haus(v, k) -> list:
    """Reservierungen, die am Bezugstag im Haus wohnen und zu keinem Kind-Vorgang gehören."""
    tag = _bezugstag(v)
    belegt = {w for kind in kinder(v, k) for w in kind.wohnung_ids}
    out = []
    for wid in k.welt.im_haus(v.haus_id):
        if wid in belegt:
            continue
        res = k.kalender.reservierung_am(wid, tag)
        if res is not None:
            out.append(res)
    return out


# ---------- Soll ----------

def soll(v, k) -> list[SollTicket]:
    r = v.runde
    behoben = v.wert("gebaeude_behoben") == "ja"
    bestaetigt = v.wert("umfang_bestaetigt") == "ja"
    out: list[SollTicket] = []

    if not behoben:
        hv = f"{HAUSVERWALTUNG}{r}"
        nachhaken = f"{NACHHAKEN}{r}"
        out.append(SollTicket(
            schluessel=hv, abteilung="objektbetreuung", aktion="auftrag",
            ergebnis="Hausverwaltung kontaktieren, Plan und Dauer erfragen, hier eintragen",
            frist=v.eroeffnet_um + timedelta(minutes=15), nachweis="antwort"))
        if _frist_abgelaufen(v, hv):
            out.append(SollTicket(
                schluessel=nachhaken, abteilung="objektbetreuung", aktion="auftrag",
                ergebnis="Hausverwaltung erneut kontaktieren, Plan und Dauer erfragen, hier eintragen",
                frist=v.eroeffnet_um + timedelta(minutes=60), nachweis="antwort"))
        if _frist_abgelaufen(v, nachhaken):
            traeger = kostentraeger.traeger(v, k, "Notdienst")
            out.append(SollTicket(
                schluessel=f"{LEITUNG}{r}", abteilung="objektbetreuung", aktion="frage",
                ergebnis="Kein Plan nach 60 Minuten: über Geld oder Umzug entscheiden",
                nachweis="antwort", details=(("traeger", traeger),)))

    if bestaetigt:
        dauer = v.wert("dauer_bis") or "noch offen"
        code = "behoben" if behoben else "haus_stoerung"
        frist = _info_frist(v)
        for res in _gaeste_im_haus(v, k):
            stand = None if behoben else {"dauer": dauer}
            werte = {} if behoben else {"dauer": dauer}
            out.append(gast_info.ticket(v, res, code, frist, stand, welt=k.welt, **werte))
    elif not behoben and v.wert("proaktiv_geprueft") == "ja":
        frist = (v.seit.get(("proaktiv_geprueft", "")) or v.eroeffnet_um) + timedelta(minutes=15)
        for res in _gaeste_im_haus(v, k):
            out.append(gast_info.ticket(v, res, "proaktiv_heizung", frist, welt=k.welt))
    return out


# ---------- Erledigt, Meldungen, Folgen ----------

def erledigt(v, k) -> set[str]:
    r = v.runde
    fertig: set[str] = set()
    if v.wert("gebaeude_behoben") is not None:
        fertig |= {f"{HAUSVERWALTUNG}{r}", f"{NACHHAKEN}{r}"}
    for (fakt, bezug), wert in v.stand.items():
        if bezug and ((fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")):
            fertig.add(bezug)
    return fertig


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith((HAUSVERWALTUNG, NACHHAKEN)) and text:
        return [Meldung("antwort", text, schluessel)]
    if schluessel.startswith(LEITUNG):
        return [Meldung("antwort", text, schluessel)]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    """Ist das Haus behoben, ist es auch jede Wohnung, die daran hing (Rolle `system`)."""
    if v.wert("gebaeude_behoben") != "ja":
        return []
    out: list[tuple[int, Meldung]] = []
    for kind in kinder(v, k):
        if not kind.wohnung_ids:
            continue
        if kind.wert("defekt", kind.wohnung_ids[0]) == "ja":
            out.append((kind.id, Meldung("defekt", "nein", kind.wohnung_ids[0])))
    return out


def abgeschlossen(v, k) -> bool:
    return v.wert("gebaeude_behoben") == "ja"
