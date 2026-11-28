import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.cases import api, store
from app.context import CallContext


@pytest.fixture
def client(tmp_path):
    store.set_runtime_dir(tmp_path)
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


def _seed():
    ctx = CallContext(channel="text", language="en")
    ctx.reservation_id, ctx.unit_id, ctx.guest_name = "rsv-198d6c3f0eda", "unt-04d1cfc2733a", "Daniel Okafor"
    case = store.create_case(ctx, "lockout", "urgent", "Keypad blinks red", "field_ops")
    store.add_action(case["id"], "sms", "Guest", "Key box instructions", "done")
    ctx.add_line("guest", "The keypad blinks red.")
    store.append_transcript(ctx)
    return ctx, case


def test_cases_routes(client):
    _, case = _seed()
    r = client.get("/api/cases")
    assert r.status_code == 200 and r.json()[0]["id"] == case["id"]
    assert client.get("/api/cases", params={"reservation_id": "rsv-x"}).json() == []
    one = client.get(f"/api/cases/{case['id']}").json()
    assert one["actions"][0]["kind"] == "sms"
    assert client.get("/api/cases/case-missing").status_code == 404


def test_transcript_route(client):
    ctx, _ = _seed()
    data = client.get(f"/api/transcripts/{ctx.call_id}").json()
    assert data["transcript"][0]["text"] == "The keypad blinks red."
    assert client.get("/api/transcripts/call-nothere").status_code == 404
    assert client.get("/api/transcripts/..%5Csecret").status_code in (400, 404)


def test_events_and_reset(client):
    _seed()
    types = [e["type"] for e in client.get("/api/events").json()]
    assert types[:2] == ["case_created", "action_added"] and "transcript" in types
    assert client.post("/api/demo/reset").json() == {"ok": True}
    assert client.get("/api/cases").json() == []
    assert [e["type"] for e in client.get("/api/events").json()] == ["reset"]


def test_sse_replay(client):
    _seed()
    with client.stream("GET", "/api/events/stream", params={"once": "true"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    events = [json.loads(ln[6:]) for ln in body.splitlines() if ln.startswith("data: ")]
    assert events[0]["type"] == "case_created"
    assert "id: 1\nevent: case_created" in body


def test_sse_live_generator(tmp_path):
    store.set_runtime_dir(tmp_path)

    async def main():
        gen = api.event_stream(since=0)
        assert (await gen.__anext__()).startswith("retry:")
        task = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0)
        store.log_event("note", None, text="hello")
        chunk = await asyncio.wait_for(task, 1)
        await gen.aclose()
        return chunk

    chunk = asyncio.run(main())
    assert "event: note" in chunk and '"hello"' in chunk


def test_ops_page_and_lookup(client):
    r = client.get("/ops")
    assert r.status_code == 200 and "EventSource" in r.text and "Live Ops" in r.text
    assert "http" not in r.text.split("<script>")[0].lower().replace("http-equiv", "")  # no external CDN
    lookup = client.get("/api/lookup").json()
    assert lookup["units"]["unt-04d1cfc2733a"] == "Lindenhof Studio 11"
    assert lookup["reservations"]["rsv-198d6c3f0eda"]["guest"] == "Daniel Okafor"
    assert "phone" not in json.dumps(lookup)
