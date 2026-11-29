"""Voice pipeline: transport in -> Gradium STT -> Gemini (tools) -> Gradium TTS -> transport out. Owner: Team A.

Entry points (called by app/server.py):
  run_call(transport, ctx, call_sid=None)   inbound guest call (phone or browser)
  run_outbound_call(transport, job, call_sid=None)  Arbio Ops calling a responsible person (OUTBOUND_MODE=live)

Verified against pipecat-ai 1.17.0 (see docs/voice.md for the class list).

Turn taking: by default Gradium's own end-pointing ("step" messages with inactivity probabilities) drives the
turns (`GradiumSTTService(enable_turn_detection=True)`, which makes the user aggregator use
ExternalUserTurnStrategies). Set TURN_DETECTION=silero to use local Silero VAD + smart-turn instead.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import statistics
import time
from typing import Any

from loguru import logger

from app.config import settings
from app.context import CallContext
from app import voice

# Pipecat imports are verified against the installed package (1.17.0).
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    EndFrame,
    LLMRunFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    STTUpdateSettingsFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.observers.loggers.metrics_log_observer import MetricsLogObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.services.google.llm import GoogleLLMService
from pipecat.services.gradium.stt import GradiumSTTService
from pipecat.services.gradium.tts import GradiumTTSService
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transcriptions.language import Language
from pipecat.workers.runner import WorkerRunner


class MissingKeyError(RuntimeError):
    """A required API key is not configured in voice-agent/.env."""


def require_keys(*names: str) -> None:
    """Raise MissingKeyError naming every missing key. names: 'gradium', 'gemini', 'twilio'."""
    missing = []
    if "gradium" in names and not settings.gradium_api_key:
        missing.append("GRADIUM_API_KEY")
    if "gemini" in names and not settings.gemini_api_key:
        missing.append("GEMINI_API_KEY")
    if "twilio" in names and not (settings.twilio_account_sid and settings.twilio_auth_token):
        missing.append("TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN")
    if missing:
        raise MissingKeyError(f"Missing {', '.join(missing)} in voice-agent/.env (see .env.example).")


# --------------------------------------------------------------------------------------------- knobs (env)

def turn_detection_mode() -> str:
    """'gradium' (default, server end-pointing) or 'silero' (local VAD + smart-turn)."""
    mode = os.environ.get("TURN_DETECTION", "gradium").strip().lower()
    return mode if mode in ("gradium", "silero") else "gradium"


def stt_language_mode() -> str:
    """'fixed' (default): STT grounded to ctx.language and switched by tools. 'any': Gradium auto-detects."""
    mode = os.environ.get("STT_LANGUAGE_MODE", "fixed").strip().lower()
    return mode if mode in ("fixed", "any") else "fixed"


def stt_delay_frames() -> int:
    """Gradium decoder delay in 80 ms frames. Lower = faster, less context. Allowed: 7,8,10,12,14,16,20,24,36,48."""
    allowed = (7, 8, 10, 12, 14, 16, 20, 24, 36, 48)
    try:
        v = int(os.environ.get("STT_DELAY_FRAMES", "7"))
    except ValueError:
        v = 8
    return v if v in allowed else 8


def eot_settings() -> dict[str, float]:
    """Gradium end-of-turn tuning. Shorter horizon ends turns sooner after the guest stops speaking."""
    def num(name: str, default: float) -> float:
        try:
            return float(os.environ.get(name, default))
        except ValueError:
            return default
    return {"eot_horizon_s": num("EOT_HORIZON_S", 1.0), "eot_threshold": num("EOT_THRESHOLD", 0.5)}


def vad_stop_secs() -> float:
    """Silence (s) when TURN_DETECTION=silero. Clamped to 0.1 .. 1.5."""
    try:
        v = float(os.environ.get("VAD_STOP_SECS", "0.2"))
    except ValueError:
        v = 0.2
    return max(0.1, min(1.5, v))


# --------------------------------------------------------------------------------------------- pure helpers

def tools_schema_from_neutral(schemas: list[dict[str, Any]]) -> ToolsSchema:
    """Team B's provider-neutral TOOL_SCHEMAS -> Pipecat ToolsSchema (works for any Pipecat LLM service)."""
    functions = [
        FunctionSchema(
            name=s["name"],
            description=s.get("description", ""),
            properties=dict(s.get("properties") or {}),
            required=list(s.get("required") or []),
        )
        for s in schemas
    ]
    return ToolsSchema(standard_tools=functions)


