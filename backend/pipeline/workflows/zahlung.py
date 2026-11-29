"""Workflow „Zahlung“ (Spec §27): Zahlungslink, Erinnerung, Abbuchung stoppen statt erstatten.

Das Soll hängt nur vom Stand ab (R17): Die Uhr wirkt allein über `frist_abgelaufen` am Ticket
`finanzen/zahlungseingang/<res>#r`. Der Zugang des Gastes wird nie gesperrt (Annahme A9):
dieses Modul legt keine Sperre und keinen Code-Eingriff an.

Andere Workflows (z. B. `wunsch`) nutzen `link_ticket` und `storno_tickets`.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import gast_info

QUELLE = "Spec §27"
FAKTEN: set[str] = {"offener_betrag", "bezahlt", "storno_zustimmung", "antwort", "erledigt"}

INFO_FRIST = timedelta(minutes=30)
ERINNERUNG_NACH = timedelta(hours=24)
ERINNERUNG_VOR_ANREISE = timedelta(hours=2)

# Texte der Gast-Nachrichten; `gast_info` kennt sie danach wie seine eigenen (Stufe 4 und Vorlage).
gast_info.VORLAGEN.update({
    "zahlung_erinnerung": {
        "de": "Zur Erinnerung: Für Ihre Buchung in {wohnung} ist noch ein Betrag von {betrag} EUR "
              "offen. Den Zahlungslink haben wir Ihnen bereits geschickt. Ihr Zugang bleibt davon "
              "unberührt.",
        "en": "A friendly reminder: an amount of {betrag} EUR is still open for your booking in "
              "{wohnung}. We have already sent you the payment link. Your access is not affected.",
    },
    "abbuchung_gestoppt": {
        "de": "Wir haben Ihre Buchung storniert. Der Betrag wird nicht mehr abgebucht.",
        "en": "We have cancelled your booking. The amount will no longer be charged.",
    },
})


def _betrag_text(betrag: float) -> str:
    return f"{betrag:g}"


def anreise_zeit(res) -> datetime:
    """Beginn des Aufenthalts als Zeitpunkt (Anreisetag + `anreise_zeit`)."""
    return datetime.combine(res.anreise, time.fromisoformat(res.anreise_zeit or "15:00"), tzinfo=TZ)


def link_key(res_id: str, zusatz: str = "", runde: int = 1) -> str:
    return f"gaestekommunikation/zahlungslink/{res_id}{'/' + zusatz if zusatz else ''}#{runde}"


def link_ticket(res, betrag: float, grund: str, frist: datetime | None, *, zusatz: str = "",
                runde: int = 1, eltern: str | None = None) -> SollTicket:
    """Zahlungslink an den Gast (V10: `res`, `betrag`; Gegenzug „Link ungültig“, endgültig).
    Der Betrag steht nur in den Details, damit kein Obligo im Finanzbuch entsteht."""
    return SollTicket(
        schluessel=link_key(res.id, zusatz, runde), abteilung="gaestekommunikation",
        aktion="zahlungslink", ergebnis=f"Zahlungslink senden: {grund}", frist=frist,
        eltern=eltern, endgueltig=True,
        details=(("res", res.id), ("betrag", _betrag_text(betrag)), ("grund", grund)))


def storno_tickets(v, k, res, runde: int, seit: datetime) -> list[SollTicket]:
    """Storno einer Buchung: noch nichts eingezogen (`awaiting_charge`) → Abbuchung stoppen
    statt erstatten; schon Geld da → Erstattung (Freigabe durch den Lead); sonst nur Nachricht."""
    frist = seit + INFO_FRIST
    ki = getattr(k, "ki", None)
    if res.zahlstatus == "awaiting_charge":
        stopp = f"finanzen/abbuchung_stoppen/{res.id}#{runde}"
        return [
            SollTicket(schluessel=stopp, abteilung="finanzen", aktion="abbuchung_stoppen",
                       ergebnis="Abbuchung stoppen: der Betrag wurde noch nicht eingezogen",
                       frist=frist, endgueltig=True, details=(("res", res.id),)),
            gast_info.ticket(v, res, "abbuchung_gestoppt", frist, welt=k.welt, ki=ki),
        ]
    if res.bezahlt > 0:
        erstattung = f"gaesteservice/erstattung/{res.id}#{runde}"
        return [
            SollTicket(schluessel=erstattung, abteilung="gaesteservice", aktion="erstattung",
                       ergebnis="Bereits gezahlten Betrag erstatten", frist=frist,
                       betrag_eur=float(res.bezahlt), nachweis="erledigt"),
            gast_info.ticket(v, res, "storno_bestaetigt", frist, welt=k.welt, ki=ki),
        ]
    return [gast_info.ticket(v, res, "abbuchung_gestoppt", frist, welt=k.welt, ki=ki)]


# ---------- Workflow-Schnittstelle (R47) ----------

def _res_id(v) -> str | None:
    if v.geschichte:
        return v.geschichte
    for (fakt, bezug), _ in v.stand.items():
        if fakt in ("offener_betrag", "storno_zustimmung", "bezahlt") and bezug.startswith("rsv-"):
            return bezug
    d = v.dringlichkeit
    return d.reservierung_id if d is not None else None


def _res(v, k):
    rid = _res_id(v)
    if rid is None:
        return None
    try:
        return k.kalender.reservierung(rid)
    except KeyError:
        return None


def _wert(v, fakt: str, res_id: str) -> str | None:
    return v.wert(fakt, res_id) or v.wert(fakt, "")


def _zahl(text: str | None) -> float | None:
    try:
        return float(str(text).replace(",", ".")) if text not in (None, "") else None
    except ValueError:
        return None


def offener_betrag(v, res) -> float:
    """Gemeldeter Betrag, sonst offene Extras der Buchung, sonst Rest bei Teilzahlung."""
    gemeldet = _zahl(_wert(v, "offener_betrag", res.id))
    if gemeldet is not None:
        return gemeldet
    extras = sum(betrag for _, betrag, status in res.extras if status == "unpaid")
    if extras > 0:
        return float(extras)
    if res.zahlstatus == "partially_paid":
        return max(float(res.gesamt) - float(res.bezahlt), 0.0)
    return 0.0


def _seit(v, res) -> datetime:
    return (v.seit.get(("offener_betrag", res.id)) or v.seit.get(("offener_betrag", ""))
            or v.eroeffnet_um)


def eingang_key(res_id: str, runde: int) -> str:
    return f"finanzen/zahlungseingang/{res_id}#{runde}"


def erinnerung_zeit(res, seit: datetime) -> datetime:
    """Nach 24 Std. oder 2 Std. vor der Anreise, was früher kommt (Spec §27)."""
    zeiten = [seit + ERINNERUNG_NACH]
    vor = anreise_zeit(res) - ERINNERUNG_VOR_ANREISE
    if vor > seit:
        zeiten.append(vor)
    return min(zeiten)


def soll(v, k) -> list[SollTicket]:
    res = _res(v, k)
    if res is None:
        return []
    r = v.runde
    seit = _seit(v, res)
    if _wert(v, "storno_zustimmung", res.id) == "ja":
        return storno_tickets(v, k, res, r, v.seit.get(("storno_zustimmung", res.id)) or seit)
    betrag = offener_betrag(v, res)
    if betrag <= 0:
        return []
    link = link_ticket(res, betrag, "offener Betrag der Buchung", seit + INFO_FRIST, runde=r)
    eingang = SollTicket(
        schluessel=eingang_key(res.id, r), abteilung="finanzen", aktion="frage",
        ergebnis="Zahlungseingang prüfen und den Eingang melden", frist=erinnerung_zeit(res, seit),
        eltern=link.schluessel, nachweis="bezahlt")
    basis = [link, eingang]
    if _wert(v, "bezahlt", res.id) == "ja":
        return [s for s in basis if s.schluessel in v.tickets]   # nach Zahlung nichts Neues
    out = list(basis)
    if v.wert("frist_abgelaufen", eingang.schluessel) == "ja":
        out.append(gast_info.ticket(
            v, res, "zahlung_erinnerung", None, welt=k.welt, ki=getattr(k, "ki", None),
            betrag=_betrag_text(betrag)))
    return out


def erledigt(v, k) -> set[str]:
    fertig = {bezug for (fakt, bezug), wert in v.stand.items()
              if (fakt == "antwort" and wert) or (fakt == "erledigt" and wert == "ja")}
    res = _res(v, k)
    if res is not None and _wert(v, "bezahlt", res.id) == "ja":
        fertig.add(eingang_key(res.id, v.runde))
    return {s for s in fertig if s}


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    if schluessel.startswith("finanzen/zahlungseingang/"):
        return [Meldung("bezahlt", "ja", schluessel.split("/")[2].split("#")[0])]
    return []


def folgen(v, k) -> list[tuple[int, Meldung]]:
    return []


def abgeschlossen(v, k) -> bool:
    res = _res(v, k)
    if res is None:
        return False
    return (_wert(v, "bezahlt", res.id) == "ja"
            or _wert(v, "storno_zustimmung", res.id) == "ja")
