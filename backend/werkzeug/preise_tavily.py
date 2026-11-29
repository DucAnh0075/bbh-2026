"""Marktpreise für Kaufteile live über Tavily holen.

    TAVILY_API_KEY=tvly-... python werkzeug/preise_tavily.py

Schreibt `beispieldaten/preise_live.json` mit Preis und Quellen je Teil. Die Pipeline
nimmt die Werte nur mit `PREISE_LIVE=an`; sonst gilt weiter `preise.json`.
Nur Standardbibliothek, damit kein neues Paket nötig ist.
"""
import json
import os
import re
import statistics
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ZIEL = REPO / "beispieldaten" / "preise_live.json"

# Schlüssel aus preise.json → Suchanfrage und plausibler Bereich in EUR.
# Interne Sätze (anfahrt, zuschlag, spaet_checkout_stunde, waesche_service) bleiben fest.
TEILE = {
    "Mischbatterie": ("Einhebel Mischbatterie Küche Preis kaufen", 30, 400),
    "Fernseher": ("Fernseher 43 Zoll Smart TV Preis kaufen", 150, 1500),
    "Heizlüfter": ("Heizlüfter 2000W Preis kaufen", 15, 200),
    "High chair": ("Hochstuhl Baby Preis kaufen", 15, 300),
    "hotel_nacht": ("Hotel Berlin Mitte Preis pro Nacht Doppelzimmer", 50, 500),
}

_PREIS = re.compile(r"(?:€\s?(?<![\d.,])(\d{1,4}(?:[.,]\d{2})?)|(?<![\d.,])(\d{1,4}(?:[.,]\d{2})?)\s?(?:€|EUR|Euro))")


def preise_im_text(text: str, unten: float, oben: float) -> list[float]:
    """Alle EUR-Beträge im Text, die im plausiblen Bereich liegen."""
    werte = []
    for a, b in _PREIS.findall(text or ""):
        try:
            wert = float((a or b).replace(",", "."))
        except ValueError:
            continue
        if unten <= wert <= oben:
            werte.append(wert)
    return werte


def auswerten(antwort: dict, unten: float, oben: float) -> dict | None:
    """Median aller gefundenen Preise aus Tavily-Antwort und Treffern, mit Quellen."""
    werte = preise_im_text(antwort.get("answer") or "", unten, oben)
    quellen = []
    for r in antwort.get("results") or []:
        gefunden = preise_im_text(r.get("content") or "", unten, oben)
        if gefunden:
            werte += gefunden
            quellen.append(r.get("url"))
    if not werte:
        return None
    return {"eur": round(statistics.median(werte), 2), "treffer": len(werte),
            "quellen": quellen[:3]}


def suchen(query: str, key: str) -> dict:
    anfrage = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps({"query": query, "include_answer": "basic", "max_results": 5,
                         "country": "germany"}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(anfrage, timeout=30) as antwort:
        return json.load(antwort)


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(REPO / ".env", override=False)
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        print("TAVILY_API_KEY fehlt", file=sys.stderr)
        return 1
    ergebnis = {"_stand": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "_quelle": "Tavily Search"}
    for teil, (query, unten, oben) in TEILE.items():
        try:
            preis = auswerten(suchen(query, key), unten, oben)
        except Exception as fehler:  # ein Teil darf scheitern, die anderen nicht
            print(f"{teil}: Fehler {fehler}", file=sys.stderr)
            continue
        if preis is None:
            print(f"{teil}: kein Preis gefunden")
            continue
        ergebnis[teil] = preis
        print(f"{teil}: {preis['eur']:.2f} EUR aus {preis['treffer']} Treffern")
    ZIEL.write_text(json.dumps(ergebnis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"geschrieben: {ZIEL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
