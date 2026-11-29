"""Pipeline wiring without network: tool conversion, fillers, language switch, transfer, transcript.

Gradium STT/TTS are replaced by pass-through processors; the Gemini service is real but never receives an
LLM context frame, so it makes no request.
"""

import asyncio

import pytest

from app import pipeline as pl
from app.context import CallContext
from pipecat.adapters.llm.services.gemini_adapter import GeminiLLMAdapter
from pipecat.frames.frames import Frame, STTUpdateSettingsFrame, TTSSpeakFrame, TTSUpdateSettingsFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.transports.base_transport import BaseTransport

NEUTRAL = [
    {"name": "get_lock_status", "description": "Lock status.",
     "properties": {"unit_id": {"type": "string", "description": "unit"}}, "required": ["unit_id"]},
    {"name": "no_args", "description": "No arguments."},
]


def test_tools_schema_from_neutral():
    ts = pl.tools_schema_from_neutral(NEUTRAL)
    names = [f.name for f in ts.standard_tools]
    assert names == ["get_lock_status", "no_args"]
    first = ts.standard_tools[0].to_default_dict()
    assert first["parameters"]["properties"]["unit_id"]["type"] == "string"
    assert first["parameters"]["required"] == ["unit_id"]
    assert ts.standard_tools[1].required == []
    gemini = GeminiLLMAdapter().to_provider_tools_format(ts)
    decls = gemini[0]["function_declarations"]
    assert {d["name"] for d in decls} == {"get_lock_status", "no_args"}


def test_team_b_schemas_convert():
    from app.brain.tools import TOOL_SCHEMAS

    ts = pl.tools_schema_from_neutral(TOOL_SCHEMAS)
    assert len(ts.standard_tools) == len(TOOL_SCHEMAS)


def test_filler_for(monkeypatch):
    import app.brain.tools as tools

    monkeypatch.setattr(tools, "FILLER", {"get_lock_status": {"de": "Moment, ich schaue kurz nach."}}, raising=False)
    assert pl.filler_for("get_lock_status", "de") == "Moment, ich schaue kurz nach."
    assert pl.filler_for("get_lock_status", "en") is None
    assert pl.filler_for("other", "de") is None


def test_outbound_prompt():
    p = pl.outbound_system_prompt({"person_name": "Anna", "to_role": "cleaning", "purpose": "move cleaning",
                                   "script": "Cleaning moves to 12:00", "language": "de"})
    assert "Arbio Ops calling Anna (cleaning) about: move cleaning" in p
    assert "Cleaning moves to 12:00" in p and "confirm" in p


def test_require_keys(monkeypatch):
    monkeypatch.setattr(pl, "settings", type("S", (), {"gradium_api_key": "", "gemini_api_key": "x",
                                                     "twilio_account_sid": "", "twilio_auth_token": ""})())
    with pytest.raises(pl.MissingKeyError, match="GRADIUM_API_KEY"):
        pl.require_keys("gradium", "gemini")


def test_knobs(monkeypatch):
    monkeypatch.setenv("TURN_DETECTION", "silero")
    assert pl.turn_detection_mode() == "silero"
    monkeypatch.setenv("TURN_DETECTION", "nonsense")
    assert pl.turn_detection_mode() == "gradium"
    monkeypatch.setenv("STT_DELAY_FRAMES", "10")
    assert pl.stt_delay_frames() == 10
    monkeypatch.setenv("STT_DELAY_FRAMES", "99")
    assert pl.stt_delay_frames() == 8
    monkeypatch.setenv("VAD_STOP_SECS", "0.4")
    assert pl.vad_stop_secs() == 0.4
    monkeypatch.setenv("VAD_STOP_SECS", "9")
    assert pl.vad_stop_secs() == 1.5
    monkeypatch.setenv("STT_LANGUAGE_MODE", "any")
    assert pl.stt_language_mode() == "any"


def test_make_services(monkeypatch, tmp_path):
    """Real Gradium services are built with our settings (no connection until the pipeline starts)."""
    import dataclasses

    from app import voice
    from pipecat.transcriptions.language import Language

    monkeypatch.setattr(pl, "settings", dataclasses.replace(pl.settings, gradium_api_key="gsk-test"))
    monkeypatch.setenv("STT_LANGUAGE_MODE", "fixed")
    monkeypatch.setenv("TURN_DETECTION", "gradium")
    monkeypatch.delenv("STT_DELAY_FRAMES", raising=False)
    stt = pl.make_stt("de")
    assert isinstance(stt, pl.GradiumSTTService)
    assert stt._settings.language in (Language.DE, "de")
    monkeypatch.setenv("STT_LANGUAGE_MODE", "any")
    assert pl.make_stt("de")._settings.language == "any"

    cfg = voice.save_voice_config({"voices": {"fr": "m8gFF1h4OyN25fRO"}, "speed": -0.5, "temp": 0.9},
                                  tmp_path / "v.json")
    tts = pl.make_tts("fr", cfg)
    assert isinstance(tts, pl.GradiumTTSService)
    assert tts._settings.voice == "m8gFF1h4OyN25fRO"