def filler_for(name: str, language: str) -> str | None:
    try:
        from app.brain.tools import FILLER
    except ImportError:
        return None
    entry = (FILLER or {}).get(name) or {}
    return entry.get(language) or None


HANDOVER_LINES = {
    "de": "Einen Moment, ich verbinde Sie mit einer Kollegin.",
    "en": "One moment, I'm connecting you with a colleague.",
    "fr": "Un instant, je vous passe une collègue.",
    "es": "Un momento, le paso con una compañera.",
    "pt": "Um momento, vou passar para uma colega.",
}
CALLBACK_LINES = {
    "de": "Eine Kollegin ruft Sie in wenigen Minuten zurück.",
    "en": "A colleague will call you back in a few minutes.",
    "fr": "Une collègue vous rappelle dans quelques minutes.",
    "es": "Una compañera le devolverá la llamada en unos minutos.",
    "pt": "Uma colega vai ligar de volta em poucos minutos.",
}
END_TARGETS = ("end", "hangup", "hang_up", "goodbye", "bye")


def outbound_system_prompt(job: dict[str, Any]) -> str:
    person = job.get("person_name") or job.get("to_role") or "there"
    lang = job.get("language") or "de"
    return (
        f"You are Arbio Ops calling {person} ({job.get('to_role', 'partner')}) about: {job.get('purpose', '')}. "
        f"{job.get('script', '')}. Be brief, get a clear confirmation, then say goodbye. "
        "Speak like a person on the phone: short sentences, no lists, no markdown. "
        f"Speak {lang} unless they answer in another language. "
        "Once they clearly confirm or decline, call the `confirm` tool once, then say a short goodbye. "
        "Never read out access codes or a guest's personal data."
    )


OUTBOUND_TOOLS = [
    {
        "name": "confirm",
        "description": "Record the person's answer once it is clear (yes/no and any detail they gave).",
        "properties": {
            "confirmed": {"type": "boolean", "description": "True if they agreed / confirmed."},
            "note": {"type": "string", "description": "Short note of what they said, e.g. new time."},
        },
        "required": ["confirmed"],
    }
]


def transcript_text(ctx: CallContext) -> str:
    return "\n".join(f"[{line.at}] {line.role}: {line.text}" for line in ctx.transcript)


# --------------------------------------------------------------------------------------------- observer

class CallObserver(BaseObserver):
    """Logs per-turn latency (end of user speech -> first TTS audio / bot audible) and tracks bot speech.

    The start mark is the earliest end-of-speech signal of the turn: VAD stop (minus stop_secs), else the
    aggregator's UserStoppedSpeakingFrame.
    """

    def __init__(self, call_id: str):
        super().__init__(observe_every_push=False)
        self.call_id = call_id
        self._t_user_end: float | None = None
        self._first_audio_logged = False
        self.latencies: list[float] = []
        self.bot_speaking = False
        self.bot_last_stop = time.time()
        self.bot_last_start = 0.0

    async def on_push_frame(self, data: FramePushed):
        frame = data.frame
        now = time.time()
        if isinstance(frame, (VADUserStartedSpeakingFrame, ProposedUserStartedSpeakingFrame,
                              UserStartedSpeakingFrame)):
            self._t_user_end = None
            self._first_audio_logged = False
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            if self._t_user_end is None:
                self._t_user_end = frame.timestamp - frame.stop_secs
        elif isinstance(frame, (ProposedUserStoppedSpeakingFrame, UserStoppedSpeakingFrame)):
            if self._t_user_end is None:
                self._t_user_end = now
        elif isinstance(frame, TTSAudioRawFrame):
            if self._t_user_end is not None and not self._first_audio_logged:
                self._first_audio_logged = True
                logger.info(f"[{self.call_id}] latency user-end -> first TTS audio: {now - self._t_user_end:.3f}s")
        elif isinstance(frame, BotStartedSpeakingFrame):
            self.bot_speaking = True
            self.bot_last_start = now
            if self._t_user_end is not None:
                lat = now - self._t_user_end
                self.latencies.append(lat)
                logger.info(f"[{self.call_id}] latency user-end -> bot audible: {lat:.3f}s")
                self._t_user_end = None
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.bot_speaking = False
            self.bot_last_stop = now

    def summary(self) -> str:
        if not self.latencies:
            return "no measured turns"
        lat = sorted(self.latencies)
        return (f"{len(lat)} turns, median {statistics.median(lat):.2f}s, "
                f"min {lat[0]:.2f}s, max {lat[-1]:.2f}s")

    async def wait_until_quiet(self, *, quiet_secs: float = 0.6, start_grace: float = 1.5,
                               max_wait: float = 12.0) -> None:
        """Wait until the bot has finished talking (gives a queued sentence time to start, then to end)."""
        t0 = time.time()
        while time.time() - t0 < start_grace and not self.bot_speaking and self.bot_last_start < t0:
            await asyncio.sleep(0.1)
        while time.time() - t0 < max_wait:
            if not self.bot_speaking and time.time() - self.bot_last_stop >= quiet_secs:
                return
            await asyncio.sleep(0.1)


