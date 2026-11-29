"""Task 49: Pitch-Zahlenleiste für „Ein Samstag“ (Spec §35).

Aufruf (in `backend/`):
    ARBIO_PACK_DIR=… .venv/bin/python werkzeug/pitch.py [--szenario paket/tag] [--welt paket]

Druckt ausschließlich aggregierte Kennzahlen (keine privaten Namen, Texte oder Codes).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import praedikat, szenario  # noqa: E402
from pipeline.einstellungen import REPO  # noqa: E402


def kennzahlen(szenario_name: str = "paket/tag", welt_name: str = "paket") -> dict:
    datei = REPO / "szenarien" / f"{szenario_name}.json"
    sz = json.loads(datei.read_text(encoding="utf-8"))
    p = szenario.pipeline_fuer(sz, welt_name)
    szenario.abspielen(sz, p)

    arten = Counter(z.art for z in p.protokoll.zeilen)
    tickets_alle = [t for v in p.vorgaenge.values() for t in v.tickets.values()]
    ticket_status = Counter(t.status for t in tickets_alle)
    entscheidungen = Counter(
        f"{t.freigabe_bei or t.soll.abteilung}/{t.soll.aktion}"
        for t in tickets_alle if t.status == "wartet_freigabe"
    )
    offen_marker = {s["pruefe"]["id"] for s in sz.get("schritte", []) if "pruefe" in s and s.get("offen")}
    pruef_gruen = sum(1 for pid, (ok, _) in p.pruefpunkte.items() if ok)
    pruef_aktiv_gruen = sum(1 for pid, (ok, _) in p.pruefpunkte.items() if ok and pid not in offen_marker)
    pruef_aktiv = sum(1 for pid in p.pruefpunkte if pid not in offen_marker)
    sauber, _ = praedikat.pruefen({"geheim_sauber": {}}, p, p.welt)

    return {
        "szenario": szenario_name,
        "welt": welt_name,
        "vorgaenge": len(p.vorgaenge),
        "vorgaenge_erledigt": sum(1 for v in p.vorgaenge.values() if v.status == "erledigt"),
        "waechter_funde": arten["WAECHTER"],
        "tickets_angelegt": arten["NEU"],
        "tickets_geaendert": arten["GEÄNDERT"],
        "tickets_zurueckgezogen": arten["ZURÜCK"],
        "gegenbuchungen": arten["GEGENZUG"],
        "nachrichten": arten["NACHRICHT"],
        "ticket_status": dict(sorted(ticket_status.items())),
        "offene_entscheidungen": sum(entscheidungen.values()),
        "entscheidungen_nach_art": dict(sorted(entscheidungen.items())),
        "protokoll_zeilen": len(p.protokoll.zeilen),
        "pruefpunkte_gruen": pruef_gruen,
        "pruefpunkte_aktiv": f"{pruef_aktiv_gruen}/{pruef_aktiv}",
        "pruefpunkte_gesamt": len(p.pruefpunkte),
        "geheim_sauber": sauber,
    }


def formatieren(k: dict) -> str:
    zeilen = [
        f"=== ArbioOS Pitch-Zahlenleiste ({k['szenario']}, Welt: {k['welt']}) ===",
        f"  Vorgänge gesamt:           {k['vorgaenge']} (davon erledigt: {k['vorgaenge_erledigt']})",
        f"  Wächter-Funde vor Meldung: {k['waechter_funde']}",
        f"  Tickets angelegt (NEU):    {k['tickets_angelegt']}",
        f"  Tickets geändert:          {k['tickets_geaendert']}",
        f"  Tickets zurückgezogen:     {k['tickets_zurueckgezogen']}",
        f"  Gegenbuchungen:            {k['gegenbuchungen']}",
        f"  Gastnachrichten gesendet:  {k['nachrichten']}",
        f"  Offene Entscheidungen:     {k['offene_entscheidungen']}",
    ]
    for art, n in k["entscheidungen_nach_art"].items():
        zeilen.append(f"    - {art}: {n}")
    zeilen += [
        f"  Protokollzeilen:           {k['protokoll_zeilen']}",
        f"  Prüfpunkte grün:           {k['pruefpunkte_gruen']}/{k['pruefpunkte_gesamt']} (aktiv: {k['pruefpunkte_aktiv']})",
        f"  Geheimnisse sauber:        {'JA' if k['geheim_sauber'] else 'NEIN'}",
    ]
    return "\n".join(zeilen)


def main() -> None:
    parser = argparse.ArgumentParser(description="Pitch-Zahlenleiste für ein Szenario")
    parser.add_argument("--szenario", default="paket/tag")
    parser.add_argument("--welt", default="paket")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    k = kennzahlen(args.szenario, args.welt)
    print(json.dumps(k, ensure_ascii=False, indent=2) if args.json else formatieren(k))


if __name__ == "__main__":
    main()
