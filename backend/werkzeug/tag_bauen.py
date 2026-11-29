"""Baut `szenarien/paket/tag.json` („Ein Samstag“, Spec §34 `paket_tag`, Task 49) aus s01–s14.

Aufruf (in `backend/`, braucht das Paket nur für die Zeiten der Ereignisse):
    ARBIO_PACK_DIR=… python werkzeug/tag_bauen.py

Regeln:
- Vorlauf einmal, als erster Schritt.
- Jeder Schritt bekommt die Uhrzeit, zu der er im Einzel-Szenario läuft (Uhr des Szenarios:
  `max(bisher, Zeit des Schritts)`, Prüfpunkte ohne Zeit erben sie). Sortiert wird stabil nach
  (Zeit, Situation, Position): die Reihenfolge innerhalb einer Situation bleibt erhalten.
- Doppelte Ereignisse einmal (`DOPPELT`), Prüfpunkte mit Präfix `TAG:`, `offen` bleibt mit Grund.
- Querwirkungs-Prüfpunkte (`QUER`) stehen am Ende.

Es wird kein Paketinhalt geschrieben: die Schritte sind die der Einzel-Szenarien.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import eingang, szenario  # noqa: E402

PAKET = Path(__file__).resolve().parent.parent / "szenarien" / "paket"
ZIEL = PAKET / "tag.json"

# (Datei, Position ab 1) der Schritte, die eine andere Situation schon einliefert.
DOPPELT = {
    ("s04", 2): "Wartungsmail Heizung: schon aus s02 (gleiche Mail, gleiches Verständnis)",
    ("s10", 6): "S07#2 (neue Buchung S10): schon aus s07",
    ("s11", 14): "S07#2 (neue Buchung S10): schon aus s07",
}

QUER = [
    {"pruefe": {"id": "TAG:QUER#S11-S07#2", "ausdruck": {"eines": [
        {"protokoll": {"enthaelt": "weil Hold", "art": "IGNORIERT"}},
        {"kein": {"ticket": {"schluessel_beginnt": "zentrale_planung/hold/", "wohnung": "S10",
                             "res": "S11"}}}]}}},
    {"pruefe": {"id": "TAG:QUER#BEDINGT", "ausdruck": {"alle": [
        {"protokoll": {"art": "SZENARIO", "enthaelt": "S05#10 übersprungen"}},
        {"protokoll": {"art": "SZENARIO", "enthaelt": "S08#5 übersprungen"}}
    ]}}},
    {"pruefe": {"id": "TAG:QUER#GEHEIM", "ausdruck": {"geheim_sauber": {}}}},
]


def _art(schritt: dict) -> str:
    for k in ("vorlauf", "pruefe", "paket", "verlauf", "mail", "kalender", "plan", "fakt",
              "erledigt", "freigeben", "ablehnen", "uhr", "text"):
        if k in schritt:
            return k
    return "?"


def bauen(quer: list[dict] | None = None) -> dict:
    eintraege = []
    welt = None
    for n in range(1, 15):
        name = f"s{n:02d}"
        sz = json.loads((PAKET / f"{name}.json").read_text(encoding="utf-8"))
        if welt is None:
            welt = szenario.pipeline_fuer(sz, "paket").welt
            start = sz["start"]
        uhr = eingang._zeit(sz["start"])
        for pos, schritt in enumerate(sz["schritte"], start=1):
            zeit = szenario.schritt_zeit(schritt, welt)
            if zeit is not None and zeit > uhr:
                uhr = zeit
            if schritt.get("vorlauf") or (name, pos) in DOPPELT:
                continue
            s = dict(schritt)
            if "pruefe" in s:
                s["pruefe"] = dict(s["pruefe"], id="TAG:" + s["pruefe"]["id"])
                if "zeit" not in s:   # Prüfpunkt erst zur Uhr seines Szenarios
                    s["zeit"] = uhr.strftime("%Y-%m-%dT%H:%M")
            s["herkunft"] = f"{name}#{pos}"
            eintraege.append((uhr, n, pos, s))
    eintraege.sort(key=lambda e: (e[0], e[1], e[2]))
    schritte = [{"vorlauf": True, "titel": "Vorlauf (einmal für alle Situationen)"}]
    schritte += [s for *_, s in eintraege]
    for q in quer if quer is not None else QUER:
        schritte.append({k: v for k, v in q.items() if v is not None})
    return {
        "name": "tag",
        "beschreibung": "Ein Samstag: alle Schritte aus s01–s14 zeitlich sortiert auf einer Pipeline, "
                        "Vorlauf einmal, doppelte Ereignisse einmal, Prüfpunkte mit Präfix TAG: "
                        "(gebaut von werkzeug/tag_bauen.py).",
        "start": start,
        "stufe2": True,
        "schritte": schritte,
    }


if __name__ == "__main__":
    sz = bauen()
    ZIEL.write_text(json.dumps(sz, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{ZIEL.name}: {len(sz['schritte'])} Schritte, "
          f"{sum('pruefe' in s for s in sz['schritte'])} Prüfpunkte")
