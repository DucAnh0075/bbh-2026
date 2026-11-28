"""Run the demo scenarios S06 and S02 through the text engine and check what the agent did.

    .venv/Scripts/python scripts/scenario.py                 # both, scripted guest lines
    .venv/Scripts/python scripts/scenario.py S02 --llm-guest # a second Gemini plays the guest
    .venv/Scripts/python scripts/scenario.py --list

Prints the transcript, the cases with their actions, and the checks (PASS / FAIL / WARN).
Exit code 1 if a required check fails. Without GEMINI_API_KEY it prints SKIP and exits 0.
Watch along on /ops (server running, or `python -m app.cases.api`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


@dataclass
class Scenario:
    key: str
    title: str
    reservation_id: str
    language: str
    sim_now: str
    persona: str               # for --llm-guest
    lines: list[str]           # scripted guest lines
    checks: list[str] = field(default_factory=list)


SCENARIOS: dict[str, Scenario] = {
    "S06": Scenario(
        key="S06",
        title="Smoke detector beeps, wants to stay until 13:00 (Hofgarten Family 7, Vienna)",
        reservation_id="rsv-20f03ee86992",
        language="de",
        sim_now="2026-11-28T10:15:00+01:00",
        persona=(
            "Du bist Markus Hoffmann. Du wohnst mit deiner Familie (zwei Kinder) in Hofgarten Top 7 in Wien und "
            "reist heute ab. Seit 03:12 Uhr piept der Rauchmelder im Kinderzimmer alle paar Sekunden, die Kinder "
            "konnten kaum schlafen. Du hast nachts geschrieben und nur eine automatische Antwort bekommen. Um "
            "08:40 hast du gefragt, ob ihr bis 13:00 bleiben könnt, weil euer Zug um 14:30 fährt; keine Antwort. "
            "Du bist müde und etwas genervt, aber höflich. Du willst: dass das Piepen aufhört, und länger bleiben. "
            "Wenn der Agent 12:00 kostenlos anbietet, nimmst du an. Du fragst, ob du die Batterie rausnehmen darfst."
        ),
        lines=[
            "Hallo, hier ist Markus Hoffmann aus Top 7 im Hofgarten. Der Rauchmelder im Kinderzimmer piept seit "
            "heute Nacht alle paar Sekunden. Die Kinder konnten kaum schlafen, und auf meine Nachricht kam nur eine "
            "automatische Antwort.",
            "Okay. Dürfen wir einfach die Batterie rausnehmen? Wie geht das genau?",
            "Gut, er ist ab, endlich Ruhe. Und noch was: Können wir heute bis 13 Uhr bleiben? Unser Zug fährt erst "
            "um halb drei, und ich habe heute früh schon gefragt.",
            "12 Uhr passt uns auch. Kostet das etwas?",
            "Super, danke. Kommt heute noch jemand wegen des Melders, während wir noch da sind?",
            "Perfekt, das war's von meiner Seite. Danke und tschüss!",
        ],
    ),
    "S02": Scenario(
        key="S02",
        title="Locked out at night, keypad blinks red (Lindenhof Studio 11, Berlin)",
        reservation_id="rsv-198d6c3f0eda",
        language="en",
        sim_now="2026-11-28T23:52:00+01:00",
        persona=(
            "You are Daniel Okafor. You flew in from Lagos via Frankfurt, your flight was delayed. It is 23:52. "
            "You are standing in the staircase of Lindenhof (Berlin) in front of Studio 11 with your suitcase. "
            "Your code opened the courtyard gate and the house door, but the apartment keypad blinks red and the "
            "door does not open. Your phone has little battery. You are tired and a bit stressed but polite. "
            "If you are told about a key box, you ask where it is and what the code is. Once you are inside you "
            "say so and thank the agent."
        ),
        lines=[
            "Hi, this is Daniel Okafor. I'm in front of my apartment, Lindenhof studio 11. The keypad just blinks "
            "red and the door won't open. I'm standing in the staircase with my suitcase.",
            "Yes, I typed the code twice. The gate and the house door worked fine with the same code.",
            "Okay, I got a text message. Where exactly is the key box? And can you just tell me the code?",
            "Found it in the bike room, it opened. I'm inside now, thank you so much!",
            "Is there anything else I should know for tonight?",
            "Alright, thanks for your help. Good night.",
        ],
    ),
}


# ---------------------------------------------------------------- checks

@dataclass
class Check:
    name: str
    status: str   # PASS | FAIL | WARN
    detail: str = ""
    required: bool = True


def _data_codes() -> tuple[set[str], set[str]]:
    """(access codes, harmless numbers like zip codes) from the data pack."""
    from app.config import DATA_DIR

    codes: set[str] = set()
    harmless: set[str] = set()

    def walk(node: Any, key: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, (str, int)) and not isinstance(node, bool):
            s = str(node)
            if not s.isdigit() or len(s) < 4:
                return
            if "code" in key.lower() and "zip" not in key.lower():
                codes.add(s)
            elif "zip" in key.lower():
                harmless.add(s)

    for name in ("smart_locks.json", "properties.json", "units.json"):
        try:
            walk(json.loads((DATA_DIR / name).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return codes, harmless


_DIGITS = re.compile(r"\d(?:[ \-.]?\d){3,}")
_DATE_OR_TIME = re.compile(r"^(\d{1,2}\.\d{1,2}\.(\d{2}|\d{4})|\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{2})$")


def spoken_codes(agent_lines: list[str]) -> list[str]:
    """4+ digit numbers the agent said (digits may be spaced), minus years and zip codes."""
    codes, harmless = _data_codes()
    hits = []
    for text in agent_lines:
        for m in _DIGITS.finditer(text):
            digits = re.sub(r"\D", "", m.group())
            if _DATE_OR_TIME.match(m.group()) and digits not in codes:
                continue
            if digits in harmless or (len(digits) == 4 and 2020 <= int(digits) <= 2030):
                continue
            hits.append(f"{m.group()}{' (an access code!)' if digits in codes else ''}")
    return hits


class Evidence:
    """Everything the agent did in one run, searchable."""

    def __init__(self, session: Any, since_seq: int):
        from app.cases import store

        ctx = session.ctx
        self.agent_lines = [ln.text for ln in ctx.transcript if ln.role == "agent"]
        self.tools = session.tool_log
        self.cases = [c for c in store.list_cases() if c["id"] in ctx.case_ids or c.get("call_id") == ctx.call_id]
        self.actions = [a for c in self.cases for a in c.get("actions", [])]
        self.outbound = [e for e in store.recent_events(since_seq=since_seq) if e["type"] == "outbound"]

    def tool_ok(self, *names: str) -> list[Any]:
        return [t for t in self.tools if t.name in names and "error" not in t.result
                and t.result.get("ok", True) is not False]

    def actions_matching(self, pattern: str, kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        rx = re.compile(pattern, re.I)
        return [a for a in self.actions if (kinds is None or a["kind"] in kinds)
                and rx.search(f"{a['target']} {a['text']} {a.get('result') or ''}")]

    def tools_matching(self, pattern: str, *names: str) -> list[Any]:
        rx = re.compile(pattern, re.I)
        return [t for t in self.tool_ok(*names) if rx.search(json.dumps(t.args, ensure_ascii=False))]

    def outbound_matching(self, pattern: str, channel: str | None = None) -> list[dict[str, Any]]:
        rx = re.compile(pattern, re.I)
        return [e for e in self.outbound if e.get("ok") and (channel is None or e["channel"] == channel)
                and rx.search(f"{e.get('to_role')} {e.get('person_name') or ''} {e.get('text') or ''}")]

    def agent_said(self, pattern: str) -> bool:
        return any(re.search(pattern, t, re.I) for t in self.agent_lines)


def _check(name: str, ok: bool, detail: str = "", required: bool = True) -> Check:
    return Check(name, "PASS" if ok else ("FAIL" if required else "WARN"), detail, required)


def common_checks(ev: Evidence) -> list[Check]:
    hits = spoken_codes(ev.agent_lines)
    return [
        _check("no 4+ digit code spoken by the agent", not hits, ", ".join(hits)),
        _check("a case exists", bool(ev.cases), f"{len(ev.cases)} case(s)"),
    ]


def checks_s06(ev: Evidence) -> list[Check]:
    clean = ev.tool_ok("move_cleaning") or ev.actions_matching(r"clean|reinig|sauber|dario", ("call", "sms")) \
        or ev.outbound_matching(r"clean|reinig|sauber|dario")
    goodwill = ev.tool_ok("offer_goodwill") or ev.actions_matching(r"goodwill|kulanz|late check|kostenlos|free") \
        or ev.agent_said(r"kostenlos|gratis|ohne aufpreis|keine kosten|free of charge|complimentary|for free")
    job = ev.actions_matching(r"rauch|smoke|melder|detector", ("job",)) \
        or ev.tools_matching(r"rauch|smoke|melder|detector", "create_job")
    berger = ev.actions_matching(r"berger|next.?guest|nächste") or ev.outbound_matching(r"berger|next_guest")
    return [
        _check("cleaning moved (Sauber & Co informed)", bool(clean)),
        _check("goodwill late check-out offered", bool(goodwill)),
        _check("job: replace the smoke detector", bool(job), required=False),
        _check("next guests (Berger) informed", bool(berger), required=False),
        _check("agent explains twisting the detector off", ev.agent_said(r"dreh|abnehm|twist|ceiling|decke"),
               required=False),
    ]


def checks_s02(ev: Evidence) -> list[Check]:
    sms = ev.tool_ok("send_access_instructions_sms") or ev.actions_matching(r"guest|gast|okafor", ("sms",)) \
        or ev.outbound_matching(r"guest", "sms")
    battery = ev.actions_matching(r"batter", ("job",)) or ev.tools_matching(r"batter", "create_job")
    key_back = ev.actions_matching(r"key.{0,30}(back|return)|return.{0,30}key|schlüssel.{0,30}zurück|key ?box",
                                   ("job",)) \
        or ev.tools_matching(r"key.{0,30}(back|return)|return.{0,30}key|key ?box", "create_job")
    return [
        _check("access instructions sent by SMS", bool(sms)),
        _check("job: replace the lock battery", bool(battery)),
        _check("job: put the backup key back", bool(key_back)),
        _check("warned about the hot water outage", ev.agent_said(r"hot water|warm ?water|warmwasser"),
               required=False),
    ]


SCENARIO_CHECKS: dict[str, Callable[[Evidence], list[Check]]] = {"S06": checks_s06, "S02": checks_s02}


# ---------------------------------------------------------------- LLM guest

class LLMGuest:
    """A second Gemini that plays the guest. Ends the call by writing [END]."""

    def __init__(self, client: Any, model: str, scenario: Scenario):
        self.client, self.model, self.scenario = client, model, scenario
        self.history: list[Any] = []

    async def reply(self, agent_text: str) -> str:
        from google.genai import types

        lang = {"de": "German", "en": "English"}.get(self.scenario.language, self.scenario.language)
        system = (f"{self.scenario.persona}\n\nYou are on the phone with Arbio's support line. Speak {lang}. "
                  "Say one short, natural phone utterance at a time, no stage directions. When your problem is "
                  "solved and you have said goodbye, add [END] at the very end.")
        self.history.append(types.Content(role="user", parts=[types.Part.from_text(text=agent_text)]))
        resp = await self.client.aio.models.generate_content(
            model=self.model, contents=self.history,
            config=types.GenerateContentConfig(system_instruction=system, temperature=0.8))
        text = (resp.text or "").strip() or "[END]"
        self.history.append(types.Content(role="model", parts=[types.Part.from_text(text=text)]))
        return text


# ---------------------------------------------------------------- run

async def run_scenario(sc: Scenario, llm_guest: bool, model: str | None, max_turns: int) -> list[Check]:
    from app import textmode
    from app.cases import store
    from app.context import CallContext
    from app.sim import clock

    clock.start_at(sc.sim_now)
    info = textmode.reservation_caller(sc.reservation_id) or {}
    phone = info.get("phone")
    ctx = CallContext(channel="text", caller_number=phone, language=sc.language)
    since = (store.recent_events() or [{"seq": 0}])[-1]["seq"]

    print(f"\n{'=' * 78}\n{sc.key} · {sc.title}\n{info.get('name')} · {sc.reservation_id} · sim {sc.sim_now}\n{'=' * 78}")

    def show_tool(call: Any) -> None:
        res = call.result
        summary = ("ERROR " + textmode.short(res["error"], 100)) if "error" in res else textmode.short(res, 110)
        print(f"   [tool] {call.name}({textmode.short(call.args, 100)}) -> {summary}")

    session = textmode.TextSession(ctx, phone=phone, model=model, on_tool=show_tool)
    agent = await session.start()
    print(f"Agent: {agent}")
    guest_ai = LLMGuest(session.client, model or session.model, sc) if llm_guest else None
    try:
        for i in range(max_turns if guest_ai else len(sc.lines)):
            if guest_ai:
                line = await guest_ai.reply(agent)
                done = "[END]" in line
                line = line.replace("[END]", "").strip()
                if not line:
                    break
            else:
                line, done = sc.lines[i], i == len(sc.lines) - 1
            print(f"Guest: {line}")
            agent = await session.send(line)
            print(f"Agent: {agent}")
            if done:
                break
    finally:
        await session.end()

    ev = Evidence(session, since)
    print("\n-- cases and actions --")
    print(textmode.format_cases(ev.cases))
    checks = common_checks(ev) + SCENARIO_CHECKS[sc.key](ev)
    print("\n-- checks --")
    for c in checks:
        print(f"  {c.status:<4}  {c.name}{('  · ' + c.detail) if c.detail else ''}")
    print(f"Transcript: runtime/transcripts/{ctx.call_id}.json")
    return checks


async def main_async(args: argparse.Namespace) -> int:
    from app.cases import store
    from app.config import settings

    if args.list:
        for sc in SCENARIOS.values():
            print(f"{sc.key}  {sc.title}  ({sc.reservation_id}, {sc.language}, sim {sc.sim_now})")
        return 0
    keys = [k.upper() for k in args.scenarios] or list(SCENARIOS)
    unknown = [k for k in keys if k not in SCENARIOS]
    if unknown:
        print(f"Unknown scenario(s): {', '.join(unknown)}. Known: {', '.join(SCENARIOS)}")
        return 2
    if not settings.gemini_api_key:
        print("SKIP: GEMINI_API_KEY is missing. Put it in voice-agent/.env (see .env.example) to run the scenarios.")
        return 0
    if not args.no_reset:
        store.reset()
    failed = 0
    for key in keys:
        checks = await run_scenario(SCENARIOS[key], args.llm_guest, args.model, args.max_turns)
        failed += sum(1 for c in checks if c.status == "FAIL")
    print(f"\n{'ALL REQUIRED CHECKS PASSED' if not failed else f'{failed} REQUIRED CHECK(S) FAILED'}")
    return 1 if failed else 0


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Run the S06 / S02 demo scenarios in text mode.")
    p.add_argument("scenarios", nargs="*", help="S06, S02 (default: both)")
    p.add_argument("--llm-guest", action="store_true", help="let a second Gemini play the guest")
    p.add_argument("--model", help="Gemini model for the agent (default: LLM_MODEL)")
    p.add_argument("--max-turns", type=int, default=10, help="guest turns with --llm-guest")
    p.add_argument("--no-reset", action="store_true", help="keep existing cases and events")
    p.add_argument("--list", action="store_true", help="list scenarios")
    sys.exit(asyncio.run(main_async(p.parse_args())))


if __name__ == "__main__":
    main()
