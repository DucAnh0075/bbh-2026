"""Voice settings: which ElevenLabs voice speaks which language, how fast and how stable. Owner: Team A.

Precedence (later wins): built-in defaults < VOICE_DE / VOICE_EN / VOICE_SPEED / VOICE_STABILITY / TTS_MODEL
from .env < runtime/voice_elevenlabs.json (written by the /voice-settings page). The file is re-read at the start
of every call, so a change on the page applies to the next call without a restart.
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

# New file name on purpose: the old runtime/voice.json holds Gradium voice ids and Gradium speed values.
VOICE_FILE = RUNTIME_DIR / "voice_elevenlabs.json"

ELEVENLABS_API = "https://api.elevenlabs.io"
# Eleven v4 Turbo: ElevenLabs' real-time v4 model (~100 ms, 90+ languages, same price per character as Flash).
# It streams over the Text-to-Dialogue websocket, which reads stability but not speed. TTS_MODEL=eleven_flash_v2_5
# goes back to the text-to-speech websocket with the speed control.
DEFAULT_TTS_MODEL = "eleven_v4_turbo"

# ElevenLabs premade voices (multilingual with the v4, Flash and Multilingual models). The /voice-settings page also
# lists the voices of your own account (incl. Voice Library voices you added) if the key may read voices.
KNOWN_VOICES: dict[str, dict[str, str]] = {
    "EXAVITQu4vr4xnSDxMaL": {"name": "Sarah", "language": "multi", "gender": "female"},
    "FGY2WhTYpPnrIDTdsKH5": {"name": "Laura", "language": "multi", "gender": "female"},
    "Xb7hH8MSUJpSbSDYk0k2": {"name": "Alice", "language": "multi", "gender": "female"},
    "XrExE9yKIg1WjnnlVkGX": {"name": "Matilda", "language": "multi", "gender": "female"},
    "cgSgspJ2msm6clMCkdW9": {"name": "Jessica", "language": "multi", "gender": "female"},
    "JBFqnCBsd6RMkjVDRZzb": {"name": "George", "language": "multi", "gender": "male"},
    "nPczCjzI2devNBz1zQrb": {"name": "Brian", "language": "multi", "gender": "male"},
    "onwK4e9ZLuTAKqWW03F9": {"name": "Daniel", "language": "multi", "gender": "male"},
    "IKne3meq5aSn9XLyUdCD": {"name": "Charlie", "language": "multi", "gender": "male"},
}

# One multilingual voice speaks every language. Override per language on /voice-settings
# (e.g. a native German voice from the ElevenLabs Voice Library).
DEFAULT_VOICE = "EXAVITQu4vr4xnSDxMaL"  # Sarah
DEFAULT_VOICES: dict[str, str] = {lang: DEFAULT_VOICE for lang in SUPPORTED_LANGUAGES}

SPEED_RANGE = (0.7, 1.2)      # ElevenLabs speed: 1.0 = normal, lower = slower, higher = faster
STABILITY_RANGE = (0.0, 1.0)  # ElevenLabs stability: lower = more expressive / varied, higher = calmer
DEFAULT_SPEED = 1.0
DEFAULT_STABILITY = 0.5


def _clamp(value: Any, lo: float, hi: float, default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _valid_voice_id(v: Any) -> bool:
    return isinstance(v, str) and 4 <= len(v.strip()) <= 64 and v.strip().replace("-", "").replace("_", "").isalnum()


def tts_model() -> str:
    return os.environ.get("TTS_MODEL", "").strip() or DEFAULT_TTS_MODEL


def is_dialogue_model(model: str) -> bool:
    """Eleven v3 / v4 models stream over ElevenLabs' Text-to-Dialogue websocket, not the text-to-speech one."""
    return model.startswith(("eleven_v3", "eleven_v4"))


def speed_supported(model: str | None = None) -> bool:
    """Text-to-Dialogue ignores `speed`, so it only applies to Flash / Multilingual models."""
    return not is_dialogue_model(model or tts_model())


def defaults() -> dict[str, Any]:
    voices = dict(DEFAULT_VOICES)
    if settings.voice_de:
        voices["de"] = settings.voice_de
    if settings.voice_en:
        voices["en"] = settings.voice_en
    return {
        "voices": voices,
        "speed": _clamp(settings.voice_speed, *SPEED_RANGE, DEFAULT_SPEED),
        "stability": _clamp(settings.voice_stability, *STABILITY_RANGE, DEFAULT_STABILITY),
    }


def load_voice_config(path: Path | None = None) -> dict[str, Any]:
    """Current voice config: {"voices": {lang: voice_id}, "speed": float, "stability": float}."""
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
        if "stability" in saved:
            cfg["stability"] = _clamp(saved["stability"], *STABILITY_RANGE, cfg["stability"])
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
    if "stability" in update:
        saved["stability"] = _clamp(update["stability"], *STABILITY_RANGE, DEFAULT_STABILITY)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    return load_voice_config(path)


