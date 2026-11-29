"""Dringlichkeit und Ausweich-Prüfung (Spec §4, §4.1, §17.2; R9, R24, R34).

Zwei Dringlichkeiten je Vorgang: `gast` (hoch, solange eine Grundfunktion fehlt
und der Gast da ist) und `reparatur` (erste passende Zeile der Tabelle in §4).
Alles harte Daten, deshalb Regeln und nicht Gemini.
"""
from datetime import date, datetime, time, timedelta

from pipeline import regeln
from pipeline.einstellungen import TZ
from pipeline.modell import (
    GEFAHR_SYMPTOME as _GEFAHR_SYMPTOME,
    GRUNDFUNKTION as _GRUNDFUNKTION,
    Dringlichkeit,
    Reservierung,
    Vorgang,
)

STUFEN = ("dringend", "hoch", "mittel", "niedrig")

# R24: Heimat der Regel-Konstanten ist modell.py, hier nur Aliase.
GRUNDFUNKTION = _GRUNDFUNKTION
GEFAHR_SYMPTOME = _GEFAHR_SYMPTOME


def strenger(a: str, b: str) -> str:
    """Die strengere von zwei Stufen."""
    return a if STUFEN.index(a) <= STUFEN.index(b) else b


def ist_nacht(zeit: datetime) -> bool:
    """22:00 bis 07:00."""
    return zeit.hour >= 22 or zeit.hour < 7


def zuschlag_faellig(stufe: str, seit: datetime) -> bool:
    """Dringend und am Wochenende oder nachts."""
    return stufe == "dringend" and (seit.weekday() >= 5 or ist_nacht(seit))


def _zeitpunkt(tag: date, uhrzeit: str) -> datetime:
    return datetime.combine(tag, time.fromisoformat(uhrzeit), tzinfo=TZ)


def _kandidaten(welt, eigene: str) -> list[str]:
    w = welt.wohnung(eigene)
    liste: list[str] = []
    for kandidat in [*welt.im_haus(w.haus), *welt.in_anlage(w.anlage), *welt.in_stadt(w.stadt)]:
        if kandidat != eigene and kandidat not in liste:
            liste.append(kandidat)
    return liste


def _zeit_hindernis(kalender, wohnung_id: str, res: Reservierung, jetzt: datetime) -> str | None:
    """R34: frei ab `jetzt` bis `res.abreise + abreise_zeit`. Ergänzt die Tagesprüfung
    um den Wechseltag: wer jetzt noch drin ist, und wer am Abreisetag vor unserer
    Abreisezeit einzieht."""
    da = kalender.anwesend(wohnung_id, jetzt)
    if da is not None and da.id != res.id:
        return f"belegt bis {da.abreise:%d.%m.}"
    ende = _zeitpunkt(res.abreise, res.abreise_zeit)
    for r in kalender.reservierungen():
        if (r.aktiv and r.wohnung_id == wohnung_id and r.id != res.id
                and r.anreise == res.abreise and _zeitpunkt(r.anreise, r.anreise_zeit) < ende):
            return f"belegt ab {r.anreise:%d.%m.}"
    return None


