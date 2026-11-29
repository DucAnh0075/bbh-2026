"""Web phone: wire format, routes, websocket call setup. No network: the pipeline is replaced."""

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient
from pipecat.frames.frames import (
    CancelFrame,
    EndFrame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    TextFrame,
)
import app.pipeline as pl
from app import phone, server


async def _serializer(pipeline_in_rate=16000):
    s = phone.PhonePCMSerializer()
    s._sample_rate = pipeline_in_rate  # setup() would take it from the pipeline
    return s


@pytest.mark.asyncio
async def test_serializer_audio_both_ways():
    s = await _serializer()
    pcm = b"\x01\x00" * 320  # 20 ms at 16 kHz
    frame = await s.deserialize(pcm)
    assert isinstance(frame, InputAudioRawFrame) and frame.sample_rate == 16000 and frame.audio == pcm
    assert await s.deserialize(b"") is None and await s.deserialize('{"type":"ping"}') is None
    out = await s.serialize(OutputAudioRawFrame(audio=b"\x02\x00" * 480, sample_rate=24000, num_channels=1))
    assert isinstance(out, bytes) and len(out) == 960  # 24 kHz in, 24 kHz on the wire: unchanged


@pytest.mark.asyncio
async def test_serializer_control_messages():
    s = await _serializer()
    assert json.loads(await s.serialize(InterruptionFrame())) == {"type": "clear"}
    assert json.loads(await s.serialize(EndFrame())) == {"type": "end"}
    assert json.loads(await s.serialize(CancelFrame())) == {"type": "end"}
    assert await s.serialize(TextFrame("hello")) is None


def test_routes_and_guests():
    c = TestClient(server.app)
    page = c.get("/phone")
    assert page.status_code == 200 and "Arbio anrufen" in page.text and "/ws/phone" in page.text
    qr = c.get("/phone/qr.svg")
    assert qr.status_code == 200 and "<svg" in qr.text
    assert 'xmlns="http://www.w3.org/2000/svg"' in qr.text  # an <img> shows nothing without it
    data = c.get("/api/phone/guests").json()
    names = [g["name"] for g in data["guests"]]
    assert "Markus Hoffmann" in names and "Daniel Okafor" in names and "Unbekannte Nummer" in names
    s06 = next(g for g in data["guests"] if g["scenario"] == "S06")
    assert "Rauchmelder" in s06["detail"] and s06["sim_now"]
    assert data["url"].endswith("/phone")
    assert "/phone" in c.get("/").text


def test_ws_phone_runs_a_call_as_the_chosen_guest(monkeypatch):
    monkeypatch.setattr(server, "settings", dataclasses.replace(server.settings, gradium_api_key="x",
                                                                gemini_api_key="y"))
    seen = {}

    async def fake_run_call(transport, ctx, call_sid=None, serializer=None):
        seen.update(ctx=ctx, transport=transport)

    monkeypatch.setattr(pl, "run_call", fake_run_call)
    monkeypatch.setattr(server, "make_ws_transport", lambda ws, ser: ("transport", ser))
    c = TestClient(server.app)
    with c.websocket_connect("/ws/phone?guest=rsv-20f03ee86992") as ws:
        hello = json.loads(ws.receive_text())
    assert hello["type"] == "hello" and hello["in_rate"] == 16000 and hello["out_rate"] == 24000
    ctx = seen["ctx"]
    assert hello["call_id"] == ctx.call_id and ctx.caller_number == "+49 171 39200 81" and ctx.language == "de"
    assert isinstance(seen["transport"][1], phone.PhonePCMSerializer)


def test_ws_phone_without_keys_says_why(monkeypatch):
    monkeypatch.setattr(server, "settings", dataclasses.replace(server.settings, gradium_api_key="",
                                                                gemini_api_key=""))
    c = TestClient(server.app)
    with c.websocket_connect("/ws/phone") as ws:
        msg = json.loads(ws.receive_text())
    assert msg["type"] == "error" and "GRADIUM_API_KEY" in msg["message"]


def test_qr_points_at_the_running_tunnel(tmp_path, monkeypatch):
    """Without PUBLIC_URL the QR must not encode localhost: it follows runtime/public_url.txt (scripts/tunnel.sh)."""
    f = tmp_path / "public_url.txt"
    f.write_text("https://abc-def.trycloudflare.com/\n", encoding="utf-8")
    monkeypatch.setattr(phone, "TUNNEL_FILE", f)
    monkeypatch.setattr(phone, "settings", dataclasses.replace(phone.settings, public_url=""))
    c = TestClient(server.app)
    assert c.get("/api/phone/guests").json()["url"] == "https://abc-def.trycloudflare.com/phone"
    f.unlink()  # tunnel gone: back to the request host
    assert c.get("/api/phone/guests").json()["url"] == "http://testserver/phone"
    monkeypatch.setattr(phone, "settings", dataclasses.replace(phone.settings, public_url="https://fixed.example"))  # an explicit PUBLIC_URL wins
    f.write_text("https://abc-def.trycloudflare.com", encoding="utf-8")
    assert c.get("/api/phone/guests").json()["url"] == "https://fixed.example/phone"
