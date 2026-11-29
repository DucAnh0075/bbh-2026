"""Vorab-Umzug: wiederverwendbarer Baustein für einen noch nicht angereisten Gast (Spec §24).

Benutzt von Doppelbuchung (T31), Verlängerung (T32), Befall/Anreise gefährdet (T35, T39):
- Ausweich für die ganze Buchung (Zeiten) mit den Bedürfnissen der Buchung (Personen, Baby,
  Haustier); Pluspunkt, wenn ein gewünschter Artikel dort schon steht.
- Automatik (Guide) für die Buchung aussetzen, Hold auf den Ausweich, Angebot mit
  Frist = min(eröffnet + 24 Std., Anreise − 48 Std. − 2 Std., Guide-Termin − 1 Std.) (R55).
- Ja: Umbuchung, Codes umziehen, Abreise-Reinigung umziehen (streichen + anlegen),
  neuer Guide für den neuen Ort, Bezugsbereitschaft am neuen Ort.
- Nein: Storno mit voller Erstattung (Freigabe). Schweigen: Nachfassen per Telefon.

Workflows lesen keine Uhr (R17): Zeiten kommen aus dem Vorgang, der Buchung und dem Tagebuch.
Schlüssel tragen die Buchung, damit ein Vorgang mehrere Buchungen umziehen kann (T32).
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from pipeline.automatik import GUIDE_UHRZEIT, GUIDE_VORLAUF
from pipeline.einstellungen import TZ
from pipeline.modell import Meldung, SollTicket, Weg

QUELLE = "Spec §24"
FAKTEN: set[str] = {"umzug_zustimmung", "umgezogen", "bezugsfertig", "frist_abgelaufen",
                    "erledigt", "antwort"}
ANGEBOT_FRIST = timedelta(hours=24)
VOR_ANREISE = timedelta(hours=48) + timedelta(hours=2)
VOR_GUIDE = timedelta(hours=1)
BEZUG_VORLAUF = timedelta(hours=2)
# Annahme (keine Daten im Paket): die Plattform belastet bei Storno unter 48 Std. den Buchungswert.
PLATTFORM_STRAFE_ANTEIL = 1.0
STRAFE_ZEILE = "Plattform-Strafe bei Storno unter 48 Std."

TEXTE = {
    "angebot": {
        "de": "Leider ist {wohnung} für Ihren Aufenthalt doppelt belegt. Wir können Ihnen "
              "{ausweich} für denselben Zeitraum anbieten. Sind Sie einverstanden? "
              "Bitte antworten Sie mit Ja oder Nein.",
        "en": "Unfortunately {wohnung} is double-booked for your stay. We can offer you "
              "{ausweich} for the same dates. Do you agree? Please reply yes or no.",
    },
    "umgezogen": {
        "de": "Danke! Ihre Buchung ist jetzt in {ausweich}. Hier Ihre neuen Anreise-Infos:",
        "en": "Thank you! Your booking is now at {ausweich}. Here is your new arrival info:",
    },
    "storno": {
        "de": "Schade, dass der Umzug nicht passt. Wir stornieren Ihre Buchung kostenlos und "
              "erstatten den vollen Betrag.",
        "en": "We are sorry the move does not suit you. We are cancelling your booking free "
              "of charge and refunding the full amount.",
    },
}


def text(code: str, sprache: str, /, **werte) -> str:
    eintrag = TEXTE[code]
    return (eintrag["de"] if sprache == "de" else eintrag["en"]).format(**werte)


# ---------- Schlüssel ----------

def _k(v, art: str, res_id: str, abteilung: str) -> str:
    return f"{abteilung}/{art}/{res_id}#{v.runde}"


def schluessel(v, res_id: str) -> dict[str, str]:
    return {
        "aussetzen": _k(v, "aussetzen", res_id, "automatik"),
        "hold": _k(v, "hold", res_id, "zentrale_planung"),
        "angebot": _k(v, "umzug_angebot", res_id, "gaestekommunikation"),
        "nachfassen": _k(v, "nachfassen_umzug", res_id, "gaestekommunikation"),
        "frage": _k(v, "vorab_loesung", res_id, "zentrale_planung"),
        "umbuchung": _k(v, "umbuchung", res_id, "zentrale_planung"),
        "codes": _k(v, "code_umziehen", res_id, "zentrale_planung"),
        "streichen": _k(v, "streichen", res_id, "reinigung"),
        "anlegen": _k(v, "anlegen", res_id, "reinigung"),
        "bezug": _k(v, "bezugscheck", res_id, "reinigung"),
        "guide": _k(v, "guide", res_id, "gaestekommunikation"),
        "storno": _k(v, "storno", res_id, "zentrale_planung"),
        "erstattung": _k(v, "erstattung", res_id, "gaesteservice"),
        "info_storno": f"gaestekommunikation/info/{res_id}/storno_umzug#{v.runde}",
    }


# ---------- Hilfen ----------

def _status(v, key: str) -> str | None:
    t = v.tickets.get(key)
    return t.status if t is not None else None


def _umgebucht(v, res_id: str) -> bool:
    return _status(v, schluessel(v, res_id)["umbuchung"]) in ("ausgefuehrt", "erledigt")


def _zeitpunkt(tag, uhr: str, standard: str) -> datetime:
    try:
        u = time.fromisoformat(uhr) if uhr else time.fromisoformat(standard)
    except ValueError:
        u = time.fromisoformat(standard)
    return datetime.combine(tag, u, tzinfo=TZ)


def anreise_um(res) -> datetime:
    return _zeitpunkt(res.anreise, res.anreise_zeit, "15:00")


def abreise_um(res) -> datetime:
    return _zeitpunkt(res.abreise, res.abreise_zeit, "11:00")


def guide_termin(res) -> datetime:
    """Termin der Automatik (wie `Automatik.termin`), ohne die Uhr zu lesen."""
    return datetime.combine(res.anreise - GUIDE_VORLAUF, GUIDE_UHRZEIT, tzinfo=TZ)


def frist(v, res) -> datetime:
    """min(eröffnet + 24 Std., Anreise − 48 Std. − 2 Std., Guide-Termin − 1 Std.); R55:
    `eroeffnet_um` ist der Zeitpunkt der Entdeckung."""
    return min(v.eroeffnet_um + ANGEBOT_FRIST, anreise_um(res) - VOR_ANREISE,
               guide_termin(res) - VOR_GUIDE)


def herkunft(v, k, res_id: str) -> str:
    """Wohnung, aus der die Buchung auszieht (nach der Umbuchung steht sie im Beleg)."""
    t = v.tickets.get(schluessel(v, res_id)["umbuchung"])
    if t is not None and t.status in ("ausgefuehrt", "erledigt") and t.beleg:
        return t.beleg
    return k.kalender.reservierung(res_id).wohnung_id


def _passt(k, wohnung_id: str, res) -> bool:
    w = k.welt.wohnung(wohnung_id)
    return (w.plaetze >= res.erwachsene + res.kinder
            and (res.babys == 0 or w.babys_max >= res.babys)
            and (res.haustiere == 0 or w.haustiere_max >= res.haustiere))


def _kandidaten(k, eigene: str) -> list[tuple[int, str]]:
    w = k.welt.wohnung(eigene)
    liste: list[tuple[int, str]] = []
    for stufe, ids in enumerate((k.welt.im_haus(w.haus), k.welt.in_anlage(w.anlage),
                                 k.welt.in_stadt(w.stadt))):
        for kandidat in ids:
            if kandidat != eigene and all(kandidat != x for _, x in liste):
                liste.append((stufe, kandidat))
    return liste


def ausweich(v, k, res_id: str, wunsch: str | None = None) -> str | None:
    """Ausweich für die ganze Buchung. Stabil: nach der Umbuchung das Ziel, mit Hold der
    gehaltene Ausweich (solange er frei bleibt und passt)."""
    keys = schluessel(v, res_id)
    res = k.kalender.reservierung(res_id)
    if _umgebucht(v, res_id):
        return v.tickets[keys["umbuchung"]].soll.detail("nach")
    eigene = herkunft(v, k, res_id)

    def frei(w: str) -> bool:
        return (_passt(k, w, res)
                and k.kalender.frei(w, res.anreise, res.abreise, ausser_vorgang=v.id))

    hold = v.tickets.get(keys["hold"])
    if hold is not None and hold.status != "zurueckgezogen" and frei(hold.soll.detail("wohnung")):
        return hold.soll.detail("wohnung")
    gegenstand = (wunsch or "").strip().lower()
    treffer = []
    for i, (stufe, w) in enumerate(_kandidaten(k, eigene)):
        if not frei(w):
            continue
        hat = bool(gegenstand) and any(a.strip().lower() == gegenstand
                                       for a in k.welt.wohnung(w).ausstattung)
        extra = k.welt.wohnung(w).plaetze - (res.erwachsene + res.kinder)
        treffer.append(((stufe, not hat, extra, i), w))
    return min(treffer)[1] if treffer else None


def zustimmung(v, res_id: str, nach: str | None) -> str | None:
    """`umzug_zustimmung` mit Bezug Buchung, Ausweich oder leer (Standard-Bezug ohne Ausweich)."""
    for bezug in (res_id, nach or "", ""):
        wert = v.wert("umzug_zustimmung", bezug)
        if wert is not None:
            return wert
    return None


def _zustimmung_seit(v, res_id: str, nach: str | None) -> datetime:
    for bezug in (res_id, nach or "", ""):
        if ("umzug_zustimmung", bezug) in v.seit:
            return v.seit[("umzug_zustimmung", bezug)]
    return v.eroeffnet_um


def _abreise_job(v, k, res_id: str, wohnung: str) -> str | None:
    """Abreise-Reinigung der Buchung in der alten Wohnung (nach dem Streichen aus dem Ticket)."""
    t = v.tickets.get(schluessel(v, res_id)["streichen"])
    if t is not None and t.status != "zurueckgezogen":
        return t.soll.detail("job")
    plan = k.reinigungsplan
    if plan is None:
        return None
    jobs = [j for j in plan.alle() if j["res"] == res_id and j["wohnung"] == wohnung
            and j["status"] != "gestrichen" and plan.ist_abreise(j)]
    return max(jobs, key=lambda j: j["geplant"] or datetime.min.replace(tzinfo=TZ))["id"] if jobs else None


def _erstattung_betrag(res) -> float:
    return float(res.bezahlt or res.gesamt or 0.0)


# ---------- Kostenkarte ----------

def karte(v, k, res_id: str) -> list[Weg]:
    """Umzug (Upgrade-Kosten) und Storno (volle Erstattung, Plattform-Strafe bei Storno
    unter 48 Std.); der gewählte Weg zuerst."""
    res = k.kalender.reservierung(res_id)
    nach = ausweich(v, k, res_id)
    naechte = (res.abreise - res.anreise).days
    upgrade = 0.0
    if nach is not None:
        neu = k.welt.nachtpreis(nach)
        if neu is not None and res.nachtpreis is not None:
            upgrade = max(0.0, (float(neu) - float(res.nachtpreis)) * naechte)
    strafe = round(float(res.gesamt or 0.0) * PLATTFORM_STRAFE_ANTEIL, 2)
    umzug = Weg("umzug", f"Ausweich {k.welt.wohnung(nach).name}" if nach else "kein Ausweich frei",
                "zentrale_planung", "zentrale_planung", kosten=(("Upgrade-Kosten", upgrade),),
                kosten_traeger=(("Upgrade-Kosten", "arbio"),))
    storno = Weg("storno", "Gast lehnt den Umzug ab" if zustimmung(v, res_id, nach) == "nein"
                 else "möglich", "gaesteservice", "gaesteservice",
                 kosten=(("Volle Erstattung", _erstattung_betrag(res)), (STRAFE_ZEILE, strafe)),
                 kosten_traeger=(("Volle Erstattung", "arbio"), (STRAFE_ZEILE, "arbio")))
    wege = [umzug, storno] if nach is not None else [storno]
    if zustimmung(v, res_id, nach) == "nein" or nach is None:
        wege = [storno] + ([umzug] if nach is not None else [])
    return wege


# ---------- Soll ----------

def tickets(v, k, res_id: str, grund: str, wunsch: str | None = None) -> list[SollTicket]:
    keys = schluessel(v, res_id)
    res = k.kalender.reservierung(res_id)
    nach = ausweich(v, k, res_id, wunsch)
    ja = zustimmung(v, res_id, nach)
    alt = herkunft(v, k, res_id)
    out: list[SollTicket] = [SollTicket(
        schluessel=keys["aussetzen"], abteilung="automatik", aktion="automatik_aussetzen",
        ergebnis=f"Guide für {res_id} anhalten ({grund})", frist=guide_termin(res),
        endgueltig=True, details=(("res", res_id),))]

    if ja == "nein":
        out += [
            SollTicket(schluessel=keys["storno"], abteilung="zentrale_planung", aktion="auftrag",
                       ergebnis=f"Buchung {res_id} stornieren: Gast lehnt den Umzug ab "
                                f"({grund}), volle Erstattung", details=(("res", res_id),),
                       nachweis="erledigt"),
            SollTicket(schluessel=keys["erstattung"], abteilung="gaesteservice",
                       aktion="erstattung", ergebnis="Volle Erstattung der stornierten Buchung",
                       betrag_eur=_erstattung_betrag(res), details=(("res", res_id),),
                       nachweis="erledigt"),
            SollTicket(schluessel=keys["info_storno"], abteilung="gaestekommunikation",
                       aktion="nachricht", ergebnis="Gast informieren: Storno mit voller Erstattung",
                       endgueltig=True,
                       details=(("res", res_id), ("text", text("storno", res.sprache)))),
        ]
        return out

    if nach is None:
        out.append(SollTicket(
            schluessel=keys["frage"], abteilung="zentrale_planung", aktion="frage",
            ergebnis=f"Kein gleichwertiger Ausweich für {res_id} ({grund}): Lösung festlegen",
            frist=frist(v, res), nachweis="antwort"))
        return out

    name = k.welt.wohnung(nach).name
    out.append(SollTicket(
        schluessel=keys["hold"], abteilung="zentrale_planung", aktion="hold",
        ergebnis=f"{name} für den Umzug von {res_id} blockieren",
        details=(("wohnung", nach), ("von", res.anreise.isoformat()),
                 ("bis", res.abreise.isoformat())), nachweis="umbuchung"))

    if ja is None:
        angebot = keys["angebot"]
        out.append(SollTicket(
            schluessel=angebot, abteilung="gaestekommunikation", aktion="angebot",
            ergebnis=f"Dem Gast den Umzug nach {name} anbieten", frist=frist(v, res),
            endgueltig=True,
            details=(("res", res_id), ("text", text("angebot", res.sprache,
                                                     wohnung=k.welt.wohnung(alt).name,
                                                     ausweich=name)))))
        if v.wert("frist_abgelaufen", angebot) == "ja" or keys["nachfassen"] in v.tickets:
            out.append(SollTicket(
                schluessel=keys["nachfassen"], abteilung="gaestekommunikation", aktion="auftrag",
                ergebnis="Gast anrufen und Antwort zum Umzug einholen",
                details=(("res", res_id),), nachweis="umzug_zustimmung"))
        return out

    # Ja: umbuchen, Codes und Reinigung folgen, neuer Guide, Bezugsbereitschaft.
    seit = _zustimmung_seit(v, res_id, nach)
    umbuchung = keys["umbuchung"]
    out.append(SollTicket(
        schluessel=umbuchung, abteilung="zentrale_planung", aktion="umbuchung",
        ergebnis=f"Buchung {res_id} nach {name} umbuchen", endgueltig=True,
        details=(("res", res_id), ("nach", nach))))
    if k.zugangscodes is not None and k.zugangscodes.fuer(res_id):
        out.append(SollTicket(
            schluessel=keys["codes"], abteilung="zentrale_planung", aktion="code_umziehen",
            ergebnis=f"Zugangscodes von {res_id} auf {name} umziehen", eltern=umbuchung,
            endgueltig=True, details=(("res", res_id), ("nach", nach))))
    reinigung = k.welt.reinigung(k.welt.wohnung(nach).stadt)
    job = _abreise_job(v, k, res_id, alt)
    if job is not None:
        out.append(SollTicket(
            schluessel=keys["streichen"], abteilung="reinigung", aktion="reinigung_streichen",
            ergebnis=f"Abreise-Reinigung von {res_id} in {k.welt.wohnung(alt).name} streichen",
            eltern=umbuchung, endgueltig=True, details=(("job", job), ("res", res_id))))
    out.append(SollTicket(
        schluessel=keys["anlegen"], abteilung="reinigung", aktion="reinigung_anlegen",
        ergebnis=f"Abreise-Reinigung von {res_id} in {name} anlegen", eltern=umbuchung,
        endgueltig=True,
        details=(("wohnung", nach), ("zeit", abreise_um(res).isoformat()), ("res", res_id),
                 ("wer", reinigung["name"] if reinigung else ""))))
    out.append(SollTicket(
        schluessel=keys["bezug"], abteilung="reinigung", aktion="auftrag",
        ergebnis=f"{name} vor der Anreise bezugsfertig machen und bestätigen",
        frist=max(seit, anreise_um(res) - BEZUG_VORLAUF),
        details=(("an", reinigung["name"] if reinigung else ""), ("wohnung", nach)),
        nachweis="bezugsfertig"))
    if _umgebucht(v, res_id):
        # Erst nach der Umbuchung: der Guide nennt dann die neue Wohnung (Codes als Platzhalter).
        guide = ""
        if k.automatik is not None and k.tresor is not None:
            guide = "\n" + k.automatik.guide(res_id, k.tresor)
        out.append(SollTicket(
            schluessel=keys["guide"], abteilung="gaestekommunikation", aktion="nachricht",
            ergebnis=f"Gast den Guide für {name} schicken", endgueltig=True,
            details=(("res", res_id),
                     ("text", text("umgezogen", res.sprache, ausweich=name) + guide))))
    return out


# ---------- Erledigt, Meldungen, Folgen ----------

def erledigt(v, k, res_id: str) -> set[str]:
    keys = schluessel(v, res_id)
    fertig: set[str] = set()
    nach = None
    t = v.tickets.get(keys["hold"])
    if t is not None:
        nach = t.soll.detail("wohnung")
    if zustimmung(v, res_id, nach) is not None:
        fertig |= {keys["angebot"], keys["nachfassen"]}
    if _status(v, keys["umbuchung"]) == "erledigt":
        fertig.add(keys["hold"])
    if nach and v.wert("bezugsfertig", nach) == "ja":
        fertig.add(keys["bezug"])
    for (fakt, bezug), wert in v.stand.items():
        if bezug in keys.values() and ((fakt == "antwort" and wert)
                                       or (fakt == "erledigt" and wert == "ja")):
            fertig.add(bezug)
    return fertig


def meldet(v, schluessel_: str, text_: str) -> list[Meldung]:
    t = v.tickets.get(schluessel_)
    if t is None:
        return []
    if "/bezugscheck/" in schluessel_:
        return [Meldung("bezugsfertig", "ja", t.soll.detail("wohnung"))]
    if t.soll.aktion == "frage":
        return [Meldung("antwort", text_, schluessel_)]
    return []


def folgen(v, k, res_id: str) -> list[tuple[int, Meldung]]:
    """Nach der Umbuchung: `umgezogen=ja` (rechnet den Vorgang neu, damit der Guide die neue
    Wohnung nennt)."""
    if _umgebucht(v, res_id) and v.wert("umgezogen", res_id) is None:
        return [(v.id, Meldung("umgezogen", "ja", res_id))]
    return []


def fertig(v, k, res_id: str) -> bool:
    """Entschieden und umgesetzt: umgezogen und bezugsfertig, oder storniert und erstattet."""
    keys = schluessel(v, res_id)
    nach = v.tickets[keys["hold"]].soll.detail("wohnung") if keys["hold"] in v.tickets else None
    ja = zustimmung(v, res_id, nach)
    if ja == "ja":
        return _umgebucht(v, res_id) and bool(nach) and v.wert("bezugsfertig", nach) == "ja"
    if ja == "nein":
        return all(_status(v, keys[n]) == "erledigt" for n in ("storno", "erstattung"))
    return bool(v.wert("antwort", keys["frage"]))
