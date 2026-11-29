"""Wegwahl, Buchungskette und Kostenkarte (Spec §4.2, §4.3; R9, R24, R25, R34, R42).

Reine Funktionen ohne Zustand. `k` ist der Kontext (Task 9) und wird nur über die
Attribute `k.welt`, `k.kalender` und `k.preise` gelesen.
"""
import re
from dataclasses import replace
from datetime import date, datetime, timedelta

from pipeline import kostentraeger, regeln
from pipeline.dringlichkeit import (
    ausweich_suchen,
    ist_grundfunktion,
    teil_ausweich_suchen,
    zuschlag_faellig,
)
from pipeline.modell import GEFAHR_SYMPTOME, GRUNDFUNKTION, Dringlichkeit, Kette, Vorgang, Weg, wer
from pipeline.zustaendig import erreichbar, hat_notdienst

ENTSCHEIDER = {
    "extern": "objektbetreuung",
    "entschaedigen": "gaesteservice",
    "umzug": "zentrale_planung",
    "reparatur_spaeter": "objektbetreuung",
    "reparatur_jetzt": "objektbetreuung",
    "storno": "gaesteservice",
    # Task 39 (§31)
    "teil_umzug": "zentrale_planung",
    "umverteilen": "zentrale_planung",
    "vorab_umzug": "zentrale_planung",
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
    if name in KETTE_WEGE:   # Task 39
        return _kosten_kette(name, v, d, k)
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
              wer=wer(v.symptom), kosten=_kosten(name, v, d, k) + _entgangen(name, v, d, k))
    return replace(weg, kosten_traeger=kostentraeger.zuordnen(v, weg, k))   # Spec §30


def waehlen(v: Vorgang, d: Dringlichkeit, k) -> Weg:
    """Erste passende Zeile der Wegtabelle (§4.2), mit Übersteuerung durch einen Menschen."""
    w = v.wohnung_ids[0]
    eintrag = v.geltend.get(("weg", ""))
    if eintrag is not None and eintrag.rolle == "mensch":
        return _weg(eintrag.wert, "von einem Menschen entschieden", v, d, k)

    # Task 39: gefährdete Anreise → Vorab-Umzug der ganzen Buchung (§24, §31)
    if v.fallart == ANREISE_FALLART:
        return _vorab_weg(v, d, k)

    # Gast will abreisen (Storno-Wunsch während einer laufenden Reparatur): Storno statt Eilauftrag.
    # Die Storno-Kette verkürzt, erstattet und sperrt die Wohnung; repariert wird bis zur nächsten Anreise.
    if v.weg is not None and v.weg.name != "storno" and any(
        fakt == "storno_zustimmung" and wert == "ja" and (eintrag := v.geltend.get((fakt, bezug))) is not None
        and eintrag.rolle == "gast"
        for (fakt, bezug), wert in v.stand.items()
    ):
        return _weg("storno", "Gast reist vorzeitig ab", v, d, k)

    # R9: nach der Storno-Zustimmung ändert sich der Weg nicht mehr.
    if v.weg is not None and any(
        fakt == "storno_zustimmung" and wert == "ja" for (fakt, _), wert in v.stand.items()
    ):
        return v.weg

    # 1. Wessen Problem ist es?
    if v.ursache is not None:
        if (v.wert("umzug_pruefen") == "ja" and d.umzug_anbieten and d.ausweich_id
                and v.wert("umzug_zustimmung", d.ausweich_id) != "nein"):
            name = k.welt.wohnung(d.ausweich_id).name
            return _weg("umzug", f"Haus-Vorgang V{v.ursache} offen, gleichwertige Wohnung frei: {name}", v, d, k)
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
    if not gefahr and (not ist_grundfunktion(v.symptom, _reservierung(d, k)) or not d.gast_da):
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
    if v.fallart == ANREISE_FALLART:   # Task 39
        if gewaehlt.name != "storno":
            wege.append(_weg("storno", "möglich", v, d, k))
        return wege
    moeglich = []
    if d.ausweich_id:
        moeglich.append("umzug")
    if wer(v.symptom) == "handwerker" and gewaehlt.name != "extern":
        moeglich.append("reparatur_jetzt")
    if d.gast_da and ist_grundfunktion(v.symptom, _reservierung(d, k)):
        moeglich.append("storno")
    for name in moeglich:
        if name != gewaehlt.name:
            wege.append(_weg(name, "möglich", v, d, k))
    wege += _karte_kette(v, d, k, gewaehlt)   # Task 39
    return wege


