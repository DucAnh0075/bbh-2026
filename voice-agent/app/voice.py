"""Voice settings: which Gradium voice speaks which language, how fast and how expressive. Owner: Team A.

Precedence (later wins): built-in defaults < VOICE_DE / VOICE_EN / VOICE_SPEED / VOICE_TEMP from .env
< runtime/voice.json (written by the /voice-settings page). The file is re-read at the start of every call,
so a change on the page applies to the next call without a restart.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from app.config import RUNTIME_DIR, settings
from app.context import SUPPORTED_LANGUAGES

log = logging.getLogger(__name__)

VOICE_FILE = RUNTIME_DIR / "voice.json"

# Gradium library voices we know the ids of (from the Gradium docs).
KNOWN_VOICES: dict[str, dict[str, str]] = {
    "MxhgvuHuUER7qjmL": {"name": "Jule", "language": "de", "gender": "female"},
    "SKaMrKh4pNVD5dLg": {"name": "Arne", "language": "de", "gender": "male"},
    "Bla6SbVMczYnOhfK": {"name": "Marlowe", "language": "en", "gender": "female"},
    "2rvLkgYrTjtRKncj": {"name": "Warren", "language": "en", "gender": "male"},
    "0fvH6XAKvA748v2v": {"name": "Tiphaine", "language": "fr", "gender": "female"},
    "F7Iib4MAyHIRed0x": {"name": "Armand", "language": "fr", "gender": "male"},
}

# es / pt: no verified Gradium library ids yet, so they fall back to the English voice.
# Paste a Spanish / Portuguese voice id on /voice-settings once known.
DEFAULT_VOICES: dict[str, str] = {
    "de": "MxhgvuHuUER7qjmL",  # Jule
    "en": "Bla6SbVMczYnOhfK",  # Marlowe
    "fr": "0fvH6XAKvA748v2v",  # Tiphaine
}

SPEED_RANGE = (-2.0, 4.0)  # Gradium padding_bonus: negative = faster, positive = slower
TEMP_RANGE = (0.0, 1.4)    # Gradium temp: higher = more expressive / varied


def _clamp(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _valid_voice_id(v: Any) -> bool:
    return isinstance(v, str) and 4 <= len(v.strip()) <= 64 and v.strip().replace("-", "").replace("_", "").isalnum()


def defaults() -> dict[str, Any]:
    voices = dict(DEFAULT_VOICES)
    if settings.voice_de:
        voices["de"] = settings.voice_de
    if settings.voice_en:
        voices["en"] = settings.voice_en
    return {
        "voices": voices,
        "speed": _clamp(settings.voice_speed, *SPEED_RANGE, 0.0),
        "temp": _clamp(settings.voice_temp, *TEMP_RANGE, 0.7),
    }


def load_voice_config(path: Path | None = None) -> dict[str, Any]:
    """Current voice config: {"voices": {lang: voice_id}, "speed": float, "temp": float}."""
    cfg = defaults()
    path = path or VOICE_FILE
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            log.warning("ignoring unreadable %s: %s", path, e)
            saved = {}
        for lang, vid in (saved.get("voices") or {}).items():
            if lang in SUPPORTED_LANGUAGES and _valid_voice_id(vid):
                cfg["voices"][lang] = vid.strip()
        if "speed" in saved:
            cfg["speed"] = _clamp(saved["speed"], *SPEED_RANGE, cfg["speed"])
        if "temp" in saved:
            cfg["temp"] = _clamp(saved["temp"], *TEMP_RANGE, cfg["temp"])
    return cfg


def save_voice_config(update: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Merge a partial update into the saved config and persist it. Invalid fields raise ValueError."""
    path = path or VOICE_FILE
    saved: dict[str, Any] = {}
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
    voices = dict(saved.get("voices") or {})
    for lang, vid in (update.get("voices") or {}).items():
        if lang not in SUPPORTED_LANGUAGES:
            raise ValueError(f"unsupported language {lang!r}")
        if vid in (None, ""):
            voices.pop(lang, None)  # back to default
        elif _valid_voice_id(vid):
            voices[lang] = vid.strip()
        else:
            raise ValueError(f"invalid voice id for {lang}: {vid!r}")
    saved["voices"] = voices
    if "speed" in update:
        saved["speed"] = _clamp(update["speed"], *SPEED_RANGE, 0.0)
    if "temp" in update:
        saved["temp"] = _clamp(update["temp"], *TEMP_RANGE, 0.7)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    return load_voice_config(path)


