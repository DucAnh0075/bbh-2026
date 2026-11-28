"""Kostenträger der Kostenkarte (Spec §30, §17.6).

Jede Zeile der Kostenkarte bekommt einen Träger: `arbio`, `eigentuemer`, `gast`,
`plattform` oder `hausverwaltung`. Reine Funktionen ohne Zustand; `k` ist der Kontext
(`k.vorgaenge`). Die Reihenfolge der Regeln ist die Rangfolge:

1. Gastschaden → Gast (Kaution oder Plattform klärt der Workflow, nicht diese Zuordnung).
2. Eigener Fehler (Auskunft, Inserat, vergessene Zusage) und Entscheidungen von Arbio
   selbst (Umzug, Storno, Entschädigung, Hotel, Wäscheservice) → Arbio.
3. Haustechnik (Haus-Vorgang oder Kind davon, Ursache bei der Hausverwaltung) → Hausverwaltung.
4. Reparatur → Eigentümer (bis zum Limit, darüber braucht es seine Zustimmung, das regelt das
   Ticket). Lehnt der Eigentümer ab, trägt Arbio vorläufig (`lead_objektbetreuung/kosten_klaeren`).
5. Sonst Arbio.
"""
from __future__ import annotations

ARBIO = "arbio"
EIGENTUEMER = "eigentuemer"
GAST = "gast"
PLATTFORM = "plattform"
HAUSVERWALTUNG = "hausverwaltung"
TRAEGER = (ARBIO, EIGENTUEMER, GAST, PLATTFORM, HAUSVERWALTUNG)

QUELLE = "Spec §30"

GASTSCHADEN_SYMPTOME = frozenset({"schaden_gast"})
EIGENER_FEHLER_FALLARTEN = frozenset({"wissenskonflikt", "zusage", "entschaedigung"})
ARBIO_WEGE = frozenset({"umzug", "storno", "entschaedigen", "hotel_nacht", "waesche_service"})
REPARATUR_WEGE = frozenset({"reparatur_jetzt", "reparatur_spaeter"})


def _verbunden(v, k):
    """Der Vorgang selbst und seine verknüpften Vorgänge (Ursache-Vorgang, Haus-Vorgang …)."""
    vorgaenge = getattr(k, "vorgaenge", None) or {}
    return [v] + [vorgaenge[i] for i in v.verknuepft if i in vorgaenge]


def eigentuemer_lehnt_ab(v, k) -> bool:
    """Hat der Eigentümer die Kosten abgelehnt (Fakt am Vorgang oder an einem verknüpften)?"""
    return any(o.wert("eigentuemer_lehnt_ab") == "ja" for o in _verbunden(v, k))


def ist_haustechnik(v, k) -> bool:
    return (v.umfang == "haus" or v.fallart == "gebaeude" or v.ursache is not None
            or v.wert("ursache_extern") == "hausverwaltung")


def traeger(v, k, posten: str = "", weg: str = "") -> str:
    """Träger für einen Posten (`posten`: Text der Kostenzeile, `weg`: Name des Wegs)."""
    if v.symptom in GASTSCHADEN_SYMPTOME:
        return GAST
    if v.fallart in EIGENER_FEHLER_FALLARTEN or weg in ARBIO_WEGE:
        return ARBIO
    if ist_haustechnik(v, k):
        return HAUSVERWALTUNG
    if weg in REPARATUR_WEGE or v.fallart in ("defekt", "ursache"):
        return ARBIO if eigentuemer_lehnt_ab(v, k) else EIGENTUEMER
    return ARBIO


def zuordnen(v, weg, k) -> tuple[tuple[str, str], ...]:
    """Träger je Zeile von `weg.kosten`, als `((Text der Zeile, Träger), …)`."""
    return tuple((text, traeger(v, k, text, weg.name)) for text, _betrag in weg.kosten)
