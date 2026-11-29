"""Workflow „Doppelbuchung“ (Spec §18 W1, §24; A1).

Der Wächter W1 meldet das Paar als Fakt `doppelbuchung` (JSON mit `reservierungen`,
`bleibt`, `zieht_um`). Es zieht um, wer später angelegt wurde (A1: `reservationCreatedAt`,
bei Gleichstand die kürzere); das entscheidet dieser Workflow selbst aus dem Kalender.
Für den Umziehenden: Guide anhalten, dann `vorab_umzug`.

Anliegen „Gepäck vor der Anreise“ des bleibenden Gastes an diesem Vorgang (Spec §26):
Wohnung frei und Reinigung fertig → Ja, sonst „erst nach der Reinigung“.
"""
from __future__ import annotations

import json
from datetime import datetime

from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket
from pipeline.workflows import vorab_umzug

QUELLE = "Spec §18 W1, §24, §26; A1"
FAKTEN: set[str] = {"doppelbuchung", "reinigung_ende"} | vorab_umzug.FAKTEN
_FRUEH = datetime.min.replace(tzinfo=TZ)

GEPAECK = {
    "ja": {
        "de": "Ja, Sie können Ihr Gepäck am Anreisetag schon vor dem Check-in in {wohnung} "
              "abstellen. Die Wohnung ist gereinigt.",
        "en": "Yes, you can drop off your luggage at {wohnung} on your arrival day before "
              "check-in. The apartment has been cleaned.",
    },
    "spaeter": {
        "de": "Gepäck abstellen geht, sobald {wohnung} gereinigt ist. Wir melden uns dann.",
        "en": "You can drop off your luggage once {wohnung} has been cleaned. We will let "
              "you know.",
    },
}


# ---------- Paar ----------

def _daten(v) -> dict:
    """Inhalt des Fakts `doppelbuchung` (beliebiger Bezug; kein JSON → Wert als Buchung)."""
    daten: dict = {"reservierungen": []}
    for (fakt, bezug), wert in sorted(v.stand.items()):
        if fakt != "doppelbuchung" or not wert:
            continue
        try:
            roh = json.loads(wert)
        except ValueError:
            roh = {"reservierungen": [x for x in (bezug, wert) if x and x != "ja"]}
        if isinstance(roh, dict):
            for r in list(roh.get("reservierungen") or []) + [roh.get("bleibt"), roh.get("zieht_um")]:
                if r and r not in daten["reservierungen"]:
                    daten["reservierungen"].append(r)
    if v.geschichte and v.geschichte not in daten["reservierungen"]:
        daten["reservierungen"].append(v.geschichte)
    return daten


def paar(v, k) -> tuple[str | None, str | None]:
    """(bleibt, zieht_um) nach A1."""
    liste = []
    for r in _daten(v)["reservierungen"]:
        try:
            liste.append(k.kalender.reservierung(r))
        except KeyError:
            continue
    if len(liste) < 2:
        return (None, liste[0].id if liste else None)
    liste = sorted(liste, key=lambda r: (r.erstellt or _FRUEH, -(r.abreise - r.anreise).days,
                                         r.id))
    zieht_um, bleibt = liste[-1], liste[-2]
    return bleibt.id, zieht_um.id


def _konflikt(k, a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return False
    ra, rb = k.kalender.reservierung(a), k.kalender.reservierung(b)
    return (ra.aktiv and rb.aktiv and ra.wohnung_id == rb.wohnung_id
            and vorab_umzug.anreise_um(ra) < vorab_umzug.abreise_um(rb)
            and vorab_umzug.anreise_um(rb) < vorab_umzug.abreise_um(ra))


def _begonnen(v, res_id: str) -> bool:
    keys = vorab_umzug.schluessel(v, res_id)
    return any(keys[n] in v.tickets for n in ("umbuchung", "storno"))


def _laeuft(v, k) -> bool:
    bleibt, zieht = paar(v, k)
    return zieht is not None and (_konflikt(k, bleibt, zieht) or _begonnen(v, zieht))


# ---------- Gepäck ----------

def _gepaeck(v, k) -> list[SollTicket]:
    roh = v.wert("anliegen", "gepaeck")
    if not roh:
        return []
    try:
        anliegen = json.loads(roh)
    except ValueError:
        anliegen = {}
    bleibt, _ = paar(v, k)
    res_id = anliegen.get("res") or bleibt
    if res_id is None:
        return []
    res = k.kalender.reservierung(res_id)
    w = res.wohnung_id
    # Frei: am Anreisetag zieht niemand anderes aus oder ist noch drin.
    frei = not any(r.aktiv and r.id != res.id and r.wohnung_id == w
                   and r.anreise < res.anreise <= r.abreise
                   for r in k.kalender.reservierungen())
    sauber = bool(v.wert("reinigung_ende", w))
    code = "ja" if frei and sauber else "spaeter"
    texte = GEPAECK[code]
    nachricht = (texte["de"] if res.sprache == "de" else texte["en"]).format(
        wohnung=k.welt.wohnung(w).name)
    out = [SollTicket(
        schluessel=f"gaestekommunikation/info/{res_id}/gepaeck_{code}#{v.runde}",
        abteilung="gaestekommunikation", aktion="nachricht",
        ergebnis=f"Gast zum Gepäck antworten: {code}", endgueltig=True,
        details=(("res", res_id), ("text", nachricht)))]
    return out


# ---------- Schnittstelle (R47) ----------

def soll(v, k) -> list[SollTicket]:
    bleibt, zieht = paar(v, k)
    out: list[SollTicket] = []
    if _laeuft(v, k):
        grund = f"Doppelbuchung mit {bleibt}" if bleibt else "Doppelbuchung"
        v.karte = vorab_umzug.karte(v, k, zieht)
        v.weg = v.karte[0] if v.karte else None
        out += vorab_umzug.tickets(v, k, zieht, grund)
    return out + _gepaeck(v, k)


def erledigt(v, k) -> set[str]:
    _, zieht = paar(v, k)
    return vorab_umzug.erledigt(v, k, zieht) if zieht else set()


def meldet(v, schluessel: str, text: str) -> list[Meldung]:
    return vorab_umzug.meldet(v, schluessel, text)


def folgen(v, k) -> list[tuple[int, Meldung]]:
    _, zieht = paar(v, k)
    return vorab_umzug.folgen(v, k, zieht) if zieht else []


def abgeschlossen(v, k) -> bool:
    _, zieht = paar(v, k)
    if zieht is None:
        return False
    if not _laeuft(v, k):
        return True                  # Konflikt hat sich anders aufgelöst (Storno, Umbuchung)
    return vorab_umzug.fertig(v, k, zieht)
