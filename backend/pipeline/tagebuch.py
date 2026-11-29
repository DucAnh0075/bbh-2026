"""Tagebuch und Stand eines Vorgangs (Spec §3.4).

Am Vorgang wird nichts überschrieben: Jede Meldung wird ein Eintrag, der Stand
wird nach jedem Eintrag aus dem ganzen Tagebuch neu berechnet.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pipeline.modell import Meldung, Signal, TagebuchEintrag, Vorgang

# Rang beim Entwarnen: höher gewinnt. Nicht genannte Rollen haben Rang 1.
RANG: dict[str, dict[str, int]] = {
    "defekt": {"handwerker": 4, "objektbetreuung": 3, "reinigung": 2, "scan": 2, "gast": 1},
    "gebaeude_behoben": {"hausverwaltung": 4, "handwerker": 3, "objektbetreuung": 2, "gast": 1},
    "teil_im_lager": {"lager": 3, "handwerker": 2},
    "kosten_eur": {"lieferant": 3, "handwerker": 2},
    # R46
    "funktion_ok": {"handwerker": 4, "hausverwaltung": 4, "objektbetreuung": 3, "scan": 3,
                    "reinigung": 2, "gast": 1},
}

# Diese Rollen stehen über jeder Abteilung.
OBERSTE_ROLLEN = {"mensch", "system", "gemini"}
OBERSTER_RANG = 9

# Alarm-Meldungen gelten immer, egal von wem.
ALARM = {"defekt": "ja", "gefahr": "ja"}

# Fakten, die nur bestimmte Rollen melden dürfen.
NUR_VON: dict[str, set[str]] = {
    "umzug_zustimmung": {"gast"},
    "eigentuemer_zustimmung": {"objektbetreuung", "mensch"},
    # R46
    "code_bestaetigt": {"lead_objektbetreuung", "mensch"},
    "gast_bestaetigt": {"gast"},
    "betrag_entschieden": {"lead_gaesteservice", "lead_objektbetreuung", "mensch"},
}

# Alle bekannten Rollen (Signal.rolle); R46 ergänzt die Rollen der Fassung 4.
ROLLEN: frozenset[str] = frozenset({
    "gast", "handwerker", "lager", "reinigung", "scan", "objektbetreuung", "hausverwaltung",
    "gaestekommunikation", "gaesteservice", "zentrale_planung", "finanzen", "lieferant",
    "system", "mensch", "gemini",
    # R46
    "auto_reply", "team", "geraet", "eigentuemer", "plattform", "lead_objektbetreuung",
    "lead_gaesteservice", "telefonservice_extern", "aussenwelt",
})

# Fakten, die jeder Workflow annimmt.
IMMER_GUELTIG = {"frist_abgelaufen", "erledigt", "antwort", "lage", "lage_schluessel",
                 "sonderweg", "gast_unbekannt", "bezugsfertig",
                 "buchung_abgelehnt"}   # K3/T39: Hold lehnt Buchung ab (Fakt am Holder)

ARTEN = ("uebernommen", "korrektur", "widerspruch", "ohne_wirkung", "ignoriert", "neue_runde")


@dataclass
class Ergebnis:
    art: str
    text: str


def gleicher_absender(a: TagebuchEintrag, b: TagebuchEintrag) -> bool:
    """Derselbe Absender. Ein Gast ist seine Buchung, nicht sein Anzeigename (K6, S09#4):
    gleiche Reservierung zählt, auch wenn der Name abweicht."""
    if a.absender == b.absender:
        return True
    if a.rolle != "gast" or b.rolle != "gast":
        return False
    if a.reservierung_id and a.reservierung_id == b.reservierung_id:
        return True
    return "Gast" in (a.absender, b.absender)


def rang(fakt: str, rolle: str) -> int:
    if rolle in OBERSTE_ROLLEN:
        return OBERSTER_RANG
    return RANG.get(fakt, {}).get(rolle, 1)


def stand_berechnen(
    tagebuch: list[TagebuchEintrag],
) -> tuple[
    dict[tuple[str, str], str],
    dict[tuple[str, str], TagebuchEintrag],
    list[tuple[TagebuchEintrag, TagebuchEintrag]],
    dict[tuple[str, str], datetime],
]:
    """Stand, geltende Einträge, Widersprüche (bleibt, abgelehnt) und `seit` je (fakt, bezug)."""
    gruppen: dict[tuple[str, str], list[TagebuchEintrag]] = {}
    for eintrag in tagebuch:
        gruppen.setdefault((eintrag.fakt, eintrag.bezug), []).append(eintrag)

    stand: dict[tuple[str, str], str] = {}
    geltend: dict[tuple[str, str], TagebuchEintrag] = {}
    widersprueche: list[tuple[TagebuchEintrag, TagebuchEintrag]] = []
    seit: dict[tuple[str, str], datetime] = {}

    for schluessel, eintraege in gruppen.items():
        fakt = schluessel[0]
        aktuell: TagebuchEintrag | None = None
        offen: list[tuple[TagebuchEintrag, TagebuchEintrag]] = []
        for eintrag in sorted(eintraege, key=lambda e: (e.gemeldet_um, e.nr)):
            if aktuell is None:
                gilt = True
            elif eintrag.wert == aktuell.wert:
                gilt = rang(fakt, eintrag.rolle) > rang(fakt, aktuell.rolle)
            elif eintrag.rolle == aktuell.rolle and gleicher_absender(eintrag, aktuell):
                gilt = True
            elif ALARM.get(fakt) == eintrag.wert:
                gilt = True
            elif fakt not in RANG:
                gilt = True
            else:
                alt, neu = rang(fakt, aktuell.rolle), rang(fakt, eintrag.rolle)
                gilt = neu > alt
                if neu == alt:
                    offen.append((aktuell, eintrag))
            if gilt:
                if aktuell is None or aktuell.wert != eintrag.wert:
                    seit[schluessel] = eintrag.gemeldet_um
                aktuell = eintrag
                offen = []
        stand[schluessel] = aktuell.wert
        geltend[schluessel] = aktuell
        widersprueche.extend(offen)

    return stand, geltend, widersprueche, seit


def eintragen(v: Vorgang, m: Meldung, signal: Signal, gueltig: set[str] | None = None) -> Ergebnis:
    """Hängt die Meldung ans Tagebuch und rechnet den Stand neu."""
    if gueltig is not None and m.fakt not in gueltig and m.fakt not in IMMER_GUELTIG:
        return Ergebnis("ignoriert", f"{m.fakt}={m.wert}: Fakt ist im Workflow nicht vorgesehen")
    erlaubt = NUR_VON.get(m.fakt)
    if erlaubt is not None and signal.rolle not in erlaubt:
        return Ergebnis(
            "ignoriert",
            f"{m.fakt}={m.wert}: Rolle {signal.rolle} darf das nicht melden "
            f"(NUR_VON: {', '.join(sorted(erlaubt))})",
        )

    schluessel = (m.fakt, m.bezug)
    vorher_wert = v.stand.get(schluessel)
    vorher_geltend = v.geltend.get(schluessel)

    eintrag = TagebuchEintrag(
        nr=len(v.tagebuch) + 1,
        fakt=m.fakt,
        wert=m.wert,
        bezug=m.bezug,
        rolle=signal.rolle,
        absender=signal.absender,
        signal_id=signal.id,
        gemeldet_um=signal.zeit,
        gilt_ab=m.gilt_ab or signal.zeit,
        reservierung_id=signal.reservierung_id,
    )
    v.tagebuch.append(eintrag)
    v.stand, v.geltend, v.widersprueche, v.seit = stand_berechnen(v.tagebuch)

    jetzt_wert = v.stand.get(schluessel)
    beschreibung = f"{m.fakt}={m.wert} von {signal.absender} ({signal.rolle})"

    if m.fakt == "defekt" and vorher_wert == "nein" and jetzt_wert == "ja":
        v.runde += 1
        v.status = "offen"
        return Ergebnis("neue_runde", f"{beschreibung}: wieder defekt, Runde {v.runde}")

    gilt = v.geltend.get(schluessel) is eintrag
    if gilt:
        if (vorher_geltend is not None
                and vorher_geltend.rolle == eintrag.rolle
                and gleicher_absender(vorher_geltend, eintrag)
                and vorher_geltend.wert != eintrag.wert):
            return Ergebnis("korrektur", f"{beschreibung}: ersetzt eigene Meldung {vorher_geltend.wert}")
        return Ergebnis("uebernommen", f"{beschreibung}: gilt")
    if jetzt_wert == m.wert:
        return Ergebnis("uebernommen", f"{beschreibung}: bestätigt den geltenden Wert")
    for bleibt, abgelehnt in v.widersprueche:
        if abgelehnt is eintrag:
            return Ergebnis(
                "widerspruch",
                f"{beschreibung}: widerspricht {bleibt.absender} ({bleibt.wert}), Wert bleibt {bleibt.wert}",
            )
    return Ergebnis("ohne_wirkung", f"{beschreibung}: ohne Wirkung, es gilt {jetzt_wert}")