# --------------------------------------------------------------------------------------------- services

STT_WARMUP_STEPS = 12  # about one second of 80 ms end-pointing steps


class WarmupGradiumSTT(GradiumSTTService):
    """Gradium STT that ignores the end-pointing signal for the first steps of a connection.

    A fresh stream reports "inactive" and then "active" within its first ~100 ms, before the caller said anything.
    That phantom turn interrupted the greeting: the caller heard nothing for seconds, then the LLM apologised for
    an empty turn. Nobody barges in during the first second of a call, so those steps are dropped.
    """

    _warmup_steps = STT_WARMUP_STEPS

    def begin_warmup(self) -> None:
        self._warmup_steps = STT_WARMUP_STEPS

    async def _connect_websocket(self):
        self.begin_warmup()
        await super()._connect_websocket()

    async def _handle_step(self, msg: dict):
        if self._warmup_steps > 0:
            self._warmup_steps -= 1
            return
        await super()._handle_step(msg)


def make_stt(language: str) -> GradiumSTTService:
    lang: Any = "any" if stt_language_mode() == "any" else Language(voice.stt_language(language))
    return WarmupGradiumSTT(
        api_key=settings.gradium_api_key,
        api_endpoint_base_url=voice.GRADIUM_ASR_URL,
        enable_turn_detection=turn_detection_mode() == "gradium",
        settings=GradiumSTTService.Settings(
            language=lang,
            delay_in_frames=stt_delay_frames(),
            **(eot_settings() if turn_detection_mode() == "gradium" else {}),
        ),
    )


def make_tts(language: str, cfg: dict[str, Any]) -> GradiumTTSService:
    kw = voice.tts_settings_kwargs(language, cfg)
    return GradiumTTSService(
        api_key=settings.gradium_api_key,
        url=voice.GRADIUM_TTS_URL,
        json_config=json.dumps(kw["json_config"]),  # Pipecat sends it as a string in the setup message
        settings=GradiumTTSService.Settings(voice=kw["voice"]),
    )


def make_llm(system_prompt: str) -> GoogleLLMService:
    return GoogleLLMService(
        api_key=settings.gemini_api_key,
        settings=GoogleLLMService.Settings(model=settings.llm_model, system_instruction=system_prompt),
    )


def user_params() -> LLMUserAggregatorParams:
    if turn_detection_mode() == "silero":
        from pipecat.audio.vad.silero import SileroVADAnalyzer
        from pipecat.audio.vad.vad_analyzer import VADParams

        return LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=vad_stop_secs())))
    # Gradium mode: the STT's metadata frame installs ExternalUserTurnStrategies (interruptions on).
    return LLMUserAggregatorParams()


def pipeline_params(channel: str) -> PipelineParams:
    if channel == "phone":  # Twilio is 8 kHz mu-law both ways; avoid resampling twice
        return PipelineParams(audio_in_sample_rate=8000, audio_out_sample_rate=8000,
                              enable_metrics=True, enable_usage_metrics=True)
    return PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000,
                          enable_metrics=True, enable_usage_metrics=True)


