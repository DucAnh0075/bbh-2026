"""Web phone: call the agent from any phone's browser, no telephony provider. Owner: Team A.

    GET  /phone              phone UI (mobile first): pick who is calling, tap the green button, talk
    GET  /phone/qr.svg       QR code of the phone page's public URL (PUBLIC_URL, else the tunnel, else the host)
    GET  /api/phone/guests   the demo callers
    WS   /ws/phone?guest=…   the call itself

Audio runs over one WebSocket instead of WebRTC, so it works through the cloudflared / ngrok tunnel from mobile
data too (no NAT traversal, no TURN server). Wire format, see PhonePCMSerializer:

    browser -> server   binary: 16-bit mono PCM, 16 kHz
    server -> browser   binary: 16-bit mono PCM, 24 kHz
                        text:   {"type": "hello", "call_id": …}   once, before the audio starts
                                {"type": "clear"}                 guest barged in: drop the queued audio
                                {"type": "end"}                   the agent ended the call
                                {"type": "error", "message": …}

The call runs through the same pipeline as a Twilio or browser call (app.pipeline.run_call), so the live dashboard
(/dashboard) and the ops page show it like any other call.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import FileResponse, Response
from loguru import logger
from pipecat.frames.frames import AudioRawFrame, CancelFrame, EndFrame, Frame, InputAudioRawFrame, InterruptionFrame
from pipecat.serializers.base_serializer import FrameSerializer

from app import faden
from app.config import RUNTIME_DIR, settings

router = APIRouter()

PHONE_HTML = Path(__file__).with_name("phone.html")
IN_RATE = 16000   # what the page sends; same as the browser pipeline's input rate
OUT_RATE = 24000  # what the page plays; same as the browser pipeline's output rate
TUNNEL_FILE = RUNTIME_DIR / "public_url.txt"  # written by scripts/tunnel.sh while the tunnel runs

SCENARIO_HINTS = {
    "NEU": "Demo-Anrufer · im Haus bis 01.12., keine bekannten Probleme",
    "S01": "Heizung / Therme F.28, Kind im Haus",
    "S02": "Spät angekommen, kommt nicht in die Wohnung",
    "S03": "Schimmel, Kind mit Asthma",
    "S04": "Kalte Dusche / Zentralheizung Vorderhaus",
    "S05": "Garage & Waschmaschine",
    "S06": "Rauchmelder piept, Late Check-out",
    "S07": "Eine Woche verlängern (Firmenrechnung)",
    "S08": "Doppelbuchung / Umzug vor Anreise",
    "S09": "Internet ausgefallen vor wichtigem Call",
    "S10": "Lärmbeschwerde / Nachbarn rufen Polizei",
    "S11": "Bettwanzen / Schädlingsbefall",
    "S12": "Altes Versprechen / offene Entschädigung",
    "S13": "Hund mitbringen (Hausregel)",
    "S14": "Babybett & Hochstuhl (Italienisch)",
}


class PhonePCMSerializer(FrameSerializer):
    """Raw 16-bit mono PCM both ways plus tiny JSON control messages (see the module docstring)."""

    def __init__(self) -> None:
        super().__init__(FrameSerializer.InputParams(audio_in_sample_rate=IN_RATE, audio_out_sample_rate=OUT_RATE))

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, InterruptionFrame):
            await self._reset_audio_out()
            return json.dumps({"type": "clear"})
        if isinstance(frame, (EndFrame, CancelFrame)):
            return json.dumps({"type": "end"})
        if isinstance(frame, AudioRawFrame):
            return await self._resample_audio_out(frame) or None
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if not isinstance(data, (bytes, bytearray)) or not data:
            return None  # text frames (keep-alives) carry nothing for the pipeline
        audio = await self._resample_audio_in(bytes(data[: len(data) - len(data) % 2]))
        if not audio:
            return None
        return InputAudioRawFrame(audio=audio, num_channels=1, sample_rate=self._sample_rate)


def _tunnel_url() -> str:
    """The https address of the running tunnel, read per request so a new tunnel needs no server restart."""
    try:
        url = TUNNEL_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return url if url.startswith("https://") else ""


def phone_url(request: Request) -> str:
    base = settings.public_url or _tunnel_url() or (
        f"{request.url.scheme}://{request.headers.get('host', 'localhost:7860')}")
    return base.rstrip("/") + "/phone"


@router.get("/phone", include_in_schema=False)
def phone_page() -> FileResponse:
    return FileResponse(PHONE_HTML, media_type="text/html", headers={"Cache-Control": "no-store"})


@router.get("/phone/qr.svg", include_in_schema=False)
def phone_qr(request: Request) -> Response:
    import io

    import segno

    buf = io.BytesIO()  # a full SVG document (svg_inline() drops the namespace, which <img> needs)
    segno.make(phone_url(request), error="m").save(buf, kind="svg", scale=8, border=2, dark="#111", light="#fff")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.get("/api/phone/guests")
def phone_guests(request: Request) -> dict[str, Any]:
    from app.server import demo_guests, keys_ready

    guests = []
    for g in demo_guests():
        unknown = g["id"].startswith("unknown-")
        guests.append({
            "id": g["id"], "scenario": g["scenario"], "sim_now": g["sim_now"], "language": g["language"],
            "name": ("Unbekannte Nummer" if unknown else g["name"]),
            "detail": ({"de": "spricht Deutsch", "en": "spricht Englisch"}.get(g["language"], g["language"])
                       if unknown else f'{g["listing"] or ""} · {SCENARIO_HINTS.get(g["scenario"], g["scenario"])}'),
        })
    host = urlparse(phone_url(request)).netloc
    from app.server import DEMO_ANRUFER

    anrufer = next((g for g in guests if g["id"] == DEMO_ANRUFER), None)  # der einzige Anrufer auf dem Handy
    return {"guests": guests, "anrufer": anrufer, "ready": keys_ready(), "url": phone_url(request), "host": host}


@router.websocket("/ws/phone")
async def ws_phone(websocket: WebSocket, guest: str = "", sim_now: str | None = None) -> None:
    from app.pipeline import run_call
    from app.server import browser_context, keys_ready, make_ws_transport

    await websocket.accept()
    if not keys_ready():
        await websocket.send_text(json.dumps({"type": "error",
                                              "message": "GRADIUM_API_KEY / GEMINI_API_KEY fehlen in .env"}))
        await websocket.close()
        return
    if sim_now:  # scenario time, as on the browser test page (global for the server)
        try:
            from app.sim.clock import set_now

            set_now(sim_now)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"web phone: bad sim_now {sim_now!r}: {e}")
    ctx = browser_context(guest)
    faden.aufnehmen(ctx)  # one conversation across phone and chat until "Neuen Fall starten"
    logger.info(f"web phone call {ctx.call_id} as guest={guest or 'none'} caller={ctx.caller_number}")
    await websocket.send_text(json.dumps({"type": "hello", "call_id": ctx.call_id, "in_rate": IN_RATE,
                                          "out_rate": OUT_RATE}))
    try:
        await run_call(make_ws_transport(websocket, PhonePCMSerializer()), ctx)
    except Exception as e:  # noqa: BLE001  log, never crash the server
        logger.exception(f"web phone call {ctx.call_id} crashed: {e}")