# --- Task 39: Buchungskette+ (Spec §31) ------------------------------------

KETTE_WEGE = frozenset({"teil_umzug", "umverteilen", "vorab_umzug"})
ANREISE_FALLART = "anreise_gefaehrdet"
_BLOCK = re.compile(r"^(?:Hold V|gesperrt \(V)(\d+)")


def _jetzt(v: Vorgang, k) -> datetime:
    return getattr(k, "jetzt", None) or _seit(v)


def _naechte(von: date, bis: date) -> int:
    return max((bis - von).days, 0)


def _hold_posten(wohnung_id: str, n: int, k) -> tuple[str, float]:
    return (f"Hold blockiert {k.welt.wohnung(wohnung_id).name}: {n} Nächte",
            n * float(k.welt.nachtpreis(wohnung_id) or 0))


def _teil(v: Vorgang, d: Dringlichkeit, k) -> tuple[str, date] | None:
    """Teil-Ausweich für den anwesenden Gast: `(wohnung, frei_bis)` oder `None`."""
    res = _reservierung(d, k)
    if res is None or d.ausweich_id is not None or not d.geprueft:
        return None
    return teil_ausweich_suchen(k.welt, k.kalender, res, _jetzt(v, k), v.id, d.geprueft)


def _teil_weg(v: Vorgang, d: Dringlichkeit, k) -> Weg | None:
    teil = _teil(v, d, k)
    if teil is None:
        return None
    a, bis = teil
    res = _reservierung(d, k)
    tag = _jetzt(v, k).date()
    grund = (f"{k.welt.wohnung(a).name} frei bis {bis:%d.%m.} ({_naechte(tag, bis)} von "
             f"{_naechte(tag, res.abreise)} Nächten), Rest kostenlos stornieren")
    return _weg("teil_umzug", grund, v, d, k)


def _umverteilen(v: Vorgang, d: Dringlichkeit, k) -> tuple[str, int] | None:
    """Gleiche Lücke doppelt: ein Kandidat, den nur Hold oder Sperre eines anderen
    Vorgangs blockiert (keine Buchung, keine Anwesenheit). `(wohnung, vorgang_id)`."""
    res = _reservierung(d, k)
    if res is None:
        return None
    jetzt = _jetzt(v, k)
    tag = jetzt.date()
    for kandidat, grund in d.geprueft:
        treffer = _BLOCK.match(grund)
        if treffer is None or int(treffer.group(1)) == v.id:
            continue
        belegt = any(r.aktiv and r.wohnung_id == kandidat and r.id != res.id
                     and r.anreise < res.abreise and r.abreise > tag
                     for r in k.kalender.reservierungen())
        da = k.kalender.anwesend(kandidat, jetzt)
        if not belegt and (da is None or da.id == res.id):
            return kandidat, int(treffer.group(1))
    return None


def _vorab(v: Vorgang, k):
    """Ausweich für die ganze, noch nicht angetretene Buchung: `(res, ausweich)`."""
    try:
        res = k.kalender.reservierung(v.wert("betrifft_res") or "")
    except KeyError:
        return None, None
    gesperrt: dict[str, str] = {}
    for o in (getattr(k, "vorgaenge", None) or {}).values():
        if o.id != v.id and o.status == "offen":
            for wid in o.wohnung_ids:
                gesperrt.setdefault(wid, f"eigener offener Vorgang V{o.id}")
    ausweich, _ = ausweich_suchen(k.welt, k.kalender, res, res.anreise, v.id, gesperrt)
    return res, ausweich