# --------------------------------------------------------------------------------------------- transfer

async def twilio_redirect_to_human(call_sid: str, number: str) -> None:
    """Redirect the live Twilio call to <Dial>number</Dial>. Runs the blocking SDK call in a thread."""
    from twilio.rest import Client
    from xml.sax.saxutils import escape

    caller_id = f' callerId="{escape(settings.twilio_phone_number)}"' if settings.twilio_phone_number else ""
    twiml = f"<Response><Dial{caller_id}>{escape(number)}</Dial></Response>"

    def _update():
        Client(settings.twilio_account_sid, settings.twilio_auth_token).calls(call_sid).update(twiml=twiml)

    await asyncio.to_thread(_update)


_BACKGROUND: set[asyncio.Task] = set()


def _spawn(coro) -> asyncio.Task:
    """create_task that keeps a reference until done (the loop only holds weak refs)."""
    task = asyncio.create_task(coro)
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
    return task


async def _run_worker(worker: PipelineWorker) -> None:
    """Run one call's worker inside the server's event loop (no signal handling; uvicorn owns that)."""
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()


# --------------------------------------------------------------------------------------------- inbound call

async def prepare_call(ctx: CallContext) -> str:
    """Identify the caller (Team B tool) and build the system prompt. Returns the prompt."""
    from app.brain.prompt import build_system_prompt
    from app.brain.tools import dispatch

    if ctx.caller_number:
        try:
            result = await dispatch("identify_caller", {"phone": ctx.caller_number}, ctx)
        except Exception as e:  # never let identification kill the call
            logger.exception(f"[{ctx.call_id}] identify_caller crashed: {e}")
            result = {"error": str(e)}
        if isinstance(result, dict) and result.get("error"):
            logger.info(f"[{ctx.call_id}] caller not identified: {result['error']}")
        else:
            logger.info(f"[{ctx.call_id}] identified: {ctx.guest_name} rsv={ctx.reservation_id} lang={ctx.language}")
    return build_system_prompt(ctx)


