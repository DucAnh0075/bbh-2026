import asyncio
from types import SimpleNamespace

import pytest
from google.genai import types

from app import textmode
from app.brain import tools as brain_tools
from app.cases import store
from app.context import CallContext


def _resp(*parts):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))])


def _call(name, args, id=None):
    return types.Part(function_call=types.FunctionCall(name=name, args=args, id=id))


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def generate_content(self, *, model, contents, config):
        self.requests.append({"model": model, "contents": list(contents), "config": config})
        return self.responses.pop(0)


def _client(responses):
    models = FakeModels(responses)
    return SimpleNamespace(aio=SimpleNamespace(models=models)), models


SCHEMAS = [
    {"name": "identify_caller", "description": "Find the guest", "properties": {"phone": {"type": "string"}},
     "required": ["phone"]},
    {"name": "move_cleaning", "description": "Move cleaning", "properties": {"new_time": {"type": "string"}},
     "required": ["new_time"]},
    {"name": "no_params", "description": "x", "properties": {}, "required": []},
]


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    store.set_runtime_dir(tmp_path)
    calls = []

    async def fake_dispatch(name, args, ctx):
        calls.append((name, args))
        if name == "identify_caller":
            return {"error": "identify_caller not implemented yet"}
        if name == "move_cleaning":
            case = store.create_case(ctx, "late_checkout", "medium", "Late check-out", "cleaning")
            store.add_action(case["id"], "call", "Sauber & Co", f"Cleaning to {args['new_time']}", "confirmed")
            return {"ok": True, "new_time": args["new_time"]}
        if name == "explode":
            raise RuntimeError("boom")
        return {"error": f"unknown tool {name}"}

    monkeypatch.setattr(brain_tools, "TOOL_SCHEMAS", SCHEMAS)
    monkeypatch.setattr(brain_tools, "dispatch", fake_dispatch)
    return calls


def test_declarations():
    decls = textmode.gemini_function_declarations(SCHEMAS)
    assert [d.name for d in decls] == ["identify_caller", "move_cleaning", "no_params"]
    assert decls[0].parameters_json_schema == {"type": "object", "properties": {"phone": {"type": "string"}},
                                               "required": ["phone"]}
    assert "required" not in decls[2].parameters_json_schema


def test_tool_loop(setup):
    client, models = _client([
        _resp(types.Part.from_text(text="Moment, ich schaue kurz nach."), _call("move_cleaning", {"new_time": "12:00"}, "c1")),
        _resp(types.Part.from_text(text="Erledigt, die Reinigung startet um 12:00.")),
    ])
    seen = []
    ctx = CallContext(channel="text", language="de")
    session = textmode.TextSession(ctx, phone="+491700000000", client=client, model="m", on_tool=seen.append)

    hello = asyncio.run(session.start())
    assert setup[0] == ("identify_caller", {"phone": "+491700000000"})  # stub error is tolerated
    assert hello and ctx.transcript[-1].role == "agent"

    reply = asyncio.run(session.send("Können wir bis 13 Uhr bleiben?"))
    assert reply == "Moment, ich schaue kurz nach. Erledigt, die Reinigung startet um 12:00."
    assert [c.name for c in seen] == ["identify_caller", "move_cleaning"]
    assert session.turns[0].tool_calls[0].result == {"ok": True, "new_time": "12:00"}

    # second request carries the model's function call and our function response with the same id
    second = models.requests[1]["contents"]
    assert second[-2].parts[1].function_call.name == "move_cleaning"
    fr = second[-1].parts[0].function_response
    assert fr.name == "move_cleaning" and fr.id == "c1" and fr.response == {"ok": True, "new_time": "12:00"}
    cfg = models.requests[0]["config"]
    assert cfg.automatic_function_calling.disable is True
    assert len(cfg.tools[0].function_declarations) == 3 and cfg.system_instruction

    roles = [ln.role for ln in ctx.transcript]
    assert roles == ["tool", "agent", "guest", "tool", "agent"]
    assert store.list_cases()[0]["actions"][0]["target"] == "Sauber & Co"

    asyncio.run(session.end())
    assert store.load_transcript(ctx.call_id)["transcript"][2]["text"] == "Können wir bis 13 Uhr bleiben?"
    types_ = [e["type"] for e in store.recent_events()]
    assert "call_started" in types_ and "transcript_line" in types_ and types_[-1] == "transcript"


def test_tool_exception_becomes_error(setup):
    client, models = _client([_resp(_call("explode", {})), _resp(types.Part.from_text(text="Sorry."))])
    session = textmode.TextSession(CallContext(channel="text"), client=client)
    asyncio.run(session.start())
    assert asyncio.run(session.send("hi")) == "Sorry."
    assert session.tool_log[0].result["error"].startswith("RuntimeError")


def test_parallel_calls_and_empty_reply(setup):
    client, models = _client([
        _resp(_call("move_cleaning", {"new_time": "12:00"}), _call("no_params", {})),
        _resp(types.Part(text="thinking", thought=True)),
    ])
    session = textmode.TextSession(CallContext(channel="text", language="en"), client=client)
    asyncio.run(session.start())
    reply = asyncio.run(session.send("hi"))
    assert reply == "One moment, please."  # thought text is never spoken
    assert len(models.requests[1]["contents"][-1].parts) == 2


def test_missing_key(monkeypatch):
    import dataclasses
    monkeypatch.setattr(textmode, "settings", dataclasses.replace(textmode.settings, gemini_api_key=""))
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        textmode.make_client()
