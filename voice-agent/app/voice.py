"""Voice settings: which Gradium voice speaks which language, how fast and how expressive. Owner: Team A.

Precedence (later wins): built-in defaults < VOICE_DE / VOICE_EN / VOICE_SPEED / VOICE_TEMP from .env
< runtime/voice.json (written by the /voice-settings page). The file is re-read at the start of every call,
so a change on the page applies to the next call without a restart.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from app.config import RUNTIME_DIR, settings
from app.context import SUPPORTED_LANGUAGES

log = logging.getLogger(__name__)

VOICE_FILE = RUNTIME_DIR / "voice.json"

GRADIUM_REGION = os.environ.get("GRADIUM_REGION", "eu").strip().lower() or "eu"
GRADIUM_HOST = "eu.api.gradium.ai" if GRADIUM_REGION == "eu" else "us.api.gradium.ai" if GRADIUM_REGION == "us" else "api.gradium.ai"
GRADIUM_TTS_URL = f"wss://{GRADIUM_HOST}/api/speech/tts"
GRADIUM_ASR_URL = f"wss://{GRADIUM_HOST}/api/speech/asr"
GRADIUM_API_BASE = f"https://{GRADIUM_HOST}"
GRADIUM_PCM_RATE = 48000  # "pcm" output format, same assumption as pipecat's GradiumTTSService

# Kuratierte, warme Concierge-/Support-Stimmen aus dem Gradium-Katalog (verifiziert über eu.api.gradium.ai).
KNOWN_VOICES: dict[str, dict[str, str]] = {
    # Deutsch
    "POGjiVFGry6yTV2R": {"name": "Valerie", "language": "de", "gender": "female", "category": "catalog"},
    "2A2fFf8SkDEJ8nzx": {"name": "Nele", "language": "de", "gender": "female", "category": "catalog"},
    "MxhgvuHuUER7qjmL": {"name": "Jule", "language": "de", "gender": "female", "category": "catalog"},
    "KTGOT2zKx4qk7BbF": {"name": "Carlotta", "language": "de", "gender": "female", "category": "catalog"},
    "3ZKKapPOvuWFcw9f": {"name": "Anton", "language": "de", "gender": "male", "category": "catalog"},
    "Kf5m22mROozoMWj3": {"name": "Mats", "language": "de", "gender": "male", "category": "catalog"},
    "SKaMrKh4pNVD5dLg": {"name": "Arne", "language": "de", "gender": "male", "category": "catalog"},
    # English
    "vjFyp2BcCyTlUmYb": {"name": "Everly", "language": "en", "gender": "female", "category": "catalog"},
    "MsHBgVs7A2gIyIaY": {"name": "Tamsin", "language": "en", "gender": "female", "category": "catalog"},
    "7Qu2QSs0IjinH2yU": {"name": "Elsie", "language": "en", "gender": "female", "category": "catalog"},
    "Bla6SbVMczYnOhfK": {"name": "Marlowe", "language": "en", "gender": "female", "category": "catalog"},
    "dME3IWyZBvmh1n1q": {"name": "Toby", "language": "en", "gender": "male", "category": "catalog"},
    "2rvLkgYrTjtRKncj": {"name": "Warren", "language": "en", "gender": "male", "category": "catalog"},
    # Français
    "m8gFF1h4OyN25fRO": {"name": "Clémence", "language": "fr", "gender": "female", "category": "catalog"},
    "0fvH6XAKvA748v2v": {"name": "Tiphaine", "language": "fr", "gender": "female", "category": "catalog"},
    "F7Iib4MAyHIRed0x": {"name": "Armand", "language": "fr", "gender": "male", "category": "catalog"},
    # Español
    "EQcQFGkYfMn5YJgx": {"name": "Nerea", "language": "es", "gender": "female", "category": "catalog"},
    "sVLgzKMqaptUdaY8": {"name": "Mateo", "language": "es", "gender": "male", "category": "catalog"},
    # Português
    "WKwj0aeum36qI5Yr": {"name": "Matilde", "language": "pt", "gender": "female", "category": "catalog"},
}

# Standardstimmen für Clara: warm, ruhig, einladend und natürlich im Telefon-Support.
DEFAULT_VOICES: dict[str, str] = {
    "de": "POGjiVFGry6yTV2R",  # Valerie (warm, polished, open inviting lift)
    "en": "vjFyp2BcCyTlUmYb",  # Everly (rounded, soft-edged, relaxed)
    "fr": "m8gFF1h4OyN25fRO",  # Clémence (rounded, approachable)
    "es": "EQcQFGkYfMn5YJgx",  # Nerea (rounded, gentle lift)
    "pt": "WKwj0aeum36qI5Yr",  # Matilde (rounded, calm)
}

SPEED_RANGE = (-2.0, 4.0)  # Gradium padding_bonus: negative = faster, positive = slower
TEMP_RANGE = (0.0, 1.4)    # Gradium temp: higher = more expressive / varied
DEFAULT_SPEED = 0.0
DEFAULT_TEMP = 0.7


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
        "speed": _clamp(settings.voice_speed, *SPEED_RANGE, DEFAULT_SPEED),
        "temp": _clamp(settings.voice_temp, *TEMP_RANGE, DEFAULT_TEMP),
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
        saved["speed"] = _clamp(update["speed"], *SPEED_RANGE, DEFAULT_SPEED)
    if "temp" in update:
        saved["temp"] = _clamp(update["temp"], *TEMP_RANGE, DEFAULT_TEMP)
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


async def account_voices(timeout: float = 8.0) -> list[dict[str, str]]:
    """Custom voices from the Gradium account (if any). Free call; raises RuntimeError without key."""
    import httpx

    if not settings.gradium_api_key:
        raise RuntimeError("Missing GRADIUM_API_KEY in voice-agent/.env")
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.get(f"{GRADIUM_API_BASE}/api/voices/", headers={"x-api-key": settings.gradium_api_key})
    if r.status_code != 200:
        raise RuntimeError(f"Gradium {r.status_code}: {r.text[:200]}")
    items = r.json()
    if isinstance(items, dict):
        items = items.get("voices") or []
    out = []
    for v in items:
        vid = v.get("uid") or v.get("id")
        if not vid:
            continue
        out.append({
            "id": str(vid),
            "name": v.get("name") or str(vid),
            "language": v.get("language") or "multi",
            "gender": v.get("gender") or "",
            "category": "custom",
        })
    return out


PREVIEW_TEXT = {
    "de": "Hallo, hier ist Clara von Arbio. Wie kann ich Ihnen helfen?",
    "en": "Hi, this is Clara from Arbio. How can I help you today?",
    "fr": "Bonjour, ici Clara d'Arbio. Comment puis-je vous aider ?",
    "es": "Hola, le habla Clara de Arbio. ¿En qué puedo ayudarle?",
    "pt": "Olá, aqui é a Clara da Arbio. Como posso ajudar?",
}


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
    """Synthesize a short sample over Gradium's TTS websocket (same protocol as pipecat's GradiumTTSService)."""
    import asyncio
    import base64
    import uuid

    from websockets.asyncio.client import connect

    if not settings.gradium_api_key:
        raise RuntimeError("Missing GRADIUM_API_KEY in voice-agent/.env")
    cfg = cfg or load_voice_config()
    text = (text or PREVIEW_TEXT.get(language) or PREVIEW_TEXT["en"])[:300]
    vid = (voice_id or voice_for(language, cfg)).strip()
    if not _valid_voice_id(vid):
        raise RuntimeError(f"invalid voice id {vid!r}")
    req = uuid.uuid4().hex
    setup = {
        "type": "setup",
        "output_format": "pcm",
        "voice_id": vid,
        "json_config": json.dumps(json_config(cfg)),
        "close_ws_on_eos": True,
        "client_req_id": req,
    }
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