async def run_call(transport: Any, ctx: CallContext, *, call_sid: str | None = None,
                   serializer: Any = None) -> CallContext:
    """Run one inbound call until the guest hangs up. Returns ctx (with transcript)."""
    from app.brain.prompt import greeting
    from app.brain.tools import TOOL_SCHEMAS, dispatch

    require_keys("gradium", "gemini")
    system_prompt = await prepare_call(ctx)
    try:  # announce the call and stream transcript lines live to /ops (Team C), after identify so the guest shows
        from app.cases.store import watch_call
        watch_call(ctx)
    except Exception:  # noqa: BLE001  the ops page must never break a call
        logger.exception("watch_call failed")
    cfg = voice.load_voice_config()  # re-read per call so /voice-settings changes apply

    stt = make_stt(ctx.language)
    tts = make_tts(ctx.language, cfg)
    llm = make_llm(system_prompt)

    context = LLMContext(tools=tools_schema_from_neutral(TOOL_SCHEMAS))
    user_agg, assistant_agg = LLMContextAggregatorPair(context, user_params=user_params())

    pipeline = Pipeline([transport.input(), stt, user_agg, llm, tts, transport.output(), assistant_agg])
    observer = CallObserver(ctx.call_id)
    worker = PipelineWorker(pipeline, params=pipeline_params(ctx.channel),
                            observers=[observer, MetricsLogObserver()])

    # ---- tools: one generic handler -> Team B's dispatch
    async def handle_tool(params: FunctionCallParams):
        name, args = params.function_name, dict(params.arguments or {})
        ctx.add_line("tool", f"{name} {json.dumps(args, ensure_ascii=False)}")
        # shield: a barge-in cancels the LLM call, but side effects (case, SMS) must still complete
        job = asyncio.ensure_future(dispatch(name, args, ctx))
        try:
            result = await asyncio.shield(job)
        except asyncio.CancelledError:
            logger.info(f"[{ctx.call_id}] tool {name} interrupted; finishing in background")
            raise
        except Exception as e:
            logger.exception(f"[{ctx.call_id}] tool {name} failed: {e}")
            result = {"error": f"{name} failed: {e}"}
        if not isinstance(result, dict):
            result = {"result": result}
        logger.info(f"[{ctx.call_id}] tool {name} -> {json.dumps(result, ensure_ascii=False)[:300]}")
        await params.result_callback(result)

    llm.register_function(None, handle_tool)

    @llm.event_handler("on_function_calls_started")
    async def on_function_calls_started(service, function_calls):
        for fc in function_calls:
            text = filler_for(fc.function_name, ctx.language)
            if text:
                ctx.add_line("agent", text)
                await service.push_frame(TTSSpeakFrame(text, append_to_context=False))
                break  # one filler per batch is enough

    # ---- mid-call language switch (called by ctx.set_language from the switch_language tool)
    async def on_language_change(lang: str):
        logger.info(f"[{ctx.call_id}] language -> {lang}")
        if stt_language_mode() == "fixed":
            await worker.queue_frame(STTUpdateSettingsFrame(
                delta=GradiumSTTService.Settings(language=Language(voice.stt_language(lang))), service=stt))
        # pushed from the LLM so it reaches TTS before the reply that follows the tool result
        await llm.push_frame(TTSUpdateSettingsFrame(
            delta=GradiumTTSService.Settings(voice=voice.voice_for(lang, cfg)), service=tts))

    ctx.on_language_change = on_language_change

    # ---- handover / end of call (called by Team B's escalate_to_human or an end-call tool)
    async def on_transfer(target: str):
        target = (target or "human").strip()
        if target.lower() in END_TARGETS:
            ctx.add_line("system", "call ended by agent")

            async def _end():  # let the goodbye play out; don't block the tool call meanwhile
                await observer.wait_until_quiet(start_grace=3.0)
                await worker.queue_frame(EndFrame())

            _spawn(_end())
            return
        human = settings.demo_contacts.get("human")
        can_redirect = bool(ctx.channel == "phone" and call_sid and human
                            and settings.twilio_account_sid and settings.twilio_auth_token)
        if can_redirect:
            line = HANDOVER_LINES.get(ctx.language, HANDOVER_LINES["en"])
            ctx.add_line("agent", line)
            ctx.add_line("system", f"handover to human ({target}) via Twilio <Dial>")
            await llm.push_frame(TTSSpeakFrame(line, append_to_context=False))

            async def _redirect():
                await observer.wait_until_quiet()
                if serializer is not None and hasattr(serializer, "suppress_hang_up"):
                    serializer.suppress_hang_up()  # the call lives on with the human
                try:
                    await twilio_redirect_to_human(call_sid, human)
                    logger.info(f"[{ctx.call_id}] call {call_sid} redirected to human")
                except Exception as e:
                    logger.exception(f"[{ctx.call_id}] Twilio redirect failed: {e}")
                    ctx.add_line("system", f"handover failed: {e}")

            _spawn(_redirect())
        else:
            line = CALLBACK_LINES.get(ctx.language, CALLBACK_LINES["en"])
            ctx.add_line("system", f"handover requested ({target}); no live transfer in {ctx.channel} mode, "
                                   "colleague calls back")
            logger.info(f"[{ctx.call_id}] handover requested ({target}); callback promised")
            ctx.add_line("agent", line)
            await llm.push_frame(TTSSpeakFrame(line, append_to_context=False))

    ctx.on_transfer = on_transfer

    # ---- transcript
    @user_agg.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message):
        if message.content:
            ctx.add_line("guest", message.content)
            from app.context import detect_language
            lang = detect_language(message.content)
            if lang and lang != ctx.language:  # the guest speaks another language: voice + STT follow at once
                await ctx.set_language(lang)

    @assistant_agg.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(aggregator, message):
        if message.content:
            ctx.add_line("agent", message.content + (" [interrupted]" if message.interrupted else ""))

    # ---- lifecycle
    greeted = False

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport_, client):
        nonlocal greeted
        if not greeted:
            greeted = True
            await worker.queue_frame(TTSSpeakFrame(greeting(ctx)))

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport_, client):
        logger.info(f"[{ctx.call_id}] caller disconnected")
        await worker.cancel()

    logger.info(f"[{ctx.call_id}] call start channel={ctx.channel} caller={ctx.caller_number} lang={ctx.language} "
                f"turn={turn_detection_mode()} stt_lang={stt_language_mode()} delay={stt_delay_frames()} "
                f"model={settings.llm_model} voice={voice.voice_for(ctx.language, cfg)}")
    try:
        await _run_worker(worker)
    finally:
        logger.info(f"[{ctx.call_id}] call end; latency {observer.summary()}")
        try:
            from app.cases.store import append_transcript

            append_transcript(ctx)
        except Exception as e:
            logger.exception(f"[{ctx.call_id}] append_transcript failed: {e}")
    return ctx


