"""Talk to the agent with the keyboard: same brain and tools as the phone, no audio, no ElevenLabs credits.

    .venv/Scripts/python scripts/text_chat.py --reservation rsv-198d6c3f0eda --sim-now 2026-11-28T23:50:00+01:00
    .venv/Scripts/python scripts/text_chat.py --phone "+49 171 39200 81" --lang de

Commands while chatting: /cases (cases and actions), /quit (end the call, save the transcript).
Open http://localhost:<port>/ops on the running server (or `python -m app.cases.api`) to watch along.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Text chat with the Arbio phone agent (no audio).")
    who = p.add_mutually_exclusive_group()
    who.add_argument("--phone", help="caller number, e.g. +447700900890 (identify_caller runs with it)")
    who.add_argument("--reservation", help="reservation id, e.g. rsv-20f03ee86992 (uses the guest's phone)")
    p.add_argument("--sim-now", help="simulated time, e.g. 2026-11-28T23:50:00+01:00 (default: SIM_NOW)")
    p.add_argument("--lang", help="start language (de, en, ...); default: guest's preferred language or en")
    p.add_argument("--model", help="Gemini model (default: LLM_MODEL)")
    p.add_argument("--verbose", action="store_true", help="print full tool results")
    return p.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    from app import textmode
    from app.config import settings
    from app.context import CallContext
    from app.sim import clock

    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is missing. Copy .env.example to .env in voice-agent/ and set GEMINI_API_KEY.")
        return 2
    if args.sim_now:
        clock.start_at(args.sim_now)

    phone, lang = args.phone, args.lang
    if args.reservation:
        info = textmode.reservation_caller(args.reservation)
        if not info:
            print(f"Reservation {args.reservation} not found in the data pack.")
            return 2
        phone = info["phone"]
        lang = lang or info["language"]
        print(f"Calling as {info['name']} ({args.reservation}, {info['unit_id']}).")

    ctx = CallContext(channel="text", caller_number=phone, language=(lang or "en")[:2])

    def show_tool(call: textmode.ToolCall) -> None:
        args_s = ", ".join(f"{k}={v!r}" for k, v in call.args.items())
        res = call.result
        if args.verbose:
            summary = textmode.short(res, 2000)
        elif "error" in res:
            summary = "ERROR " + textmode.short(res["error"], 120)
        else:
            summary = textmode.short(res, 140)
        print(f"   [tool] {call.name}({textmode.short(args_s, 120)}) -> {summary}")

    session = textmode.TextSession(ctx, phone=phone, model=args.model, on_tool=show_tool)
    print(f"sim time {clock.now_iso()} | model {session.model} | /cases, /quit\n")
    try:
        print(f"Agent: {await session.start()}")
        while True:
            try:
                line = input("You:   ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            if line in ("/quit", "/exit", "/q"):
                break
            if line == "/cases":
                print(textmode.format_cases())
                continue
            reply = await session.send(line)
            print(f"Agent: {reply}")
    finally:
        await session.end()
        print(f"\nTranscript saved: runtime/transcripts/{ctx.call_id}.json")
        print(textmode.format_cases([c for c in textmode.store.list_cases() if c["id"] in ctx.case_ids]))
    return 0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(asyncio.run(run(parse_args())))


if __name__ == "__main__":
    main()
