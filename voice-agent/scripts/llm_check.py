"""Which Gemini model should be the brain? Owner: Team B.

Lists the models the key can use, then measures for each candidate (LLM_MODEL from .env, default gemini-4-neon, plus
the faster flash / lite type models found):
  * time to first token for a normal spoken reply (streaming, with the real system prompt and tools), and
  * whether a simple tool call comes back correctly (right function, parseable arguments) and how fast.

Run from voice-agent/:
  .venv/Scripts/python scripts/llm_check.py                 # all candidates, 3 runs each
  .venv/Scripts/python scripts/llm_check.py --models gemini-4-neon,gemini-2.5-flash-lite --runs 5

Needs GEMINI_API_KEY (or GOOGLE_API_KEY) in voice-agent/.env. Without a key it only prints how to run it.
Target from PLAN.md: first syllable in under 1.5 s, so first token should be well under ~800 ms.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402

FAST_HINTS = ("flash", "lite", "neon", "nano", "mini")
SKIP_HINTS = ("embedding", "imagen", "veo", "tts", "audio", "image", "live", "vision", "aqa", "learnlm", "robotics")


def _no_key() -> None:
    print("No GEMINI_API_KEY / GOOGLE_API_KEY found.\n"
          "Add it to voice-agent/.env (see .env.example), then run from voice-agent/:\n"
          "  .venv/Scripts/python scripts/llm_check.py [--models a,b] [--runs 3]\n"
          "It lists your models, measures time to first token and checks tool calling, then recommends LLM_MODEL.")


def _tools(types: Any) -> list[Any]:
    from app.brain.tools import TOOL_SCHEMAS
    decls = [types.FunctionDeclaration(
        name=t["name"], description=t["description"],
        parameters_json_schema={"type": "object", "properties": t["properties"], "required": t["required"]})
        for t in TOOL_SCHEMAS]
    return [types.Tool(function_declarations=decls)]


async def _scenario() -> str:
    """S02 at 23:52: Daniel is locked out. Returns the system prompt."""
    from app.brain import prompt, tools
    from app.context import CallContext
    from app.sim import clock
    clock.set_now("2026-11-28T23:52:00+01:00")
    ctx = CallContext(channel="text", caller_number="+234 000 789 3990")
    await tools.prepare_call(ctx)
    return prompt.build_system_prompt(ctx)


def _config(types: Any, system: str, tools: list[Any] | None, thinking: bool) -> Any:
    kw: dict[str, Any] = {"system_instruction": system, "temperature": 0.6, "max_output_tokens": 200}
    if tools:
        kw["tools"] = tools
        kw["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
    if not thinking:
        kw["thinking_config"] = types.ThinkingConfig(thinking_level="MINIMAL")
    return types.GenerateContentConfig(**kw)


def _stream(client: Any, model: str, contents: str, cfg: Any) -> tuple[float | None, float, str, list[Any]]:
    t0 = time.perf_counter()
    first = None
    text, calls = "", []
    for chunk in client.models.generate_content_stream(model=model, contents=contents, config=cfg):
        if first is None and (chunk.text or chunk.function_calls):
            first = time.perf_counter() - t0
        text += chunk.text or ""
        calls += chunk.function_calls or []
    return first, time.perf_counter() - t0, text, calls


def _measure(client: Any, types: Any, model: str, system: str, runs: int) -> dict[str, Any]:
    tools = _tools(types)
    reply_turn = "Hello? Yes, hi, it's Daniel."
    tool_turn = "The apartment door does not open, the keypad blinks red. Can you check the lock?"
    res: dict[str, Any] = {"model": model, "ttft": [], "total": [], "tool_ttft": [], "tool_ok": 0, "errors": [],
                           "sample": ""}
    thinking = False
    for i in range(runs):
        try:
            try:
                f, tot, text, _ = _stream(client, model, reply_turn, _config(types, system, tools, thinking))
            except Exception as e:  # model does not accept thinking_level -> retry with defaults
                if thinking or "thinking" not in str(e).lower():
                    raise
                thinking = True
                f, tot, text, _ = _stream(client, model, reply_turn, _config(types, system, tools, thinking))
            if f is not None:
                res["ttft"].append(f)
            res["total"].append(tot)
            res["sample"] = res["sample"] or text.strip()[:90]
            f2, _, _, calls = _stream(client, model, tool_turn, _config(types, system, tools, thinking))
            if f2 is not None:
                res["tool_ttft"].append(f2)
            if calls and calls[0].name in ("get_lock_status", "remote_unlock", "get_stay_context") and isinstance(
                    calls[0].args or {}, dict):
                res["tool_ok"] += 1
        except Exception as e:
            res["errors"].append(f"{type(e).__name__}: {str(e)[:120]}")
            break
    res["runs"] = runs
    res["thinking_default"] = thinking
    return res


def _ms(xs: list[float]) -> str:
    return f"{statistics.median(xs) * 1000:6.0f}" if xs else "     -"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", help="comma separated model names (default: LLM_MODEL + fast models found)")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--max", type=int, default=6, help="max number of candidates")
    a = ap.parse_args()

    if not settings.gemini_api_key:
        _no_key()
        return

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    available = []
    for m in client.models.list():
        name = (m.name or "").removeprefix("models/")
        actions = getattr(m, "supported_actions", None) or []
        if actions and "generateContent" not in actions:
            continue
        available.append(name)
    print(f"{len(available)} models with generateContent:")
    for n in sorted(available):
        print("  ", n)

    if a.models:
        cands = [m.strip() for m in a.models.split(",") if m.strip()]
    else:
        fast = [n for n in available if any(h in n for h in FAST_HINTS) and not any(h in n for h in SKIP_HINTS)]
        fast.sort(reverse=True)  # newer versions sort later alphabetically -> first after reverse
        cands = list(dict.fromkeys([settings.llm_model] + fast))[: a.max]
    print("\nCandidates:", ", ".join(cands))

    system = asyncio.run(_scenario())
    print(f"System prompt: {len(system)} chars (S02 context)\n")
    rows = []
    for m in cands:
        print(f"... {m}", flush=True)
        rows.append(_measure(client, types, m, system, a.runs))

    print(f"\n{'model':38} {'ttft ms':>8} {'total ms':>9} {'tool ttft':>9} {'tool ok':>8}  sample / error")
    for r in rows:
        tail = r["errors"][0] if r["errors"] else r["sample"]
        print(f"{r['model']:38} {_ms(r['ttft']):>8} {_ms(r['total']):>9} {_ms(r['tool_ttft']):>9} "
              f"{r['tool_ok']}/{r['runs']:<6}  {tail}")

    good = [r for r in rows if not r["errors"] and r["ttft"] and r["tool_ok"] == r["runs"]]
    if not good:
        print("\nNo candidate called the tool reliably. Keep LLM_MODEL =", settings.llm_model)
        return
    best = min(good, key=lambda r: statistics.median(r["ttft"]))
    print(f"\nRecommendation: LLM_MODEL={best['model']}  (median first token {_ms(best['ttft']).strip()} ms, "
          f"tool calls {best['tool_ok']}/{best['runs']})")
    if statistics.median(best["ttft"]) > 0.8:
        print("Note: first token above 800 ms; the 1.5 s first-syllable target is tight with STT + TTS on top.")


if __name__ == "__main__":
    main()
