"""Server routes with TestClient. No network: the pipeline is replaced where a call would start."""

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

import app.pipeline as pl
from app import server, voice


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "VOICE_FILE", tmp_path / "voice.json")
    return TestClient(server.app)


@pytest.fixture
def with_keys(monkeypatch):
    s = dataclasses.replace(server.settings, elevenlabs_api_key="g", gemini_api_key="k",
                            public_url="https://abc.ngrok-free.app")
    monkeypatch.setattr(server, "settings", s)
    return s


def test_routes_exist():
    paths = {getattr(r, "path", None) for r in server.app.routes}
    for p in ("/", "/call", "/status", "/start", "/sessions/{session_id}/api/offer", "/api/offer",
              "/twilio/voice", "/ws/twilio", "/twilio/outbound-voice", "/ws/twilio-outbound",
              "/api/voice", "/api/voice/preview", "/voice-settings", "/health"):
        assert p in paths, p


def test_index_lists_demo_guests(client):
    html = client.get("/").text
    assert "Markus Hoffmann" in html and "rsv-20f03ee86992" in html
    assert "Daniel Okafor" in html and "Unknown caller" in html


def test_twiml_inbound(client, with_keys):
    r = client.post("/twilio/voice", data={"From": "+491701234567", "CallSid": "CA123"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    xml = r.text
    assert '<Stream url="wss://abc.ngrok-free.app/ws/twilio">' in xml
    assert '<Parameter name="from" value="+491701234567" />' in xml
    assert "<Connect>" in xml


def test_twiml_without_keys_says_sorry(client, monkeypatch):
    s = dataclasses.replace(server.settings, elevenlabs_api_key="", gemini_api_key="")
    monkeypatch.setattr(server, "settings", s)
    xml = client.post("/twilio/voice", data={"From": "+49"}).text
    assert "<Say" in xml and "<Hangup" in xml


def test_twiml_host_fallback(client, monkeypatch):
    s = dataclasses.replace(server.settings, elevenlabs_api_key="g", gemini_api_key="k", public_url="")
    monkeypatch.setattr(server, "settings", s)
    xml = client.post("/twilio/voice", data={"From": "+49"}, headers={"host": "x.ngrok.app"}).text
    assert 'url="wss://x.ngrok.app/ws/twilio"' in xml


def test_twiml_outbound(client, with_keys):
    xml = client.post("/twilio/outbound-voice?token=tok123").text
    assert 'url="wss://abc.ngrok-free.app/ws/twilio-outbound"' in xml
    assert '<Parameter name="token" value="tok123" />' in xml


def test_start_requires_keys(client, monkeypatch):
    s = dataclasses.replace(server.settings, elevenlabs_api_key="", gemini_api_key="")
    monkeypatch.setattr(server, "settings", s)
    r = client.post("/start", json={})
    assert r.status_code == 503 and "ELEVENLABS_API_KEY" in r.json()["detail"]


def test_call_cookie_and_start_session(client, with_keys):
    r = client.get("/call?guest=rsv-198d6c3f0eda", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/client/"
    r = client.post("/start", json={"enableDefaultIceServers": True})
    sid = r.json()["sessionId"]
    assert server._sessions[sid]["guest"] == "rsv-198d6c3f0eda"
    assert r.json()["iceConfig"]["iceServers"]
    assert client.get("/status").json()["transports"] == ["webrtc"]


def test_browser_context():
    ctx = server.browser_context("rsv-20f03ee86992")
    assert ctx.channel == "browser" and ctx.caller_number == "+49 171 39200 81" and ctx.language == "de"
    assert ctx.demo_reservation_id == "rsv-20f03ee86992"
    assert server.browser_context("unknown-de").caller_number is None
    assert server.browser_context("unknown-de").language == "de"
    assert server.browser_context("").language == "en"


def test_voice_api_roundtrip(client, monkeypatch):
    monkeypatch.setattr(server, "settings", dataclasses.replace(server.settings, elevenlabs_api_key=""))
    r = client.get("/api/voice").json()
    assert r["config"]["voices"]["de"] and any(v["name"] == "Sarah" for v in r["known_voices"])
    assert r["stability_range"] == [0.0, 1.0] and r["account_error"] is None
    r = client.post("/api/voice", json={"voices": {"de": "JBFqnCBsd6RMkjVDRZzb"}, "speed": 1.1, "stability": 0.3})
    assert r.status_code == 200
    again = client.get("/api/voice").json()["config"]
    assert again["voices"]["de"] == "JBFqnCBsd6RMkjVDRZzb" and again["speed"] == 1.1 and again["stability"] == 0.3
    assert client.post("/api/voice", json={"voices": {"de": "bad id!"}}).status_code == 400
    assert "Voice settings" in client.get("/voice-settings").text


def test_voice_api_lists_account_voices(client, monkeypatch):
    monkeypatch.setattr(server, "settings", dataclasses.replace(server.settings, elevenlabs_api_key="xi"))

    async def fake_voices():
        return [{"id": "abcd1234", "name": "Hanna", "language": "de", "gender": "female", "category": "cloned"},
                {"id": voice.DEFAULT_VOICE, "name": "Sarah", "language": "multi", "gender": "female",
                 "category": "premade"}]

    monkeypatch.setattr(voice, "account_voices", fake_voices)
    r = client.get("/api/voice").json()
    ids = [v["id"] for v in r["known_voices"]]
    assert "abcd1234" in ids and ids.count(voice.DEFAULT_VOICE) == 1

    async def no_permission():
        raise RuntimeError("ElevenLabs 401: missing the permission voices_read")

    monkeypatch.setattr(voice, "account_voices", no_permission)
    r = client.get("/api/voice").json()
    assert "voices_read" in r["account_error"] and any(v["name"] == "Sarah" for v in r["known_voices"])


def test_preview_without_key(client, monkeypatch):
    s = dataclasses.replace(voice.settings, elevenlabs_api_key="")
    monkeypatch.setattr(voice, "settings", s)
    r = client.post("/api/voice/preview", json={"language": "de"})
    assert r.status_code == 400 and "ELEVENLABS_API_KEY" in r.json()["error"]


def test_ws_twilio_builds_context(client, with_keys, monkeypatch):
    seen = {}

    async def fake_run_call(transport, ctx, call_sid=None, serializer=None):
        seen.update(ctx=ctx, call_sid=call_sid, transport=transport, serializer=serializer)

    monkeypatch.setattr(pl, "run_call", fake_run_call)
    monkeypatch.setattr(server, "make_ws_transport", lambda ws, ser: "transport")
    with client.websocket_connect("/ws/twilio") as ws:
        ws.send_text(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
        ws.send_text(json.dumps({"event": "start", "streamSid": "MZ1", "start": {
            "streamSid": "MZ1", "callSid": "CA9", "customParameters": {"from": "+491701234567"}}}))
    ctx = seen["ctx"]
    assert ctx.channel == "phone" and ctx.caller_number == "+491701234567" and seen["call_sid"] == "CA9"
    assert hasattr(seen["serializer"], "suppress_hang_up")


def test_ws_outbound_unknown_token_closes(client, with_keys, monkeypatch):
    called = []

    async def fake_outbound(transport, job, call_sid=None):
        called.append(job)

    monkeypatch.setattr(pl, "run_outbound_call", fake_outbound)
    monkeypatch.setattr(server, "get_outbound_job", lambda token: None)
    with client.websocket_connect("/ws/twilio-outbound") as ws:
        ws.send_text(json.dumps({"event": "start", "start": {"streamSid": "MZ", "callSid": "CA",
                                                             "customParameters": {"token": "nope"}}}))
    assert called == []


def test_ws_outbound_runs_job(client, with_keys, monkeypatch):
    called = []

    async def fake_outbound(transport, job, call_sid=None):
        called.append((job, call_sid))

    monkeypatch.setattr(pl, "run_outbound_call", fake_outbound)
    monkeypatch.setattr(server, "make_ws_transport", lambda ws, ser: "transport")
    monkeypatch.setattr(server, "get_outbound_job",
                        lambda token: {"purpose": "move cleaning", "to_role": "cleaning", "language": "de"})
    with client.websocket_connect("/ws/twilio-outbound") as ws:
        ws.send_text(json.dumps({"event": "start", "start": {"streamSid": "MZ", "callSid": "CA7",
                                                             "customParameters": {"token": "tok"}}}))
    assert called and called[0][0]["token"] == "tok" and called[0][1] == "CA7"
