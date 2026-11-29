"""Einen Anruf ohne Sprachmodell durchspielen: Voice-Server mit echter Pipeline starten, dann ein Gespräch über die
echten Tools des Voice-Agents (Brücke -> Pipeline) einspielen. Die Oberfläche (/dashboard) zeigt die Mitschrift live
und wählt den Vorgang des Anrufs. Plan B für die Demo, wenn kein Netz oder kein Schlüssel für den echten Anruf da ist.

    cd voice-agent
    .venv/bin/python ../dashboard/scripts/anruf_simulieren.py            # Server auf :7860 und Anruf
    .venv/bin/python ../dashboard/scripts/anruf_simulieren.py --port 7870 --pause 3

Der Server läuft weiter, bis Strg+C. Telefonnummer und Buchung kommen zur Laufzeit aus dem Datenpaket
(Demo-Gast S06 aus app.server.DEMO_RESERVATIONS), nichts davon steht in dieser Datei.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
import time
from pathlib import Path

VOICE = Path(__file__).resolve().parents[2] / "voice-agent"
sys.path.insert(0, str(VOICE))
os.chdir(VOICE)
os.environ.setdefault("PIPELINE", "an")

# (Rolle, Text) des Gesprächs. Das Tool wird zwischen der zweiten und dritten Zeile gerufen.
GESPRAECH_DE = [
    ("agent", "Hallo, hier ist Arbio. Wie kann ich helfen?"),
    ("guest", "Hallo, bei uns kommt aus der Dusche nur kaltes Wasser, seit heute Morgen."),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--pause", type=float, default=2.5, help="Sekunden zwischen den Zeilen")
    ap.add_argument("--ohne-server", action="store_true", help="nur den Anruf, Server läuft schon in diesem Prozess")
    args = ap.parse_args()

    import uvicorn

    from app import server
    from app.brain import tools
    from app.cases import store
    from app.context import CallContext
    from app.sim import clock

    scenario, rid, sim_now = next(x for x in server.DEMO_RESERVATIONS if x[0] == "S06")
    clock.set_now(sim_now)
    if not args.ohne_server:
        t = threading.Thread(target=lambda: uvicorn.run(server.app, port=args.port, log_level="warning"), daemon=True)
        t.start()
        time.sleep(3)
        print(f"Server: http://localhost:{args.port}/dashboard  (PIPELINE={os.environ['PIPELINE']})")
        print("Oberfläche öffnen, dann Enter drücken, um den Anruf zu starten.")
        try:
            input()
        except EOFError:
            time.sleep(4)

    r = server.lookup_reservation(rid) or {}
    telefon = (r.get("guest") or {}).get("phone")
    ctx = CallContext(channel="phone", caller_number=telefon, language="de")
    store.watch_call(ctx)
    asyncio.run(tools.prepare_call(ctx))
    for rolle, text in GESPRAECH_DE:
        ctx.add_line(rolle, text)
        time.sleep(args.pause)
    ctx.add_line("tool", 'create_job {"kind": "repair", "title": "Dusche nur kalt"}')
    out = asyncio.run(tools.dispatch("create_job", {"kind": "repair", "title": "Shower has no hot water",
                                                     "details": "only cold water since this morning",
                                                     "priority": "high"}, ctx))
    # `say` im Tool-Ergebnis ist eine Anweisung an das Sprachmodell; hier formulieren wir den Satz selbst.
    plan = (out or {}).get("plan") or {} if isinstance(out, dict) else {}
    bis = plan.get("bis") or (out.get("due") if isinstance(out, dict) else None)
    weg = {"reparatur_jetzt": "Ein Handwerker kommt heute", "reparatur_spaeter": "Die Reparatur ist eingeplant",
           "umzug": "Wir bieten Ihnen eine andere freie Wohnung an"}.get(plan.get("weg"), "Wir kümmern uns darum")
    time.sleep(args.pause / 2)
    ctx.add_line("agent", f"Das tut mir leid. {weg}" + (f", ich melde mich bis {bis} Uhr." if bis else "."))
    time.sleep(args.pause)
    ctx.add_line("guest", "Super, danke!")
    time.sleep(args.pause / 2)
    ctx.add_line("agent", "Gern. Sie bekommen gleich eine Nachricht mit allen Details. Auf Wiederhören.")
    store.append_transcript(ctx)
    print(f"Anruf {ctx.call_id} fertig. Tool-Ergebnis: {out}")
    if not args.ohne_server:
        print("Server läuft weiter, Strg+C beendet.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
