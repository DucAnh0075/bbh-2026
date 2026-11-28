"""`python -m pipeline live [--welt mini|paket] [--start ISO]` und
`python -m pipeline szenario <name> [--welt mini|paket] [--schritt]` (Spec §12)."""
from __future__ import annotations

import argparse
import dataclasses
import sys
from datetime import datetime

from pipeline import einstellungen as einstellungen_modul
from pipeline import kern, sichten
from pipeline.einstellungen import TZ
from pipeline.ki import KeineKI
from pipeline.konsole import Konsole, schleife

START = "2026-12-03T08:00"


def _ki(einstellungen, welt):
    """GeminiKI, wenn es sie gibt und ein Schlüssel da ist; sonst KeineKI."""
    if not einstellungen.gemini_key:
        return KeineKI()
    try:
        from pipeline.gemini import GeminiKI  # noqa: PLC0415
    except ImportError:
        return KeineKI()
    return GeminiKI(einstellungen, welt)


def _start(text: str) -> datetime:
    zeit = datetime.fromisoformat(text)
    return zeit.replace(tzinfo=TZ) if zeit.tzinfo is None else zeit.astimezone(TZ)


def live(welt: str, start: str) -> int:
    einst = einstellungen_modul.laden()
    p = kern.bauen(welt, _start(start), einstellungen=einst, ki=KeineKI())
    # R19: live spielt ab, wenn es eine Aufzeichnung gibt, und ruft sonst live auf und speichert.
    p.ki = _ki(dataclasses.replace(einst, gemini_modus="aufnehmen"), p.welt)
    print(f"KI: {type(p.ki).__name__}")
    schleife(p)
    return 0


def szenario_abspielen(name: str, welt: str, schritt: bool) -> int:
    try:
        from pipeline import szenario  # noqa: PLC0415  (Task 14, nur zur Laufzeit)
    except ImportError:
        print("pipeline.szenario fehlt noch (Task 14): Szenarien lassen sich noch nicht abspielen.")
        return 1
    einst = einstellungen_modul.laden()
    sz = szenario.laden(name)
    p = szenario.pipeline_fuer(sz, welt, ki=KeineKI())
    p.ki = _ki(einst, p.welt)                       # szenario behält den Modus aus .env (R19)
    k = Konsole(p)
    print(f"Szenario {sz.get('name', name)}: {sz.get('beschreibung', '')}  (KI: {type(p.ki).__name__})")

    def nach_schritt(s: dict, zeilen) -> None:
        print()
        print("=" * 78)
        print(s.get("titel") or f"Schritt {s.get('zeit', '')}")
        print("=" * 78)
        for z in zeilen:
            print(p.protokoll.als_text(z))
        beruehrt = []
        for z in zeilen:
            if z.vorgang_id is not None and z.vorgang_id not in beruehrt and z.vorgang_id in p.vorgaenge:
                beruehrt.append(z.vorgang_id)
        for vid in beruehrt:
            print()
            print(k.baum_von(vid))
        if schritt:
            try:
                input("\n[Enter] weiter ")
            except EOFError:
                pass

    szenario.abspielen(sz, p, nach_schritt)
    print()
    print(sichten.finanzen(p.finanzbuch))
    print()
    print(sichten.lager(p.lager))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    unter = parser.add_subparsers(dest="befehl", required=True)
    a = unter.add_parser("live", help="Live-Konsole")
    a.add_argument("--welt", choices=["mini", "paket"], default="mini")
    a.add_argument("--start", default=START)
    b = unter.add_parser("szenario", help="Szenario abspielen")
    b.add_argument("name")
    b.add_argument("--welt", choices=["mini", "paket"], default="mini")
    b.add_argument("--schritt", action="store_true")
    args = parser.parse_args(argv)
    if args.befehl == "live":
        return live(args.welt, args.start)
    return szenario_abspielen(args.name, args.welt, args.schritt)


if __name__ == "__main__":
    sys.exit(main())