# ------------------------------------------------------------------------------------- integration with fakes

class Recorder(FrameProcessor):
    def __init__(self, name):
        super().__init__(name=name)
        self.frames: list[Frame] = []

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            self.frames.append(frame)
        await self.push_frame(frame, direction)


class FakeTransport(BaseTransport):
    def __init__(self):
        super().__init__()
        self._in, self._out = Recorder("fake-in"), Recorder("fake-out")
        self._register_event_handler("on_client_connected")
        self._register_event_handler("on_client_disconnected")

    def input(self):
        return self._in

    def output(self):
        return self._out


async def _wait_for(pred, timeout=5.0):
    t0 = asyncio.get_event_loop().time()
    while not pred():
        if asyncio.get_event_loop().time() - t0 > timeout:
            raise AssertionError("timeout")
        await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_run_call_wiring(monkeypatch):
    monkeypatch.setenv("STT_LANGUAGE_MODE", "fixed")  # this test checks the STT language switch
    import dataclasses

    s = dataclasses.replace(pl.settings, gradium_api_key="dummy", gemini_api_key="dummy")
    monkeypatch.setattr(pl, "settings", s)

    stt, tts = Recorder("fake-stt"), Recorder("fake-tts")
    monkeypatch.setattr(pl, "make_stt", lambda lang: stt)
    monkeypatch.setattr(pl, "make_tts", lambda lang, cfg: tts)

    identified = {}

    async def fake_dispatch(name, args, ctx):
        if name == "identify_caller":
            identified.update(args)
            ctx.guest_name, ctx.reservation_id, ctx.language = "Markus Hoffmann", "rsv-20f03ee86992", "de"
            return {"ok": True}
        if name == "switch_language":
            return {"language": await ctx.set_language(args["language"])}
        return {"error": "unknown"}

    import app.brain.tools as tools
    import app.cases.store as store

    monkeypatch.setattr(tools, "dispatch", fake_dispatch)
    saved = []
    monkeypatch.setattr(store, "append_transcript", lambda ctx: saved.append(ctx))

    ctx = CallContext(channel="browser", caller_number="+49 171 39200 81")
    transport = FakeTransport()
    task = asyncio.create_task(pl.run_call(transport, ctx))

    await _wait_for(lambda: ctx.on_language_change is not None)
    assert identified == {"phone": "+49 171 39200 81"}
    assert ctx.language == "de"
    await asyncio.sleep(0.3)  # let the pipeline start
    await transport._call_event_handler("on_client_connected", None)
    await _wait_for(lambda: any(isinstance(f, TTSSpeakFrame) for f in tts.frames))
    greeting = next(f for f in tts.frames if isinstance(f, TTSSpeakFrame))
    assert "Arbio" in greeting.text

    # mid-call language switch -> STT and TTS settings frames
    assert await ctx.set_language("fr") == "fr"
    await _wait_for(lambda: any(isinstance(f, STTUpdateSettingsFrame) for f in stt.frames))
    await _wait_for(lambda: any(isinstance(f, TTSUpdateSettingsFrame) for f in tts.frames))
    upd = next(f for f in tts.frames if isinstance(f, TTSUpdateSettingsFrame))
    from app import voice
    assert upd.delta.voice == voice.voice_for("fr")
    assert isinstance(upd.delta, pl.GradiumTTSService.Settings)

    # handover in browser mode: speaks the callback line, no Twilio
    await ctx.on_transfer("human")
    await _wait_for(lambda: any(isinstance(f, TTSSpeakFrame) and "collègue" in f.text for f in tts.frames))
    assert any(line.role == "system" and "handover" in line.text for line in ctx.transcript)

    await transport._call_event_handler("on_client_disconnected", None)
    await asyncio.wait_for(task, 10)
    assert saved and saved[0] is ctx


@pytest.mark.asyncio
async def test_stt_ignores_turn_signal_right_after_connect(monkeypatch):
    """Gradium's end-pointing reports a phantom turn in the first steps of a stream. It must not open a user turn:
    that interrupted the greeting, so the caller heard silence and then an apology for nothing."""
    import dataclasses

    monkeypatch.setattr(pl, "settings", dataclasses.replace(pl.settings, gradium_api_key="gsk-test"))
    monkeypatch.setenv("TURN_DETECTION", "gradium")
    stt = pl.make_stt("de")
    started = []

    async def fake_start():
        started.append(1)

    monkeypatch.setattr(stt, "_start_turn", fake_start)
    horizon = stt._settings.eot_horizon_s

    def step(p):
        return {"vad": [{"horizon_s": horizon, "inactivity_prob": p}]}

    stt.begin_warmup()  # what a (re)connect does
    await stt._handle_step(step(0.99))
    await stt._handle_step(step(0.01))  # the phantom: "inactive" then "active" within the first 100 ms
    assert not started
    for _ in range(pl.STT_WARMUP_STEPS):
        await stt._handle_step(step(0.99))
    await stt._handle_step(step(0.01))  # real speech later in the call still opens a turn
    assert started == [1]
