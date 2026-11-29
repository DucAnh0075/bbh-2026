"""FastAPI server: Twilio phone calls, browser test mode, voice settings. Owner: Team A.

Run from voice-agent/:  .venv/Scripts/python -m app.server   (port 7860, see docs/voice.md)

Routes
  GET  /                      demo picker: choose which guest is "calling", then opens the browser client
  GET  /call?guest=rsv-...    remembers the demo guest (cookie) and redirects to /client/
  /client/                    Pipecat prebuilt UI (SmallWebRTC); talks to /status, /start, /sessions/{id}/api/offer
  POST /twilio/voice          Twilio webhook -> TwiML <Connect><Stream> to /ws/twilio
  WS   /ws/twilio             Twilio Media Stream -> pipeline
  POST /twilio/outbound-voice?token=...   TwiML for an outbound job (Team C places the call)
  WS   /ws/twilio-outbound    outbound job media stream -> run_outbound_call
  GET/POST /api/voice, POST /api/voice/preview, GET /voice-settings
"""

from __future__ import annotations

import os

# Aikido Zen: In-App-Firewall (SQL-/Shell-Injection, SSRF, Path Traversal). Muss vor FastAPI geladen
# werden. Nur mit AIKIDO_TOKEN aktiv, damit lokale Läufe und Tests unverändert bleiben.
from dotenv import load_dotenv

load_dotenv()
if os.environ.get("AIKIDO_TOKEN", "").strip():
    import aikido_zen

    aikido_zen.protect()

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from functools import lru_cache
from html import escape
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from loguru import logger

from app import voice
from app.config import DATA_DIR, settings
from app.context import SUPPORTED_LANGUAGES, CallContext

# --------------------------------------------------------------------------------------------- demo guests

# Der Demo-Anrufer fürs Handy: Jensen Huang, Spreeufer Apartment 4 (Berlin), im Haus 26.11.–01.12., keine bekannten
# Probleme. Er ruft ohne Rufnummer an: Nam fragt nach dem Namen und findet darüber Aufenthalt und Wohnung.
DEMO_ANRUFER = "rsv-6f1a8d3c9e27"

# (scenario, reservation id, simulated time that fits the scenario) — NEU + alle 14 Arbio-Situationen S01–S14
DEMO_RESERVATIONS = [
    ("NEU", DEMO_ANRUFER, "2026-11-28T10:00:00+01:00"),
    ("S01", "rsv-3eeb36b503f1", "2026-11-28T10:00:00+01:00"),
    ("S02", "rsv-198d6c3f0eda", "2026-11-28T23:50:00+01:00"),
    ("S03", "rsv-02979f46a940", "2026-11-28T10:00:00+01:00"),
    ("S04", "rsv-03585cf0370c", "2026-11-28T10:00:00+01:00"),
    ("S05", "rsv-7d4f21c4d58c", "2026-11-28T10:00:00+01:00"),
    ("S06", "rsv-20f03ee86992", "2026-11-28T10:00:00+01:00"),
    ("S07", "rsv-42e3c5922f83", "2026-11-28T10:00:00+01:00"),
    ("S08", "rsv-e4c67947410e", "2026-11-28T10:00:00+01:00"),
    ("S09", "rsv-c3c3c18f9dec", "2026-11-28T10:00:00+01:00"),
    ("S10", "rsv-7cb7747f20b4", "2026-11-28T10:00:00+01:00"),
    ("S11", "rsv-3a2725a885d0", "2026-11-28T10:00:00+01:00"),
    ("S12", "rsv-4008fed7aa7f", "2026-11-28T10:00:00+01:00"),
    ("S13", "rsv-972e641d2606", "2026-11-28T10:00:00+01:00"),
    ("S14", "rsv-0a334b7e3d49", "2026-11-28T10:00:00+01:00"),
]
DEMO_COOKIE = "demo_guest"
UNKNOWN_PREFIX = "unknown-"  # unknown-de / unknown-en