def voice_for(language: str, cfg: dict[str, Any] | None = None) -> str:
    """Voice id for a language; unknown or unconfigured languages fall back to the English voice."""
    cfg = cfg or load_voice_config()
    voices = cfg["voices"]
    return voices.get(language) or voices.get("en") or DEFAULT_VOICE


def stt_language(language: str) -> str:
    """Language code for STT and TTS. The agent speaks the SUPPORTED_LANGUAGES; anything else -> en."""
    return language if language in SUPPORTED_LANGUAGES else "en"


def voice_settings(cfg: dict[str, Any] | None = None, model: str | None = None) -> dict[str, Any]:
    """ElevenLabs voice settings the model reads (same names in the websocket and the HTTP API).
    `speed` is left out for Eleven v3 / v4, which only read stability."""
    cfg = cfg or load_voice_config()
    out: dict[str, Any] = {"stability": cfg["stability"]}
    if speed_supported(model):
        out["speed"] = cfg["speed"]
    return out


def tts_settings_kwargs(language: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Plain kwargs for the ElevenLabs TTS service settings (kept pipecat-free so it is easy to test).
    `language` stays a plain code here; the pipeline turns it into a pipecat Language. No `speed` for v3 / v4."""
    cfg = cfg or load_voice_config()
    model = tts_model()
    return {"voice": voice_for(language, cfg), "model": model, "language": stt_language(language),
            **voice_settings(cfg, model)}


def known_voices_for_ui() -> list[dict[str, str]]:
    return [{"id": vid, **meta} for vid, meta in KNOWN_VOICES.items()]


def _error_message(r: Any) -> str:
    try:
        detail = r.json().get("detail")
    except ValueError:
        return r.text[:200]
    if isinstance(detail, dict):
        return detail.get("message") or str(detail)
    return str(detail)[:200]


async def account_voices(timeout: float = 8.0) -> list[dict[str, str]]:
    """Voices of the ElevenLabs account (premade, cloned, added from the Voice Library). Free, no credits.
    Raises RuntimeError without a key or if the key may not read voices (permission voices_read)."""
    import httpx

    if not settings.elevenlabs_api_key:
        raise RuntimeError("Missing ELEVENLABS_API_KEY in voice-agent/.env")
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.get(f"{ELEVENLABS_API}/v1/voices", headers={"xi-api-key": settings.elevenlabs_api_key})
    if r.status_code != 200:
        raise RuntimeError(f"ElevenLabs {r.status_code}: {_error_message(r)}")
    out = []
    for v in r.json().get("voices") or []:
        labels = v.get("labels") or {}
        langs = sorted({x.get("language") for x in (v.get("verified_languages") or []) if x.get("language")})
        out.append({"id": v["voice_id"], "name": v.get("name") or v["voice_id"],
                    "language": ",".join(langs) or labels.get("language") or "multi",
                    "gender": labels.get("gender") or "", "category": v.get("category") or ""})
    return out


PREVIEW_TEXT = {
    "de": "Hallo, hier ist Arbio. Wie kann ich Ihnen helfen?",
    "en": "Hi, this is Arbio. How can I help you today?",
    "fr": "Bonjour, ici Arbio. Comment puis-je vous aider ?",
    "es": "Hola, le habla Arbio. ¿En qué puedo ayudarle?",
    "pt": "Olá, aqui é a Arbio. Como posso ajudar?",
}
PREVIEW_PCM_RATE = 24000  # output_format=pcm_24000: raw 16-bit mono PCM


def pcm16_to_wav(pcm: bytes, sample_rate: int = PREVIEW_PCM_RATE) -> bytes:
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
    """Synthesize a short sample over ElevenLabs' HTTP TTS API (costs credits, about 1 per character,
    Flash and v4 Turbo half). Same model, language and voice settings as in a call."""
    import httpx

    if not settings.elevenlabs_api_key:
        raise RuntimeError("Missing ELEVENLABS_API_KEY in voice-agent/.env")
    cfg = cfg or load_voice_config()
    text = (text or PREVIEW_TEXT.get(language) or PREVIEW_TEXT["en"])[:300]
    vid = (voice_id or voice_for(language, cfg)).strip()
    if not _valid_voice_id(vid):
        raise RuntimeError(f"invalid voice id {vid!r}")
    body = {"text": text, "model_id": tts_model(), "language_code": stt_language(language),
            "voice_settings": voice_settings(cfg)}
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(f"{ELEVENLABS_API}/v1/text-to-speech/{vid}",
                              params={"output_format": f"pcm_{PREVIEW_PCM_RATE}"},
                              headers={"xi-api-key": settings.elevenlabs_api_key}, json=body)
    if r.status_code != 200:
        raise RuntimeError(f"ElevenLabs {r.status_code}: {_error_message(r)}")
    return pcm16_to_wav(r.content)
