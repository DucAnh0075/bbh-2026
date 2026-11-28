import asyncio
import json

import pytest

from app.cases import store
from app.context import CallContext
from app.sim.clock import set_now


@pytest.fixture(autouse=True)
def runtime(tmp_path):
    store.set_runtime_dir(tmp_path)
    set_now("2026-11-28T10:15:00+01:00")
    yield tmp_path
    set_now(None)


def _ctx():
    ctx = CallContext(channel="text", caller_number="+491700000000", language="de")
    ctx.reservation_id, ctx.unit_id, ctx.guest_name = "rsv-20f03ee86992", "unt-7c8c5824772c", "Markus Hoffmann"
    return ctx


def test_create_and_persist(runtime):
    ctx = _ctx()
    case = store.create_case(ctx, "smoke_detector", "high", "Smoke detector beeps in kids room", "field_ops")
    assert case["id"] in ctx.case_ids
    assert case["status"] == "open" and case["reservation_id"] == "rsv-20f03ee86992"
    store.add_action(case["id"], "call", "Sauber & Co", "Move cleaning to 12:00", "confirmed", "OK")

    saved = json.loads((runtime / "cases.json").read_text(encoding="utf-8"))
    assert saved[0]["id"] == case["id"] and len(saved[0]["actions"]) == 1
    assert not list(runtime.glob("*.tmp"))

    # a fresh process (new in-memory state) loads the file again
    store.set_runtime_dir(runtime)
    loaded = store.get_case(case["id"])
    assert loaded["actions"][0]["target"] == "Sauber & Co"
    assert loaded["status"] == "in_progress"


def test_unknown_priority_falls_back():
    case = store.create_case(_ctx(), "x", "super", "s", "t")
    assert case["priority"] == "medium"


def test_events_written(runtime):
    case = store.create_case(_ctx(), "lockout", "urgent", "Keypad red", "field_ops")
    action = store.add_action(case["id"], "job", "Field Ops", "Replace lock battery", "planned")
    store.update_action(case["id"], action["id"], status="confirmed", result="done")
    store.close_case(case["id"], fix_confirmed=True, guest_confirmed=False)
    lines = [json.loads(ln) for ln in (runtime / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["type"] for e in lines] == ["case_created", "action_added", "action_updated", "case_updated"]
    assert all(e["case_id"] == case["id"] and e["at"].startswith("2026-11-28T10:15") for e in lines)
    assert [e["seq"] for e in lines] == [1, 2, 3, 4]
    assert store.recent_events(since_seq=2)[0]["type"] == "action_updated"


def test_close_rule():
    case = store.create_case(_ctx(), "smoke", "high", "s", "t")
    assert store.close_case(case["id"], fix_confirmed=True, guest_confirmed=False)["status"] != "closed"
    # no answer is not a yes: a later call without guest confirmation keeps it open
    assert store.close_case(case["id"], fix_confirmed=False, guest_confirmed=False)["status"] != "closed"
    closed = store.close_case(case["id"], fix_confirmed=False, guest_confirmed=True)
    assert closed["status"] == "closed" and closed["fix_confirmed"] and closed["guest_confirmed"]


def test_update_case_cannot_close():
    case = store.create_case(_ctx(), "smoke", "high", "s", "t")
    assert store.update_case(case["id"], status="closed", priority="urgent")["status"] != "closed"
    assert store.get_case(case["id"])["priority"] == "urgent"


def test_list_filters():
    a = store.create_case(_ctx(), "a", "low", "s", "t")
    other = CallContext(channel="text")
    other.reservation_id = "rsv-other"
    store.create_case(other, "b", "low", "s", "t")
    assert [c["id"] for c in store.list_cases(reservation_id="rsv-20f03ee86992")] == [a["id"]]
    assert len(store.list_cases()) == 2


def test_transcript_file(runtime):
    ctx = _ctx()
    ctx.add_line("guest", "Der Rauchmelder piept.")
    ctx.add_line("agent", "Das tut mir leid.")
    store.append_transcript(ctx)
    data = json.loads((runtime / "transcripts" / f"{ctx.call_id}.json").read_text(encoding="utf-8"))
    assert data["guest_name"] == "Markus Hoffmann" and len(data["transcript"]) == 2
    assert store.load_transcript(ctx.call_id)["transcript"][1]["role"] == "agent"
    assert store.recent_events()[-1]["type"] == "transcript"


def test_reset(runtime):
    ctx = _ctx()
    store.create_case(ctx, "a", "low", "s", "t")
    store.append_transcript(ctx)
    store.reset()
    assert store.list_cases() == []
    assert not (runtime / "cases.json").exists()
    assert not (runtime / "transcripts").exists()
    assert [e["type"] for e in store.recent_events()] == ["reset"]


def test_sync_picks_up_another_process(runtime):
    case = store.create_case(_ctx(), "a", "low", "s", "t")
    # another process (text chat) appends an event and rewrites cases.json
    foreign_case = dict(case, id="case-foreign", summary="from the text chat")
    (runtime / "cases.json").write_text(json.dumps([case, foreign_case]), encoding="utf-8")
    with (runtime / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seq": 2, "id": "x1", "at": "2026-11-28T10:16:00+01:00", "type": "case_created",
                            "case_id": "case-foreign", "case": foreign_case}) + "\n")

    async def main():
        q = store.subscribe()
        try:
            fresh = store.sync()
            return fresh, await asyncio.wait_for(q.get(), 1)
        finally:
            store.unsubscribe(q)

    fresh, pushed = asyncio.run(main())
    assert [e["id"] for e in fresh] == ["x1"] and pushed["id"] == "x1"
    assert store.get_case("case-foreign")["summary"] == "from the text chat"
    assert store.sync() == []  # nothing new, own lines are not repeated
    # our next event continues after the foreign seq
    assert store.log_event("note")["seq"] == 3


def test_pubsub_same_loop_and_thread():
    async def main():
        q = store.subscribe()
        try:
            store.create_case(_ctx(), "a", "low", "s", "t")
            first = await asyncio.wait_for(q.get(), 1)
            await asyncio.to_thread(store.log_event, "note", None, text="from a worker thread")
            second = await asyncio.wait_for(q.get(), 1)
            return first, second
        finally:
            store.unsubscribe(q)

    first, second = asyncio.run(main())
    assert first["type"] == "case_created"
    assert second["type"] == "note" and second["text"] == "from a worker thread"


def test_watch_call_streams_lines():
    ctx = _ctx()
    store.watch_call(ctx)
    store.watch_call(ctx)  # idempotent
    ctx.add_line("guest", "Hallo")
    assert ctx.transcript[-1].text == "Hallo"
    types = [e["type"] for e in store.recent_events()]
    assert types == ["call_started", "transcript_line"]
    assert store.recent_events()[-1]["call"]["guest_name"] == "Markus Hoffmann"