# --------------------------------------------------------------------------------------------- outbound call

async def _complete_outbound(token: str, text: str, outcome: str) -> None:
    try:
        from app.cases import notify
    except ImportError:
        return
    fn = getattr(notify, "complete_outbound_job", None)
    if fn is None:
        logger.warning("app.cases.notify.complete_outbound_job missing; outbound result only logged")
        return
    try:
        res = fn(token, text, outcome)
        if inspect.isawaitable(res):
            await res
    except Exception as e:
        logger.exception(f"complete_outbound_job failed: {e}")


async def run_outbound_call(transport: Any, job: dict[str, Any], *, call_sid: str | None = None) -> str:
    """Arbio Ops calls a responsible person. Returns the outcome string.

    outcome: "confirmed: <note>" | "declined: <note>" | "no_confirmation"
    """
    require_keys("gradium", "gemini")
    token = job.get("token", "")
    ctx = CallContext(channel="phone", language=(job.get("language") or "de")[:2])
    cfg = voice.load_voice_config()
    outcome = "no_confirmation"

    stt = make_stt(ctx.language)
    tts = make_tts(ctx.language, cfg)
    llm = make_llm(outbound_system_prompt(job))
    context = LLMContext(
        messages=[{"role": "user", "content": "(The call was just answered. Greet them and get to the point.)"}],
        tools=tools_schema_from_neutral(OUTBOUND_TOOLS),
    )
    user_agg, assistant_agg = LLMContextAggregatorPair(context, user_params=user_params())
    pipeline = Pipeline([transport.input(), stt, user_agg, llm, tts, transport.output(), assistant_agg])
    observer = CallObserver(f"outbound-{token[:8]}")
    worker = PipelineWorker(pipeline, params=pipeline_params("phone"), observers=[observer, MetricsLogObserver()])

    async def handle_confirm(params: FunctionCallParams):
        nonlocal outcome
        args = dict(params.arguments or {})
        note = str(args.get("note") or "").strip()
        outcome = f"{'confirmed' if args.get('confirmed') else 'declined'}: {note}".rstrip(": ")
        ctx.add_line("tool", f"confirm {json.dumps(args, ensure_ascii=False)}")
        await params.result_callback({"ok": True, "next": "Say a short goodbye now."})

        async def _hang_up_after_goodbye():
            await observer.wait_until_quiet(quiet_secs=1.0, start_grace=4.0, max_wait=15.0)
            await worker.queue_frame(EndFrame())

        _spawn(_hang_up_after_goodbye())

    llm.register_function("confirm", handle_confirm)

    @user_agg.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message):
        if message.content:
            ctx.add_line("guest", message.content)  # "guest" = the person called

    @assistant_agg.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(aggregator, message):
        if message.content:
            ctx.add_line("agent", message.content)

    started = False

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport_, client):
        nonlocal started
        if not started:
            started = True
            await worker.queue_frame(LLMRunFrame())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport_, client):
        await worker.cancel()

    logger.info(f"outbound call start token={token[:8]} role={job.get('to_role')} purpose={job.get('purpose')}")
    try:
        await _run_worker(worker)
    finally:
        logger.info(f"outbound call end token={token[:8]} outcome={outcome}; latency {observer.summary()}")
        await _complete_outbound(token, transcript_text(ctx), outcome)
    return outcome


__all__ = [
    "MissingKeyError", "require_keys", "run_call", "run_outbound_call", "prepare_call",
    "tools_schema_from_neutral", "filler_for", "outbound_system_prompt", "transcript_text",
    "CallObserver", "turn_detection_mode", "stt_delay_frames", "eot_settings", "vad_stop_secs", "stt_language_mode",
]

