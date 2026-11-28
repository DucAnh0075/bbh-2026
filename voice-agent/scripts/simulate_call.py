"""Play a guest call against the live dashboard without a phone, audio or LLM. Owner: Team A.

The script does what the pipeline does during a real call: it announces the call, streams the transcript lines and
runs Team B's real tools (simulated outbound, nothing is dialled or texted). The voice server picks the events up
from runtime/events.jsonl, so an open http://localhost:7860/dashboard shows the call live.

    .venv\\Scripts\\python scripts\\simulate_call.py            # S06 Hoffmann, smoke detector
    .venv\\Scripts\\python scripts\\simulate_call.py --fast     # no pauses
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.brain.tools import dispatch  # noqa: E402
from app.cases import store  # noqa: E402
from app.context import CallContext  # noqa: E402
from app.sim import clock  # noqa: E402

# (role, text) for spoken lines, ("tool", name, args) for tool calls. Facts from the data pack (S06, Top 7 Wien).
S06 = [
    ("agent", "Arbio, guten Tag, Herr Hoffmann. Wie kann ich Ihnen helfen?"),
    ("guest", "Hallo, bei uns im Kinderzimmer piept seit heute Nacht der Rauchmelder, alle paar Minuten."),
    ("tool", "get_stay_context", {}),
    ("tool", "search_knowledge", {"query": "Rauchmelder piept"}),
    ("agent", "Das tut mir leid, das ist nervig mit Kindern. Das kurze Piepen heißt meist: Batterie leer. "
              "Ich schicke heute jemanden, der den Melder tauscht."),
    ("tool", "create_case", {"type": "smoke_detector", "priority": "high",
                             "summary": "Rauchmelder im Kinderzimmer piept, Familie mit Kindern"}),
    ("tool", "create_job", {"kind": "smoke_detector", "title": "Rauchmelder Kinderzimmer tauschen, Top 7",
                            "priority": "high"}),
    ("guest", "Danke. Können wir wegen der kurzen Nacht etwas später auschecken?"),
    ("tool", "move_cleaning", {"new_time": "12:00", "reason": "late check-out"}),
    ("tool", "offer_goodwill", {"kind": "late_checkout", "time": "12:00", "reason": "smoke detector"}),
    ("agent", "Ja, gerne. Sie können bis 12 Uhr bleiben, die Reinigung habe ich verschoben."),
    ("guest", "Super, vielen Dank!"),
    ("tool", "confirm_resolution", {"fix_confirmed": False, "guest_confirmed": True,
                                    "summary": "Techniker tauscht den Melder, Late Check-out 12:00"}),
    ("agent", "Gern geschehen. Einen schönen Tag noch!"),
]


async def play(script: list[tuple], phone: str, now: str, pause: float) -> None:
    clock.set_now(now)
    ctx = CallContext(channel="phone", caller_number=phone)
    await dispatch("identify_caller", {"phone": phone}, ctx)
    store.watch_call(ctx)  # call_started with guest + apartment, then every add_line goes to the dashboard
    print(f"call {ctx.call_id}: {ctx.guest_name} ({ctx.reservation_id})")
    for step in script:
        await asyncio.sleep(pause)
        if step[0] == "tool":
            _, name, args = step
            ctx.add_line("tool", f"{name} {json.dumps(args, ensure_ascii=False)}")
            res = await dispatch(name, args, ctx)
            print(f"  tool {name} -> {json.dumps(res, ensure_ascii=False)[:120]}")
        else:
            ctx.add_line(step[0], step[1])
            print(f"  {step[0]}: {step[1]}")
    await asyncio.sleep(pause)
    store.append_transcript(ctx)  # = call ended
    print("call ended")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fast", action="store_true", help="no pauses between steps")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between steps (default 2)")
    a = ap.parse_args()
    asyncio.run(play(S06, "+49 171 39200 81", "2026-11-28T10:12:00+01:00", 0.0 if a.fast else a.pause))


if __name__ == "__main__":
    main()