def ausweich_suchen(welt, kalender, res: Reservierung, heute: date | datetime, vorgang_id: int,
                    gesperrt: dict[str, str],
                    ungeeignet: frozenset[str] = frozenset()) -> tuple[str | None, list[tuple[str, str]]]:
    """Gleiches Haus, gleiche Anlage, gleiche Stadt (§4.1). Gibt `(ausweich, geprueft)` zurück.

    `heute` darf ein `datetime` sein (R34): dann zählt zusätzlich die Anwesenheit nach Uhrzeit.
    """
    jetzt = heute if isinstance(heute, datetime) else None
    tag = heute.date() if isinstance(heute, datetime) else heute
    eigene = welt.wohnung(res.wohnung_id)
    personen = res.erwachsene + res.kinder
    geprueft: list[tuple[str, str]] = []
    for kandidat in _kandidaten(welt, res.wohnung_id):
        k = welt.wohnung(kandidat)
        if kandidat in gesperrt:
            grund = gesperrt[kandidat]
        elif kandidat in ungeeignet:
            grund = "ungeeignet laut Lagebeurteilung"
        elif k.plaetze < personen:
            grund = f"zu klein ({k.plaetze} < {personen})"
        elif k.betten < eigene.betten:
            grund = "zu wenige Betten"
        elif res.babys > 0 and k.babys_max < res.babys:
            grund = "Baby nicht erlaubt"
        elif res.haustiere > 0 and k.haustiere_max < res.haustiere:
            grund = "Haustier nicht erlaubt"
        else:
            grund = kalender.belegung(kandidat, tag, res.abreise, ausser_vorgang=vorgang_id)
            if grund is None and jetzt is not None:
                grund = _zeit_hindernis(kalender, kandidat, res, jetzt)
        if grund is None:
            geprueft.append((kandidat, f"frei bis {res.abreise:%d.%m.}"))
            return kandidat, geprueft
        geprueft.append((kandidat, grund))
    return None, geprueft


def _eta_text(eta: str) -> str:
    zahl = float(eta)
    return str(int(zahl)) if zahl.is_integer() else f"{zahl:g}".replace(".", ",")


def berechnen(v: Vorgang, welt, kalender, jetzt: datetime, gesperrt: dict[str, str],
              ungeeignet: frozenset[str] = frozenset()) -> Dringlichkeit:
    w = v.wohnung_ids[0]
    heute = jetzt.date()
    res = kalender.anwesend(w, jetzt)   # R34
    if res is not None and (v.wert("umgezogen", res.id) == "ja"
                            or v.wert("gast_selbsthilfe", res.id)
                            or v.wert("storno_zustimmung", res.id) == "ja"):   # R9
        res = None

    gefahr = v.wert("gefahr", w) == "ja" or v.symptom in GEFAHR_SYMPTOME
    grundfunktion = ist_grundfunktion(v.symptom, res)   # Task 39: WLAN bei Geschäftsreise
    ausweich: str | None = None
    geprueft: list[tuple[str, str]] = []
    umzug_anbieten = False

    if gefahr:
        reparatur, text = "dringend", "Gefahr gemeldet"
    elif not grundfunktion:
        reparatur, text = "niedrig", f"{v.symptom} ist keine Grundfunktion"
    elif res is None:
        anreise = kalender.naechste_anreise(w, heute)
        if anreise is not None and (anreise - heute).days <= 2:
            reparatur = "mittel"
        else:
            reparatur = "niedrig"
        text = f"Wohnung leer, nächste Anreise {anreise:%d.%m.}" if anreise else "Wohnung leer"
    elif float(v.wert("techniker_eta_h") or 99) <= 3:
        reparatur = "hoch"
        text = f"Techniker behebt in {_eta_text(v.wert('techniker_eta_h'))} Std., Gast bleibt"
    else:
        ausweich, geprueft = ausweich_suchen(welt, kalender, res, jetzt, v.id, gesperrt, ungeeignet)
        if ausweich is None:
            reparatur = "dringend"
            text = f"{v.symptom} ist Grundfunktion, kein Ausweich bis {res.abreise:%d.%m.}"
        else:
            umzug_anbieten = True
            antwort = v.wert("umzug_zustimmung", ausweich)
            if antwort == "nein":
                reparatur, text = "hoch", "Gast hat den Umzug abgelehnt"
            elif antwort == "ja":
                reparatur, text = "niedrig", f"Gast zieht um nach {welt.wohnung(ausweich).name}"
            elif v.wert("frist_abgelaufen",
                        f"gaestekommunikation/angebot/{res.id}#{v.runde}") == "ja":
                reparatur, text = "hoch", "Gast antwortet nicht auf das Angebot"
            else:
                reparatur, text = "mittel", "Ausweich frei, Antwort des Gastes fehlt"

    grund = f"{reparatur}, weil: {text}"
    if geprueft:
        grund += " (geprüft: " + "; ".join(
            f"{welt.wohnung(wid).name} {g}" for wid, g in geprueft) + ")"
    return Dringlichkeit(
        reparatur=reparatur,
        gast="hoch" if res is not None and (grundfunktion or gefahr) else "normal",
        grund=grund,
        gast_da=res is not None,
        reservierung_id=res.id if res else None,
        ausweich_id=ausweich,
        umzug_anbieten=umzug_anbieten,
        geprueft=geprueft,
    )


