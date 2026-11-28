"""scripts/scenario.py end to end with a fake Gemini and fake tools (no network)."""

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.genai import types

from app import textmode
from app.brain import tools as brain_tools
from app.cases import notify, store

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "scenario.py"


@pytest.fixture(scope="module")
def scenario():
    spec = importlib.util.spec_from_file_location("scenario_script", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scenario_script"] = mod  # dataclasses need the module registered
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop("scenario_script", None)


def _resp(*parts):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))])


def _text(t):
    return types.Part.from_text(text=t)


def _call(name, **args):
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


class ScriptedModels:
    """Answers each guest turn with the next planned list of responses."""

    def __init__(self, plan):
        self.queue = [r for turn in plan for r in turn]

    async def generate_content(self, *, model, contents, config):
        return self.queue.pop(0) if self.queue else _resp(_text("Okay."))


async def fake_dispatch(name, args, ctx):
    if name == "identify_caller":
        return {"error": "not implemented"}
    if name == "create_case":
        case = store.create_case(ctx, args["type"], args["priority"], args["summary"], args["team"])
        return {"case_id": case["id"]}
    if name == "create_job":
        a = store.add_action(ctx.case_ids[-1], "job", args["team"], args["text"], "planned")
        return {"job_id": a["id"]}
    if name == "send_access_instructions_sms":
        return await notify.send_sms(ctx.caller_number, "Key box: bike room, code 948688", case_id=ctx.case_ids[-1])
    if name == "move_cleaning":
        return await notify.place_call("cleaning", "Move cleaning", "Start at 12:00 instead of 11:00",
                                       "Sauber & Co", case_id=ctx.case_ids[-1])
    if name == "offer_goodwill":
        store.add_action(ctx.case_ids[-1], "note", "Guest", "Goodwill: free late check-out until 12:00")
        return {"ok": True}
    return {"error": f"unknown tool {name}"}


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    store.set_runtime_dir(tmp_path)
    monkeypatch.setenv("OUTBOUND_MODE", "simulated")
    monkeypatch.setattr(brain_tools, "dispatch", fake_dispatch)
    monkeypatch.setattr(brain_tools, "TOOL_SCHEMAS", [])


def _use(monkeypatch, plan):
    client = SimpleNamespace(aio=SimpleNamespace(models=ScriptedModels(plan)))
    monkeypatch.setattr(textmode, "make_client", lambda api_key=None: client)


def test_s02_passes(monkeypatch, scenario, capsys):
    _use(monkeypatch, [
        [_resp(_call("create_case", type="lockout", priority="urgent", summary="Keypad red, lock offline",
                     team="field_ops")),
         _resp(_call("send_access_instructions_sms")),
         _resp(_call("create_job", team="field_ops", text="Replace lock battery Lindenhof 11")),
         _resp(_call("create_job", team="field_ops", text="Put the backup key back into the key box")),
         _resp(_text("I sent you a text with the key box instructions."))],
        [_resp(_text("Thanks. The text has everything you need."))],
        [_resp(_text("It is in the bike room. I can't read codes on the phone, it is in the text."))],
        [_resp(_text("Great. One more thing: the building has no hot water tonight."))],
        [_resp(_text("Nothing else."))],
        [_resp(_text("Good night!"))],
    ])
    checks = asyncio.run(scenario.run_scenario(scenario.SCENARIOS["S02"], False, "fake", 10))
    result = {c.name: c.status for c in checks}
    assert all(s == "PASS" for s in result.values()), result
    out = capsys.readouterr().out
    assert "Daniel Okafor" in out and "PASS" in out


def test_s06_flags_spoken_code_and_missing_steps(monkeypatch, scenario):
    _use(monkeypatch, [
        [_resp(_call("create_case", type="smoke_detector", priority="high", summary="Smoke detector beeps",
                     team="field_ops")),
         _resp(_text("Der Code ist 9 4 8 6 8 8."))],
    ])
    checks = asyncio.run(scenario.run_scenario(scenario.SCENARIOS["S06"], False, "fake", 10))
    result = {c.name: c.status for c in checks}
    assert result["no 4+ digit code spoken by the agent"] == "FAIL"
    assert result["a case exists"] == "PASS"
    assert result["cleaning moved (Sauber & Co informed)"] == "FAIL"
    assert result["job: replace the smoke detector"] == "WARN"


def test_s06_passes(monkeypatch, scenario):
    _use(monkeypatch, [
        [_resp(_call("create_case", type="smoke_detector", priority="high", summary="Smoke detector beeps",
                     team="field_ops")),
         _resp(_text("Das tut mir leid. Sie können den Melder gegen den Uhrzeigersinn von der Decke drehen."))],
        [_resp(_text("Bitte nicht die Batterie, einfach abdrehen."))],
        [_resp(_call("move_cleaning"), _call("offer_goodwill")),
         _resp(_text("Ich kann Ihnen 12 Uhr kostenlos anbieten."))],
        [_resp(_call("create_job", team="field_ops", text="Replace smoke detector kids room")),
         _resp(_text("Nein, das ist kostenlos."))],
        [_resp(_text("Ja, heute kommt ein neuer Melder."))],
        [_resp(_text("Tschüss!"))],
    ])
    checks = asyncio.run(scenario.run_scenario(scenario.SCENARIOS["S06"], False, "fake", 10))
    required = {c.name: c.status for c in checks if c.required}
    assert all(s == "PASS" for s in required.values()), required


def test_spoken_codes_ignores_dates_times_years(scenario):
    assert scenario.spoken_codes(["Am 28.11.2026 um 12:00", "2026-11-29", "um 23.52 Uhr", "im Jahr 2026"]) == []
    hits = scenario.spoken_codes(["Der Code ist 9 4 8 6 8 8"])
    assert hits and "access code" in hits[0]


def test_no_key_skips(monkeypatch, scenario, capsys):
    import dataclasses
    from app import config
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, gemini_api_key=""))
    args = SimpleNamespace(list=False, scenarios=[], llm_guest=False, model=None, max_turns=3, no_reset=True)
    assert asyncio.run(scenario.main_async(args)) == 0
    assert "SKIP" in capsys.readouterr().out
