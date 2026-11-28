"""Wegwahl, Buchungskette und Kostenkarte (Spec §4.2, §4.3; R9, R24, R25, R34, R42).

Reine Funktionen ohne Zustand. `k` ist der Kontext (Task 9) und wird nur über die
Attribute `k.welt`, `k.kalender` und `k.preise` gelesen.
"""
from dataclasses import replace
from datetime import date, datetime

from pipeline import kostentraeger, regeln
from pipeline.dringlichkeit import zuschlag_faellig
from pipeline.modell import GEFAHR_SYMPTOME, GRUNDFUNKTION, Dringlichkeit, Kette, Vorgang, Weg, wer
from pipeline.zustaendig import erreichbar, hat_notdienst

ENTSCHEIDER = {
    "extern": "objektbetreuung",
    "entschaedigen": "gaesteservice",
    "umzug": "zentrale_planung",
    "reparatur_spaeter": "objektbetreuung",
    "reparatur_jetzt": "objektbetreuung",
    "storno": "gaesteservice",
}


def _seit(v: Vorgang) -> datetime:
    return v.stufe_seit or v.eroeffnet_um


def _datum(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None


def _zahl(text: str | None) -> float | None:
    if text is None:
        return None
    try:
        return float(str(text).replace(",", "."))
    except ValueError:
        return None


def _eta_text(eta: str) -> str:
    zahl = _zahl(eta)
    if zahl is None:
        return eta
    return str(int(zahl)) if zahl.is_integer() else f"{zahl:g}".replace(".", ",")


def _reservierung(d: Dringlichkeit, k):
    if not d.reservierung_id:
        return None
    try:
        return k.kalender.reservierung(d.reservierung_id)
    except KeyError:
        return None


def kette(v: Vorgang, d: Dringlichkeit, k) -> Kette:
    """Blick nach vorn (§4.3): Gast bis, Lücke, nächste Anreise, Reparatur frühestens."""
    w = v.wohnung_ids[0]
    res = _reservierung(d, k)
    gast_bis = res.abreise if res is not None else None
    ab = gast_bis or _seit(v).date()
    naechste_anreise = k.kalender.naechste_anreise(w, ab)
    naechste_res = None
    if naechste_anreise is not None:
        naechste_res = next(
            (r.id for r in k.kalender.reservierungen()
             if r.aktiv and r.wohnung_id == w and r.anreise == naechste_anreise),
            None,
        )
    luecke = (naechste_anreise - ab).days if naechste_anreise is not None else None
    fruehestens = _datum(v.wert("reparatur_fruehestens"))
    gefaehrdet = (
        fruehestens is not None and naechste_anreise is not None
        and (naechste_anreise - fruehestens).days <= 1
    )
    return Kette(gast_bis=gast_bis, naechste_anreise=naechste_anreise, naechste_res=naechste_res,
                 luecke_tage=luecke, reparatur_fruehestens=fruehestens, gefaehrdet=gefaehrdet)


def _dienstleister(v: Vorgang, k) -> dict | None:
    """Wer den Defekt beheben würde (R42: nach Gewerk, sonst der Handwerker der Stadt)."""
    stadt = k.welt.wohnung(v.wohnung_ids[0]).stadt
    if wer(v.symptom) == "reinigung":
        return k.welt.reinigung(stadt)
    gewerk = regeln.GEWERK.get(v.symptom or "")
    if gewerk:
        return k.welt.dienstleister(stadt, gewerk)
    return k.welt.handwerker(stadt)


def _kosten(name: str, v: Vorgang, d: Dringlichkeit, k) -> tuple[tuple[str, float], ...]:
    w = v.wohnung_ids[0]
    res = _reservierung(d, k)
    if name == "umzug":
        if res is None or not d.ausweich_id:
            return ()
        a = d.ausweich_id
        seit = v.seit.get(("defekt", w)) or _seit(v)
        n = (res.abreise - seit.date()).days
        return (
            (f"Hold blockiert {k.welt.wohnung(a).name}: {n} Nächte",
             n * float(k.welt.nachtpreis(a) or 0)),
            ("2 Reinigungen", 2 * float(k.welt.reinigungspreis(w))),
        )
    if name in ("reparatur_jetzt", "reparatur_spaeter"):
        if wer(v.symptom) != "handwerker":
            return ()
        posten = [("Anfahrt", float(k.preise.get("anfahrt", 0)))]
        if zuschlag_faellig(d.reparatur, _seit(v)):   # R24
            posten.append(("Zuschlag", float(k.preise.get("zuschlag", 0))))
        return tuple(posten)
    if name == "storno":
        if res is None:
            return ()
        n = (res.abreise - _seit(v).date()).days
        return ((f"Erstattung Restnächte: {n}", n * float(res.nachtpreis or 0)),)
    if name == "entschaedigen":
        auslage = _zahl(v.wert("auslage_eur"))
        return (("Auslage des Gastes", auslage),) if auslage is not None else ()
    return ()


def _weg(name: str, grund: str, v: Vorgang, d: Dringlichkeit, k) -> Weg:
    weg = Weg(name=name, grund=grund, entscheider=ENTSCHEIDER.get(name, "objektbetreuung"),
              wer=wer(v.symptom), kosten=_kosten(name, v, d, k))
    return replace(weg, kosten_traeger=kostentraeger.zuordnen(v, weg, k))   # Spec §30


def waehlen(v: Vorgang, d: Dringlichkeit, k) -> Weg:
    """Erste passende Zeile der Wegtabelle (§4.2), mit Übersteuerung durch einen Menschen."""
    w = v.wohnung_ids[0]
    eintrag = v.geltend.get(("weg", ""))
    if eintrag is not None and eintrag.rolle == "mensch":
        return _weg(eintrag.wert, "von einem Menschen entschieden", v, d, k)

    # R9: nach der Storno-Zustimmung ändert sich der Weg nicht mehr.
    if v.weg is not None and any(
        fakt == "storno_zustimmung" and wert == "ja" for (fakt, _), wert in v.stand.items()
    ):
        return v.weg

    # 1. Wessen Problem ist es?
    if v.ursache is not None:
        return _weg("extern", f"Ursache liegt bei: Haus-Vorgang V{v.ursache}", v, d, k)
    extern = v.wert("ursache_extern")
    if extern:
        return _weg("extern", f"Ursache liegt bei: {extern}", v, d, k)

    # 2. Gast hat sich selbst geholfen
    selbst = next((wert for (fakt, _), wert in v.stand.items()
                   if fakt == "gast_selbsthilfe" and wert), None)
    if selbst is not None:
        return _weg("entschaedigen", f"Gast hat sich selbst geholfen ({selbst})", v, d, k)

    # 3. Umzug (R25: nicht, wenn der Gast ihn abgelehnt hat)
    if d.umzug_anbieten and d.ausweich_id and v.wert("umzug_zustimmung", d.ausweich_id) != "nein":
        name = k.welt.wohnung(d.ausweich_id).name
        return _weg("umzug", f"gleichwertige Wohnung frei: {name}", v, d, k)

    # 4. Später (R25: Gefahr ist immer jetzt)
    gefahr = v.wert("gefahr", w) == "ja" or v.symptom in GEFAHR_SYMPTOME
    if not gefahr and (v.symptom not in GRUNDFUNKTION or not d.gast_da):
        anreise = kette(v, d, k).naechste_anreise
        grund = (f"in der nächsten Lücke, spätestens vor der Anreise am {anreise:%d.%m.}"
                 if anreise is not None else "in der nächsten Lücke, bei Gelegenheit")
        return _weg("reparatur_spaeter", grund, v, d, k)

    # 5. Storno, wenn die Reparatur nicht rechtzeitig möglich ist
    seit = _seit(v)
    if d.reparatur == "dringend" and d.ausweich_id is None and d.reservierung_id:
        fruehestens = _datum(v.wert("reparatur_fruehestens"))
        if fruehestens is not None and fruehestens > seit.date():
            return _weg("storno", f"kein Ausweich, Reparatur frühestens {fruehestens:%d.%m.}",
                        v, d, k)
        person = _dienstleister(v, k)
        if person is not None and not erreichbar(person, seit) and not hat_notdienst(person):
            return _weg("storno", "kein Ausweich, Handwerker nicht erreichbar", v, d, k)

    # 6. Reparatur jetzt
    eta = v.wert("techniker_eta_h")
    grund = (f"Behebung in {_eta_text(eta)} Std., Gast bleibt" if eta
             else "kein Ausweich, Reparatur heute möglich")
    return _weg("reparatur_jetzt", grund, v, d, k)


def karte(v: Vorgang, d: Dringlichkeit, k) -> list[Weg]:
    """Kostenkarte: der gewählte Weg zuerst, dann die anderen möglichen mit eigenen Kosten."""
    gewaehlt = waehlen(v, d, k)
    wege = [gewaehlt]
    moeglich = []
    if d.ausweich_id:
        moeglich.append("umzug")
    if wer(v.symptom) == "handwerker" and gewaehlt.name != "extern":
        moeglich.append("reparatur_jetzt")
    if d.gast_da and v.symptom in GRUNDFUNKTION:
        moeglich.append("storno")
    for name in moeglich:
        if name != gewaehlt.name:
            wege.append(_weg(name, "möglich", v, d, k))
    return wege