@lru_cache(maxsize=1)
def _reservations_by_id() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads((DATA_DIR / "reservations.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logger.warning(f"cannot read reservations.json: {e}")
        return {}
    return {r.get("resourceId"): r for r in data if isinstance(r, dict)}


def lookup_reservation(rid: str) -> dict[str, Any] | None:
    """Reservation dict from Team B's store if it offers a getter, else straight from the data pack."""
    try:
        from app.arbio import store  # type: ignore[attr-defined]

        for fn_name in ("get_reservation", "reservation"):
            fn = getattr(store, fn_name, None)
            if callable(fn):
                r = fn(rid)
                if isinstance(r, dict):
                    return r
    except Exception:
        pass
    return _reservations_by_id().get(rid)


def demo_guests() -> list[dict[str, Any]]:
    out = []
    for scenario, rid, sim_now in DEMO_RESERVATIONS:
        r = lookup_reservation(rid) or {}
        g = r.get("guest") or {}
        out.append({
            "id": rid, "scenario": scenario, "name": g.get("fullName") or rid, "phone": g.get("phone"),
            "language": g.get("preferredLanguage") or "en", "listing": r.get("listingName"), "sim_now": sim_now,
        })
    out.append({"id": UNKNOWN_PREFIX + "de", "scenario": "-", "name": "Unknown caller (German)", "phone": None,
                "language": "de", "listing": None, "sim_now": None})
    out.append({"id": UNKNOWN_PREFIX + "en", "scenario": "-", "name": "Unknown caller (English)", "phone": None,
                "language": "en", "listing": None, "sim_now": None})
    return out


def browser_context(guest_id: str | None) -> CallContext:
    """CallContext for a browser call where `guest_id` (reservation id or unknown-xx) is 'calling'."""
    guest_id = guest_id or ""
    if guest_id == DEMO_ANRUFER:  # nicht vorab erkannt: Nam fragt nach dem Namen (identify_caller(name=…))
        r = lookup_reservation(guest_id) or {}
        lang = ((r.get("guest") or {}).get("preferredLanguage") or "en")[:2]
        ctx = CallContext(channel="browser", language=lang if lang in SUPPORTED_LANGUAGES else "en")
        ctx.demo_hint = guest_id  # type: ignore[attr-defined]  identify_caller falls back to him, whatever was heard
        return ctx
    if guest_id.startswith(UNKNOWN_PREFIX):
        lang = guest_id[len(UNKNOWN_PREFIX):]
        return CallContext(channel="browser", language=lang if lang in SUPPORTED_LANGUAGES else "en")
    r = lookup_reservation(guest_id) if guest_id else None
    if not r:
        return CallContext(channel="browser")
    g = r.get("guest") or {}
    lang = (g.get("preferredLanguage") or "en")[:2]
    ctx = CallContext(channel="browser", caller_number=g.get("phone"),
                      language=lang if lang in SUPPORTED_LANGUAGES else "en")
    ctx.demo_reservation_id = guest_id  # type: ignore[attr-defined]  # hint for identify_caller (see report)
    return ctx


# --------------------------------------------------------------------------------------------- helpers

def public_ws_base(request: Request) -> str:
    """wss://host of PUBLIC_URL, else of the request (ngrok forwards the public Host header)."""
    if settings.public_url:
        host = urlparse(settings.public_url).netloc or settings.public_url
    else:
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost:7860"
    return f"wss://{host}"


def twiml_stream(ws_url: str, parameters: dict[str, str]) -> str:
    from twilio.twiml.voice_response import Connect, VoiceResponse

    resp = VoiceResponse()
    connect = Connect()
    stream = connect.stream(url=ws_url)
    for k, v in parameters.items():
        if v is not None:
            stream.parameter(name=k, value=v)
    resp.append(connect)
    return str(resp)


def twiml_say_hangup(text: str) -> str:
    from twilio.twiml.voice_response import VoiceResponse

    resp = VoiceResponse()
    resp.say(text, language="en-US")
    resp.hangup()
    return str(resp)


def keys_ready() -> bool:
    return bool(settings.gradium_api_key and settings.gemini_api_key)


async def read_twilio_start(websocket: WebSocket, max_messages: int = 10) -> dict[str, Any]:
    """Read Twilio's 'connected' and 'start' messages. Returns the 'start' object."""
    for _ in range(max_messages):
        msg = json.loads(await websocket.receive_text())
        if msg.get("event") == "start":
            return msg.get("start") or {}
    raise ValueError("no Twilio 'start' message received")


def make_twilio_serializer(stream_sid: str, call_sid: str | None):
    from pipecat.serializers.twilio import TwilioFrameSerializer

    class ArbioTwilioSerializer(TwilioFrameSerializer):
        def suppress_hang_up(self) -> None:
            """After a handover the call must survive the pipeline ending, so skip the auto hang-up."""
            self._hangup_attempted = True

    can_hang_up = bool(call_sid and settings.twilio_account_sid and settings.twilio_auth_token)
    return ArbioTwilioSerializer(
        stream_sid=stream_sid,
        call_sid=call_sid,
        account_sid=settings.twilio_account_sid or None,
        auth_token=settings.twilio_auth_token or None,
        params=TwilioFrameSerializer.InputParams(auto_hang_up=can_hang_up),
    )


def make_ws_transport(websocket: WebSocket, serializer):
    from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

    return FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(audio_in_enabled=True, audio_out_enabled=True,
                                      add_wav_header=False, serializer=serializer),
    )


def get_outbound_job(token: str) -> dict[str, Any] | None:
    try:
        from app.cases import notify
    except ImportError:
        return None
    fn = getattr(notify, "get_outbound_job", None)
    if fn is None:
        logger.warning("app.cases.notify.get_outbound_job not implemented yet")
        return None
    try:
        return fn(token)
    except Exception as e:
        logger.exception(f"get_outbound_job failed: {e}")
        return None


# --------------------------------------------------------------------------------------------- app

_webrtc: dict[str, Any] = {"handler": None}
_sessions: dict[str, dict[str, Any]] = {}  # browser session id -> {"guest": ...}
_calls: set[asyncio.Task] = set()  # running browser calls (strong refs)


def webrtc_handler():
    if _webrtc["handler"] is None:
        from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequestHandler

        _webrtc["handler"] = SmallWebRTCRequestHandler()
    return _webrtc["handler"]


@asynccontextmanager
async def lifespan(app_: FastAPI):
    yield
    if _webrtc["handler"] is not None:
        await _webrtc["handler"].close()


app = FastAPI(title="Arbio voice agent", lifespan=lifespan)

try:  # Team C's case API + ops page, if present
    from app.cases.api import router as cases_router  # type: ignore[import-not-found]

    app.include_router(cases_router)
    HAS_CASES_API = True
except ImportError:
    HAS_CASES_API = False
except Exception as e:  # a broken router must not take the phone line down
    logger.exception(f"app.cases.api failed to load: {e}")
    HAS_CASES_API = False

from app.dashboard import router as dashboard_router  # noqa: E402  the team's ArbioOS dashboard, live

app.include_router(dashboard_router)

from app.phone import router as phone_router  # noqa: E402  web phone: call the agent from a phone's browser

app.include_router(phone_router)

from app.chat import router as chat_router  # noqa: E402  live AI text chat in the unified dashboard

app.include_router(chat_router)

from app.ops_ansichten import router as ops_router  # noqa: E402  Kalender und Zuständige im Owner-Dashboard

app.include_router(ops_router)

try:  # Session 2: /api/pipeline/* (Ticket-Pipeline, INTEGRATION.md §5); a broken bridge must not take the phone down
    from app.bruecke import router as pipeline_router

    app.include_router(pipeline_router)
except Exception as e:  # noqa: BLE001
    logger.exception(f"app.bruecke failed to load: {e}")

try:
    from pipecat_ai_prebuilt.frontend import PipecatPrebuiltUI

    app.mount("/client", PipecatPrebuiltUI)
    HAS_PREBUILT = True
except Exception as e:
    logger.warning(f"Pipecat prebuilt UI not available ({e}); install pipecat-ai[runner]")
    HAS_PREBUILT = False


@app.get("/health")
async def health():
    return {"ok": True, "keys": {"gradium": bool(settings.gradium_api_key), "gemini": bool(settings.gemini_api_key),
                                 "twilio": bool(settings.twilio_account_sid and settings.twilio_auth_token)},
            "public_url": settings.public_url or None, "cases_api": HAS_CASES_API, "prebuilt_ui": HAS_PREBUILT}


# ---- browser test mode

@app.get("/", response_class=HTMLResponse)
async def index():
    rows = []
    for g in demo_guests():
        sim = (f'<label><input type="checkbox" name="sim_now" value="{escape(g["sim_now"])}" checked> '
               f'set clock to {escape(g["sim_now"][11:16])}</label>') if g["sim_now"] else ""
        rows.append(
            f'<form action="/call" method="get" class="row"><input type="hidden" name="guest" value="{escape(g["id"])}">'
            f'<div><b>{escape(g["scenario"])} · {escape(g["name"])}</b><br><small>{escape(g["id"])} · '
            f'{escape(g["listing"] or "no reservation")} · caller ID {escape(g["phone"] or "none")} · '
            f'{escape(g["language"])}</small></div><div>{sim} <button>Call as this guest</button></div></form>')
    warn = "" if keys_ready() else (
        '<p class="warn">GRADIUM_API_KEY and/or GEMINI_API_KEY missing in voice-agent/.env, calls will fail.</p>')
    # Included routers show up as one entry with path '' in FastAPI 0.165, so rely on the import flag.
    ops = ('<a href="/phone"><b>Web phone</b></a> · <a href="/dashboard"><b>ArbioOS dashboard (live)</b></a> · '
           '<a href="/ops">Ops page</a> · ' if HAS_CASES_API else '<a href="/phone"><b>Web phone</b></a> · ')
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Arbio voice agent</title>
<style>body{{font-family:system-ui;max-width:760px;margin:40px auto;padding:0 16px}}
.row{{display:flex;justify-content:space-between;align-items:center;border:1px solid #ddd;border-radius:8px;
padding:12px;margin:8px 0}} .warn{{color:#b00}} button{{padding:6px 12px}}</style></head><body>
<h1>Arbio voice agent · browser test</h1>{warn}
<p>Pick who is "calling". The browser client opens; click <i>Connect</i> and talk.</p>{''.join(rows)}
<p>{ops}<a href="/voice-settings">Voice settings</a> · <a href="/health">Health</a></p></body></html>"""


@app.get("/call")
async def call(guest: str = "", sim_now: str | None = None):
    if sim_now:
        try:
            from app.sim.clock import set_now

            set_now(sim_now)
        except Exception as e:
            raise HTTPException(400, f"bad sim_now: {e}")
    resp = RedirectResponse(url="/client/", status_code=303)
    resp.set_cookie(DEMO_COOKIE, guest, max_age=3600, samesite="lax")
    return resp


@app.get("/status")
async def status():
    """Queried by the prebuilt UI to list transports."""
    return {"status": "ready", "transports": ["webrtc"]}


@app.post("/start")
async def start(request: Request):
    """Prebuilt UI start: register a session; the call starts when the WebRTC offer arrives."""
    if not keys_ready():
        raise HTTPException(503, "Missing GRADIUM_API_KEY / GEMINI_API_KEY in voice-agent/.env")
    try:
        data = await request.json()
    except Exception:
        data = {}
    body = data.get("body") or {}
    guest = body.get("guest") or request.query_params.get("guest") or request.cookies.get(DEMO_COOKIE) or ""
    sid = str(uuid.uuid4())
    _sessions[sid] = {"guest": guest}
    result: dict[str, Any] = {"sessionId": sid}
    if data.get("enableDefaultIceServers"):
        result["iceConfig"] = {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]}
    return result


async def _handle_offer(request: Request, guest: str):
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequest
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    from app.pipeline import run_call

    data = await request.json()
    offer = SmallWebRTCRequest(sdp=data["sdp"], type=data["type"], pc_id=data.get("pc_id"),
                               restart_pc=data.get("restart_pc"),
                               request_data=data.get("request_data") or data.get("requestData"))

    async def on_connection(connection):
        transport = SmallWebRTCTransport(
            webrtc_connection=connection,
            params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
        )
        ctx = browser_context(guest)
        logger.info(f"browser call {ctx.call_id} as guest={guest or 'none'} caller={ctx.caller_number}")
        task = asyncio.create_task(_run_safely(run_call(transport, ctx), ctx.call_id))
        _calls.add(task)
        task.add_done_callback(_calls.discard)

    return await webrtc_handler().handle_web_request(request=offer, webrtc_connection_callback=on_connection)


async def _handle_patch(request: Request):
    from pipecat.transports.smallwebrtc.request_handler import IceCandidate, SmallWebRTCPatchRequest

    data = await request.json()
    patch = SmallWebRTCPatchRequest(pc_id=data["pc_id"],
                                    candidates=[IceCandidate(**c) for c in data.get("candidates", [])])
    await webrtc_handler().handle_patch_request(patch)
    return {"status": "success"}


@app.post("/sessions/{session_id}/api/offer")
async def session_offer(session_id: str, request: Request):
    session = _sessions.get(session_id)
    if session is None:
        return Response("Invalid or expired session_id", status_code=404)
    return await _handle_offer(request, session.get("guest", ""))


@app.patch("/sessions/{session_id}/api/offer")
async def session_patch(session_id: str, request: Request):
    return await _handle_patch(request)


@app.post("/api/offer")
async def offer(request: Request):
    """Direct offer (clients that skip /start). Guest from ?guest= or the demo cookie."""
    if not keys_ready():
        raise HTTPException(503, "Missing GRADIUM_API_KEY / GEMINI_API_KEY in voice-agent/.env")
    guest = request.query_params.get("guest") or request.cookies.get(DEMO_COOKIE) or ""
    return await _handle_offer(request, guest)


@app.patch("/api/offer")
async def offer_patch(request: Request):
    return await _handle_patch(request)


async def _run_safely(coro, label: str):
    try:
        await coro
    except Exception as e:
        logger.exception(f"[{label}] call crashed: {e}")


# ---- Twilio inbound

@app.post("/twilio/voice")
async def twilio_voice(request: Request):
    form = await request.form()
    if not keys_ready():
        xml = twiml_say_hangup("Sorry, the Arbio voice agent is not configured yet. Goodbye.")
    else:
        xml = twiml_stream(f"{public_ws_base(request)}/ws/twilio",
                           {"from": str(form.get("From") or ""), "callSid": str(form.get("CallSid") or "")})
    return Response(content=xml, media_type="application/xml")


@app.websocket("/ws/twilio")
async def ws_twilio(websocket: WebSocket):
    from app.pipeline import MissingKeyError, run_call

    await websocket.accept()
    try:
        start_msg = await read_twilio_start(websocket)
    except Exception as e:
        logger.error(f"Twilio stream without start message: {e}")
        await websocket.close()
        return
    params = start_msg.get("customParameters") or {}
    stream_sid = start_msg.get("streamSid", "")
    call_sid = start_msg.get("callSid") or params.get("callSid")
    ctx = CallContext(channel="phone", caller_number=(params.get("from") or None))
    logger.info(f"Twilio call {call_sid} from {ctx.caller_number} -> {ctx.call_id}")
    serializer = make_twilio_serializer(stream_sid, call_sid)
    try:
        await run_call(make_ws_transport(websocket, serializer), ctx, call_sid=call_sid, serializer=serializer)
    except MissingKeyError as e:
        logger.error(str(e))
        await websocket.close()
    except Exception as e:
        logger.exception(f"[{ctx.call_id}] call crashed: {e}")


# ---- Twilio outbound (Team C creates the call with url={PUBLIC_URL}/twilio/outbound-voice?token=...)

def outbound_voice_url(token: str) -> str:
    """URL Team C passes to Twilio `calls.create(url=...)` for a live outbound job."""
    return f"{settings.public_url}/twilio/outbound-voice?token={quote(token)}"


@app.api_route("/twilio/outbound-voice", methods=["GET", "POST"])
async def twilio_outbound_voice(request: Request, token: str = ""):
    if not token or not keys_ready():
        xml = twiml_say_hangup("Sorry, this call could not be started. Goodbye.")
    else:
        xml = twiml_stream(f"{public_ws_base(request)}/ws/twilio-outbound", {"token": token})
    return Response(content=xml, media_type="application/xml")


@app.websocket("/ws/twilio-outbound")
async def ws_twilio_outbound(websocket: WebSocket):
    from app.pipeline import run_outbound_call

    await websocket.accept()
    try:
        start_msg = await read_twilio_start(websocket)
    except Exception as e:
        logger.error(f"outbound stream without start message: {e}")
        await websocket.close()
        return
    params = start_msg.get("customParameters") or {}
    token = params.get("token", "")
    job = get_outbound_job(token)
    if not job:
        logger.error(f"unknown outbound job token {token[:8]}")
        await websocket.close()
        return
    job.setdefault("token", token)
    serializer = make_twilio_serializer(start_msg.get("streamSid", ""), start_msg.get("callSid"))
    try:
        await run_outbound_call(make_ws_transport(websocket, serializer), job, call_sid=start_msg.get("callSid"))
    except Exception as e:
        logger.exception(f"outbound call crashed: {e}")


# ---- voice settings

@app.get("/api/voice")
async def get_voice(account: bool = True):
    """Voice config plus Gradium catalog voices and any custom account voices."""
    known, account_error = voice.known_voices_for_ui(), None
    if account and settings.gradium_api_key:
        try:
            seen = {v["id"] for v in known}
            known = known + [v for v in await voice.account_voices() if v["id"] not in seen]
        except Exception as e:  # noqa: BLE001  the page must work without the account list
            account_error = str(e)
    return {"config": voice.load_voice_config(), "known_voices": known, "account_error": account_error,
            "languages": list(SUPPORTED_LANGUAGES), "speed_range": voice.SPEED_RANGE,
            "temp_range": voice.TEMP_RANGE, "region": voice.GRADIUM_REGION}


@app.post("/api/voice")
async def post_voice(request: Request):
    try:
        update = await request.json()
        cfg = voice.save_voice_config(update if isinstance(update, dict) else {})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"config": cfg}


@app.post("/api/voice/preview")
async def preview_voice(request: Request):
    """Synthesize a short sample with Gradium (only on explicit click)."""
    data = await request.json()
    lang = data.get("language", "en")
    try:
        wav = await voice.preview_wav(lang, data.get("text"), voice_id=data.get("voice_id") or None)
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception as e:
        logger.exception(f"preview failed: {e}")
        return JSONResponse({"error": f"preview failed: {e}"}, status_code=502)
    return Response(content=wav, media_type="audio/wav")


VOICE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Arbio voice settings</title>
<style>body{font-family:system-ui;max-width:760px;margin:40px auto;padding:0 16px}
fieldset{border:1px solid #ddd;border-radius:8px;margin:10px 0}label{display:block;margin:6px 0}
input[type=text]{width:18em}#msg{margin-left:10px}.warn{color:#a40}</style></head><body>
<h1>Voice settings</h1><p>Gradium voices (EU). Applies from the next call. <a href="/">Back</a></p>
<p id="acct" class="warn"></p>
<div id="langs"></div>
<fieldset><legend>Delivery</legend>
<label>Speed (Gradium padding_bonus, negative = faster, 0 = normal): <input id="speed" type="range" step="0.1">
<span id="speedv"></span></label>
<label>Expressiveness (Gradium temp, 0 = calm, 1.4 = lively): <input id="temp" type="range" step="0.05">
<span id="tempv"></span></label>
</fieldset>
<button id="save">Save</button><span id="msg"></span>
<p><small>Preview synthesizes one short sentence via Gradium TTS.</small></p>
<script>
const NAMES = {de:"German",en:"English",fr:"French",es:"Spanish",pt:"Portuguese"};
let state;
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
async function load(){
  state = await (await fetch('/api/voice')).json();
  document.getElementById('acct').textContent = state.account_error
    ? 'Catalog voices listed. Account voices unavailable: ' + state.account_error : '';
  const box = document.getElementById('langs'); box.innerHTML='';
  for (const lang of state.languages){
    const cur = state.config.voices[lang] || '';
    const opts = state.known_voices.map(v=>`<option value="${esc(v.id)}" ${v.id===cur?'selected':''}>${esc(v.name)} (${esc([v.language,v.gender,v.category].filter(Boolean).join(', '))})</option>`).join('');
    const known = state.known_voices.some(v=>v.id===cur);
    box.insertAdjacentHTML('beforeend', `<fieldset><legend>${NAMES[lang]||lang}</legend>
      <label>Voice: <select id="sel-${lang}"><option value="">default</option>${opts}
      <option value="__custom" ${cur&&!known?'selected':''}>custom voice_id</option></select>
      <input type="text" id="cus-${lang}" placeholder="Gradium voice_id" value="${cur&&!known?esc(cur):''}"></label>
      <button data-lang="${lang}" class="prev">Preview</button></fieldset>`);
  }
  for (const k of ['speed','temp']){
    const el = document.getElementById(k), r = state[k+'_range'];
    el.min=r[0]; el.max=r[1]; el.value=state.config[k];
    const show=()=>document.getElementById(k+'v').textContent=el.value; el.oninput=show; show();
  }
  document.querySelectorAll('.prev').forEach(b=>b.onclick=()=>preview(b.dataset.lang));
}
function chosen(lang){
  const s=document.getElementById('sel-'+lang).value;
  return s==='__custom' ? document.getElementById('cus-'+lang).value.trim() : s;
}
async function save(){
  const voices={}; for (const l of state.languages) voices[l]=chosen(l);
  const r = await fetch('/api/voice',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({voices, speed:+document.getElementById('speed').value,
                         temp:+document.getElementById('temp').value})});
  const j = await r.json(); document.getElementById('msg').textContent = r.ok ? 'Saved.' : ('Error: '+j.detail);
  if (r.ok) load();
}
async function preview(lang){
  await save();
  document.getElementById('msg').textContent='Synthesizing...';
  const r = await fetch('/api/voice/preview',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({language:lang, voice_id:chosen(lang)||null})});
  if(!r.ok){const j=await r.json(); document.getElementById('msg').textContent='Error: '+j.error; return;}
  document.getElementById('msg').textContent='';
  new Audio(URL.createObjectURL(await r.blob())).play();
}
document.getElementById('save').onclick=save; load();
</script></body></html>"""


@app.get("/voice-settings", response_class=HTMLResponse)
async def voice_settings_page():
    return VOICE_PAGE


def main() -> None:
    import os

    import uvicorn

    port = int(os.environ.get("PORT", "7860"))
    logger.info(f"Arbio voice agent on http://localhost:{port}  (browser test: open / ; Twilio webhook: "
                f"{settings.public_url or '<PUBLIC_URL>'}/twilio/voice)")
    uvicorn.run(app, host=os.environ.get("HOST", "0.0.0.0"), port=port)


if __name__ == "__main__":
    main()