def voice_for(language: str, cfg: dict[str, Any] | None = None) -> str:
    """Voice id for a language; unknown or unconfigured languages fall back to the English voice."""
    cfg = cfg or load_voice_config()
    voices = cfg["voices"]
    return voices.get(language) or voices.get("en") or DEFAULT_VOICES["en"]


def json_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Gradium TTS json_config: tempo and expressiveness."""
    cfg = cfg or load_voice_config()
    return {"padding_bonus": cfg["speed"], "temp": cfg["temp"]}


def stt_language(language: str) -> str:
    """Gradium STT language code. Gradium hears en, fr, es, pt, de; anything else -> en."""
    return language if language in SUPPORTED_LANGUAGES else "en"


def tts_settings_kwargs(language: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Plain kwargs for GradiumTTSService.Settings (kept pipecat-free so it is easy to test)."""
    cfg = cfg or load_voice_config()
    return {"voice": voice_for(language, cfg), "json_config": json_config(cfg)}


def known_voices_for_ui() -> list[dict[str, str]]:
    return [{"id": vid, **meta} for vid, meta in KNOWN_VOICES.items()]


PREVIEW_TEXT = {
    "de": "Hallo, hier ist Arbio. Wie kann ich Ihnen helfen?",
    "en": "Hi, this is Arbio. How can I help you today?",
    "fr": "Bonjour, ici Arbio. Comment puis-je vous aider ?",
    "es": "Hola, le habla Arbio. ¿En qué puedo ayudarle?",
    "pt": "Olá, aqui é a Arbio. Como posso ajudar?",
}
GRADIUM_TTS_URL = "wss://api.gradium.ai/api/speech/tts"
GRADIUM_PCM_RATE = 48000  # "pcm" output format, same assumption as pipecat's GradiumTTSService


def pcm16_to_wav(pcm: bytes, sample_rate: int = GRADIUM_PCM_RATE) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


async def preview_wav(language: str, text: str | None = None, cfg: dict[str, Any] | None = None,
                      voice_id: str | None = None, timeout: float = 20.0) -> bytes:
    """Synthesize a short sample over Gradium's TTS websocket (costs ~1 credit per character).

    Same message protocol as pipecat's GradiumTTSService: setup -> text -> end_of_stream, then read audio.
    """
    import asyncio
    import base64
    import uuid

    from websockets.asyncio.client import connect

    if not settings.gradium_api_key:
        raise RuntimeError("Missing GRADIUM_API_KEY in voice-agent/.env")
    cfg = cfg or load_voice_config()
    text = (text or PREVIEW_TEXT.get(language) or PREVIEW_TEXT["en"])[:300]
    req = uuid.uuid4().hex
    setup = {"type": "setup", "output_format": "pcm", "voice_id": voice_id or voice_for(language, cfg),
             "json_config": json.dumps(json_config(cfg)), "close_ws_on_eos": True, "client_req_id": req}
    audio = bytearray()

    async def _run():
        async with connect(GRADIUM_TTS_URL, additional_headers={"x-api-key": settings.gradium_api_key}) as ws:
            await ws.send(json.dumps(setup))
            await ws.send(json.dumps({"type": "text", "text": text, "client_req_id": req}))
            await ws.send(json.dumps({"type": "end_of_stream", "client_req_id": req}))
            async for raw in ws:
                msg = json.loads(raw)
                if msg.get("type") == "audio":
                    audio.extend(base64.b64decode(msg["audio"]))
                elif msg.get("type") == "end_of_stream":
                    break
                elif msg.get("type") == "error":
                    raise RuntimeError(f"Gradium error: {msg.get('message', msg)}")

    await asyncio.wait_for(_run(), timeout)
    return pcm16_to_wav(bytes(audio))