def _vorab_weg(v: Vorgang, d: Dringlichkeit, k) -> Weg:
    res, ausweich = _vorab(v, k)
    if res is None:
        return _weg("vorab_umzug", "Anreise gefährdet, Buchung unbekannt", v, d, k)
    if ausweich is None:
        return Weg(name="storno", grund=f"Anreise am {res.anreise:%d.%m.} gefährdet, kein Ausweich",
                   entscheider=ENTSCHEIDER["storno"], wer=wer(v.symptom),
                   kosten=(_vorab_erstattung(res),))
    return _weg("vorab_umzug", f"Anreise am {res.anreise:%d.%m.} gefährdet, "
                f"{k.welt.wohnung(ausweich).name} frei bis {res.abreise:%d.%m.}", v, d, k)


def _vorab_erstattung(res) -> tuple[str, float]:
    n = _naechte(res.anreise, res.abreise)
    return (f"Erstattung Restnächte: {n}", n * float(res.nachtpreis or 0))


def _kosten_kette(name: str, v: Vorgang, d: Dringlichkeit, k) -> tuple[tuple[str, float], ...]:
    w = v.wohnung_ids[0]
    if name == "teil_umzug":
        teil, res = _teil(v, d, k), _reservierung(d, k)
        if teil is None or res is None:
            return ()
        a, bis = teil
        tag = _jetzt(v, k).date()
        rest = _naechte(bis, res.abreise)
        return (_hold_posten(a, _naechte(tag, bis), k),
                ("2 Reinigungen", 2 * float(k.welt.reinigungspreis(w))),
                (f"Erstattung Restnächte: {rest}", rest * float(res.nachtpreis or 0)))
    if name == "umverteilen":
        treffer, res = _umverteilen(v, d, k), _reservierung(d, k)
        if treffer is None or res is None:
            return ()
        return (_hold_posten(treffer[0], _naechte(_jetzt(v, k).date(), res.abreise), k),
                ("2 Reinigungen", 2 * float(k.welt.reinigungspreis(w))))
    if name == "vorab_umzug":
        res, ausweich = _vorab(v, k)
        if res is None or ausweich is None:
            return ()
        return (_hold_posten(ausweich, _naechte(res.anreise, res.abreise), k),)
    return ()


def _entgangen(name: str, v: Vorgang, d: Dringlichkeit, k) -> tuple[tuple[str, float], ...]:
    """Hold lehnt Buchung ab (§31): entgangener Umsatz auf der Karte des Holders.
    Fakt `buchung_abgelehnt` mit Bezug = gehaltene Wohnung, Wert `von/bis` (ISO)."""
    if name == "umzug":
        gehalten = d.ausweich_id
    elif name == "teil_umzug":
        teil = _teil(v, d, k)
        gehalten = teil[0] if teil else None
    elif name == "vorab_umzug":
        gehalten = _vorab(v, k)[1]
    else:
        return ()
    if not gehalten:
        return ()
    wert = v.wert("buchung_abgelehnt", gehalten)
    if not wert or "/" not in wert:
        return ()
    von, bis = (_datum(x) for x in wert.split("/", 1))
    if von is None or bis is None:
        return ()
    n = _naechte(von, bis)
    return ((f"Entgangener Umsatz {k.welt.wohnung(gehalten).name}: {n} Nächte",
             n * float(k.welt.nachtpreis(gehalten) or 0)),)


def _karte_kette(v: Vorgang, d: Dringlichkeit, k, gewaehlt: Weg) -> list[Weg]:
    """Zusätzliche Optionen der Kostenkarte: Teil-Umzug und Umverteilen."""
    wege: list[Weg] = []
    if gewaehlt.name != "teil_umzug" and d.gast_da:
        teil = _teil_weg(v, d, k)
        if teil is not None:
            wege.append(Weg(teil.name, "möglich", teil.entscheider, teil.wer, teil.kosten))
    treffer = _umverteilen(v, d, k)
    if treffer is not None:
        a, vid = treffer
        art = "Hold" if dict(d.geprueft)[a].startswith("Hold") else "Sperre"
        wege.append(_weg("umverteilen", f"{k.welt.wohnung(a).name} nur durch {art} V{vid} blockiert",
                         v, d, k))
    return wege