def frist_fuer(stufe: str, seit: datetime, naechste_anreise: date | None) -> datetime:
    """dringend 15 Min. · hoch 2 Std. · mittel 18 Uhr (nach 18 Uhr: am Folgetag) ·
    niedrig 12 Uhr am Tag der nächsten Anreise, ohne Anreise 24 Std."""
    if stufe == "dringend":
        return seit + timedelta(minutes=15)
    if stufe == "hoch":
        return seit + timedelta(hours=2)
    if stufe == "mittel":
        achtzehn = seit.replace(hour=18, minute=0, second=0, microsecond=0)
        return achtzehn if seit <= achtzehn else achtzehn + timedelta(days=1)
    if stufe == "niedrig":
        if naechste_anreise is None:
            return seit + timedelta(hours=24)
        return datetime.combine(naechste_anreise, time(12, 0), tzinfo=seit.tzinfo or TZ)
    raise ValueError(f"unbekannte Stufe: {stufe}")


# --- Task 39: Buchungskette+ (Spec §31) ------------------------------------

# WLAN ist Grundfunktion bei Geschäftsreisen ab so vielen Nächten (Spec §31).
WLAN_SYMPTOM = "kein_internet"
WLAN_GESCHAEFT_NAECHTE = 3

# Läden schließen werktags um diese Uhrzeit (Spec §31, Kauf-Zeitfenster).
LADEN_ZU = time(20, 0)


def ist_grundfunktion(symptom: str | None, res: Reservierung | None) -> bool:
    """Grundfunktion nach §4, dazu WLAN für Geschäftsreisende mit ≥ 3 Nächten (§31)."""
    if symptom in GRUNDFUNKTION:
        return True
    return (symptom == WLAN_SYMPTOM and res is not None and res.zweck == "business"
            and (res.abreise - res.anreise).days >= WLAN_GESCHAEFT_NAECHTE)


def teil_ausweich_suchen(welt, kalender, res: Reservierung, jetzt: datetime, vorgang_id: int,
                         geprueft: list[tuple[str, str]]) -> tuple[str, date] | None:
    """Teil-Ausweich (§31): unter den geprüften Kandidaten, die nur der Kalender später
    blockiert (`belegt ab …`), den mit den meisten freien Nächten ab heute.
    Gibt `(wohnung, frei_bis)` zurück; `frei_bis` liegt vor der Abreise."""
    tag = jetzt.date()
    bester: tuple[str, date] | None = None
    for kandidat, grund in geprueft:
        if not grund.startswith("belegt ab"):
            continue
        da = kalender.anwesend(kandidat, jetzt)
        if da is not None and da.id != res.id:
            continue
        bis = res.abreise - timedelta(days=1)
        while bis > tag and not kalender.frei(kandidat, tag, bis, ausser_vorgang=vorgang_id):
            bis -= timedelta(days=1)
        if bis > tag and (bester is None or bis > bester[1]):
            bester = (kandidat, bis)
    return bester


def kauf_frist(zeit: datetime, land: str) -> datetime | None:
    """Kauf-Zeitfenster (§31, `regeln.LADENSCHLUSS`): heute bis Ladenschluss 20:00.
    `None`, wenn heute kein Laden mehr offen hat (Ruhetag oder nach 20:00): nur Lager."""
    if zeit.weekday() in regeln.LADENSCHLUSS.get(land, set()):
        return None
    zu = datetime.combine(zeit.date(), LADEN_ZU, tzinfo=zeit.tzinfo or TZ)
    return zu if zeit < zu else None
