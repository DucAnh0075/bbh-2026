"""Zuordnen: welcher Vorgang bekommt ein Signal (Spec §3.3, §17.1; R15, R33).

Regeln in dieser Reihenfolge:
1. Das Signal nennt einen Vorgang → dieser.
2. `kein_vorgang` → keiner.
3. Wohnungen = `[signal.wohnung_id]`, sonst `vs.wohnung_ids` (R15). Leer oder nicht
   verstanden → neuer Vorgang `sonstiges` (der Kern trägt `gast_unbekannt` ein).
4. Gleiche Wohnung, gleiche Fallart, gleiches Objekt (R33), offen oder letzter Eintrag
   höchstens 7 Tage alt → dieser.
5. Sonst neuer Vorgang.

Task 17 ergänzt die Haus-Regeln (Spec §3.3 Regeln 4–7), je Haus einzeln (Regel 7):
- Regel 4: Gebäudetechnik ausdrücklich gemeldet (`fallart == "gebaeude"`) → Haus-Vorgang;
  offene Wohnungs-Vorgänge im Haus mit gleichem Symptom werden Kinder (`ursache`).
- Regel 5: Wohnungs-Meldung mit Haus-Symptom; gibt es einen Haus-Vorgang oder eine zweite
  Wohnung im Haus mit gleichem Symptom und hängen beide an der Haustechnik → Kinder.
- Regel 6: wie 5, aber eigene oder unbekannte Technik → nur `verknuepft`.
Tagebücher werden nie zusammengeführt; `trennen` löscht den Verweis.
Die Haus-Regeln stehen in eigenen Funktionen (`_haus_regel4`, `_haus_regel56`).
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from pipeline.modell import Signal, Verstaendnis, Vorgang

HAUS_SYMPTOME = {"kein_warmwasser", "keine_heizung", "kein_strom", "kein_internet"}
NEU_GRUND = "neuer Vorgang"
FENSTER = timedelta(days=7)
# Anliegen mit eigenem Zugangspunkt (Spec §17.1 Objekte, ABDECKUNG S05#P2): Parken ist ein
# eigener Vorgang am Objekt `zugang:garage`, getrennt von Gerät, Sauberkeit und Haustür.
ANLIEGEN_OBJEKT: dict[str, str] = {"parken": "zugang:garage"}


def _zuletzt(v: Vorgang) -> datetime:
    return max((e.gemeldet_um for e in v.tagebuch), default=v.eroeffnet_um)


def _haus_von(welt, wohnung_id: str) -> str:
    return welt.wohnung(wohnung_id).haus if wohnung_id in welt.wohnungen else ""


def _nach_haeusern(wohnungen: list[str], welt) -> dict[str, list[str]]:
    """Regel 7: Wohnungen je Haus, in der Reihenfolge ihrer Nennung."""
    gruppen: dict[str, list[str]] = {}
    for w in wohnungen:
        gruppen.setdefault(_haus_von(welt, w), []).append(w)
    return gruppen


def _anliegen_objekt(vs: Verstaendnis, objekt: str) -> str:
    """Wunsch-Anliegen mit eigenem Objekt (`ANLIEGEN_OBJEKT`) statt `wohnung`."""
    if objekt != "wohnung" or vs.fallart != "wunsch":
        return objekt
    ziele = {ANLIEGEN_OBJEKT.get(m.bezug, "wohnung") for m in vs.meldungen if m.fakt == "anliegen"}
    return ziele.pop() if len(ziele) == 1 else objekt


def _ohne_anliegen(vs: Verstaendnis, objekt: str) -> bool:
    """Wunsch-Meldung ohne Anliegen und ohne Objekt (z. B. `bezahlt`, `gast_selbsthilfe`):
    gehört zum Wunsch-Vorgang der Wohnung, gleich an welchem Objekt."""
    return (vs.fallart == "wunsch" and objekt == "wohnung"
            and not any(m.fakt == "anliegen" for m in vs.meldungen))


def _bestehender(vs: Verstaendnis, vorgaenge: dict[int, Vorgang], erste: str, jetzt: datetime,
                 objekt: str, res: str | None = None) -> Vorgang | None:
    """Gleiche Wohnung, Fallart und Objekt (R33), offen oder jung genug. Ein Vorgang an einem
    eigenen Objekt (nicht `wohnung`) derselben Buchung (Gastgeschichte) gilt ohne Fenster:
    eine Nachfrage zum erledigten Wunsch ist kein neuer Wunsch (ABDECKUNG S05#4)."""
    def gleich(v: Vorgang) -> bool:
        return v.objekt == objekt or (_ohne_anliegen(vs, objekt) and (
            v.status == "offen" or (res is not None and v.geschichte == res)))

    def frisch(v: Vorgang) -> bool:
        return (v.status == "offen" or jetzt - _zuletzt(v) <= FENSTER
                or (res is not None and v.objekt != "wohnung" and v.geschichte == res))

    passend = [
        v for v in vorgaenge.values()
        if erste in v.wohnung_ids and v.fallart == vs.fallart and gleich(v) and frisch(v)
    ]
    if _ohne_anliegen(vs, objekt) and any(v.objekt == objekt for v in passend):
        passend = [v for v in passend if v.objekt == objekt]
    if not passend:
        return None
    offen = [v for v in passend if v.status == "offen"]
    return max(offen or passend, key=lambda x: x.id)


# ---------- Haus-Regeln (Task 17) ----------

def _offener_haus_vorgang(vorgaenge: dict[int, Vorgang], haus: str,
                          symptom: str | None) -> Vorgang | None:
    treffer = [v for v in vorgaenge.values()
               if v.umfang == "haus" and v.fallart == "gebaeude" and v.status == "offen"
               and v.haus_id == haus and v.symptom == symptom]
    return max(treffer, key=lambda v: v.id) if treffer else None


def _wohnungs_vorgaenge(vorgaenge: dict[int, Vorgang], welt, haus: str, symptom: str | None,
                        ausser_wohnung: str | None = None) -> list[Vorgang]:
    """Offene Wohnungs-Vorgänge im Haus mit gleichem Symptom."""
    return [v for v in vorgaenge.values()
            if v.status == "offen" and v.umfang == "wohnung" and v.fallart != "gebaeude"
            and v.symptom == symptom and v.wohnung_ids and v.wohnung_ids[0] != ausser_wohnung
            and _haus_von(welt, v.wohnung_ids[0]) == haus]


def _haus_anlegen(neu: Callable[..., Vorgang], symptom: str | None, wohnungen: list[str],
                  haus: str) -> Vorgang:
    h = neu("gebaeude", symptom, wohnungen, haus, objekt="wohnung")
    h.umfang = "haus"
    return h


def _haengt_an_haustechnik(welt, v: Vorgang, symptom: str | None) -> bool:
    return bool(v.wohnung_ids) and welt.eigene_technik(v.wohnung_ids[0], symptom or "") is False


def _verknuepfen(a: Vorgang, b: Vorgang) -> None:
    """Regel 6: „möglicher Zusammenhang“, gegenseitig."""
    if b.id not in a.verknuepft:
        a.verknuepft.append(b.id)
    if a.id not in b.verknuepft:
        b.verknuepft.append(a.id)


def _haus_regel4(vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt,
                 neu: Callable[..., Vorgang], haus: str,
                 wohnungen: list[str]) -> list[tuple[Vorgang, str, bool]]:
    """Gebäudetechnik ausdrücklich gemeldet: Haus-Vorgang; Kinder sind die offenen
    Wohnungs-Vorgänge mit gleichem Symptom, die laut Daten an der Haustechnik hängen.
    Die Kinder rechnet der Kern über `ursache` des berührten Haus-Vorgangs durch."""
    h = _offener_haus_vorgang(vorgaenge, haus, vs.symptom)
    ist_neu = h is None
    if h is None:
        h = _haus_anlegen(neu, vs.symptom, wohnungen, haus)
    for o in _wohnungs_vorgaenge(vorgaenge, welt, haus, vs.symptom):
        if o.ursache is None and (_haengt_an_haustechnik(welt, o, vs.symptom) or bool(o.verknuepft)):
            o.ursache = h.id
    grund = "Haus-Vorgang (Gebäudetechnik gemeldet)" if ist_neu else f"Haus-Vorgang V{h.id}"
    return [(h, grund, ist_neu)]


def _haus_regel56(vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt,
                  neu: Callable[..., Vorgang], haus: str, v: Vorgang, v_grund: str,
                  v_neu: bool) -> list[tuple[Vorgang, str, bool]]:
    """Wohnungs-Meldung mit Haus-Symptom; `v` ist der Wohnungs-Vorgang (schon angelegt,
    damit er die kleinere Nummer bekommt). Haus-Vorgang zuerst, dann `v`."""
    symptom = vs.symptom
    eigener = [(v, v_grund, v_neu)]
    if v.symptom != symptom:
        return eigener
    an_haus = _haengt_an_haustechnik(welt, v, symptom)

    h = _offener_haus_vorgang(vorgaenge, haus, symptom)
    if h is not None and an_haus:                                    # Regel 5, Haus-Vorgang da
        v.ursache = h.id
        return [(h, f"Haus-Vorgang V{h.id}", False)] + eigener

    andere = [o for o in _wohnungs_vorgaenge(vorgaenge, welt, haus, symptom, v.wohnung_ids[0])
              if o.id != v.id]
    if an_haus:                                                      # Regel 5, zweite Wohnung
        partner = next((o for o in andere if o.ursache is None
                        and _haengt_an_haustechnik(welt, o, symptom)), None)
        if partner is not None:
            h = _haus_anlegen(neu, symptom, [], haus)
            v.ursache = partner.ursache = h.id
            return [(h, f"{NEU_GRUND} Haus-Vorgang: V{partner.id} und V{v.id} melden "
                        f"dasselbe Haus-Symptom", True)] + eigener
    for o in andere:                                                 # Regel 6
        _verknuepfen(v, o)
    return eigener


def trennen(v: Vorgang) -> None:
    """Trennen heißt: den Verweis auf den Haus-Vorgang löschen (Spec §3.3)."""
    v.ursache = None


# ---------- Zuordnen ----------

def _gruppe(vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt, jetzt: datetime,
            neu: Callable[..., Vorgang], objekt: str, haus: str,
            wohnungen: list[str], res: str | None = None) -> list[tuple[Vorgang, str, bool]]:
    """Die Wohnungen eines Hauses (Regel 7: jede Gruppe für sich)."""
    if vs.fallart == "gebaeude" and haus:
        return _haus_regel4(vs, vorgaenge, welt, neu, haus, wohnungen)

    objekt = _anliegen_objekt(vs, objekt)
    v = _bestehender(vs, vorgaenge, wohnungen[0], jetzt, objekt, res)
    if v is not None:
        grund, ist_neu = f"gleiche Wohnung, Fallart {v.fallart}, Objekt {v.objekt}", False
    else:
        v = neu(vs.fallart, vs.symptom, wohnungen, haus, objekt=objekt)
        grund, ist_neu = NEU_GRUND, True
    if haus and vs.symptom in HAUS_SYMPTOME and vs.fallart != "gebaeude":
        return _haus_regel56(vs, vorgaenge, welt, neu, haus, v, grund, ist_neu)
    return [(v, grund, ist_neu)]


def zuordnen_mit_grund(signal: Signal, vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt,
                       jetzt: datetime, neu: Callable[..., Vorgang],
                       objekt: str = "wohnung") -> list[tuple[Vorgang, str, bool]]:
    """Wie `zuordnen`, je Vorgang mit Grund und ob er neu angelegt wurde."""
    wohnungen = [signal.wohnung_id] if signal.wohnung_id else list(vs.wohnung_ids)

    if signal.vorgang_id is not None and signal.vorgang_id in vorgaenge:
        v = vorgaenge[signal.vorgang_id]
        treffer = [(v, "Signal nennt den Vorgang", False)]
        # Regel 7: der Vorgang gilt nur für sein Haus; andere Häuser laufen einzeln weiter.
        if not signal.wohnung_id:
            for haus, ws in _nach_haeusern(wohnungen, welt).items():
                if haus and haus != v.haus_id:
                    treffer += _gruppe(vs, vorgaenge, welt, jetzt, neu, objekt, haus, ws)
        return treffer
    if vs.fallart == "kein_vorgang":
        return []

    haus_genannt = signal.daten.get("haus")
    if (vs.fallart == "gebaeude" and not wohnungen and haus_genannt
            and welt.im_haus(haus_genannt)):
        return _haus_regel4(vs, vorgaenge, welt, neu, haus_genannt, [])

    if not wohnungen or vs.klar is False:
        grund = ("nicht verstanden" if vs.klar is False else "keine Wohnung erkennbar")
        v = neu("sonstiges", None, wohnungen, "", objekt="wohnung")
        return [(v, f"{NEU_GRUND} „Sonstiges“: {grund}", True)]

    ergebnis: list[tuple[Vorgang, str, bool]] = []
    res = signal.reservierung_id
    for haus, ws in _nach_haeusern(wohnungen, welt).items():
        ergebnis += _gruppe(vs, vorgaenge, welt, jetzt, neu, objekt, haus, ws, res)
    return ergebnis


def zuordnen(signal: Signal, vs: Verstaendnis, vorgaenge: dict[int, Vorgang], welt, jetzt: datetime,
             neu: Callable[..., Vorgang], objekt: str = "wohnung") -> list[Vorgang]:
    """Vorgänge, die die Meldungen des Signals bekommen (Spec §3.3)."""
    return [v for v, _, _ in zuordnen_mit_grund(signal, vs, vorgaenge, welt, jetzt, neu, objekt)]
