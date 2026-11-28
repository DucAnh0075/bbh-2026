"""Settings from voice-agent/.env. Owner: lead. Read once, import `settings` everywhere."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent  # voice-agent/
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data" / "arbio"
RUNTIME_DIR = ROOT / "runtime"  # cases, transcripts, logs (gitignored)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _caller_overrides(raw: str) -> dict[str, str]:
    """'+4917...=rsv-1,+4930...=rsv-2' -> {normalized phone: reservation id}."""
    out: dict[str, str] = {}
    for pair in filter(None, (p.strip() for p in raw.split(","))):
        phone, _, rsv = pair.partition("=")
        if phone and rsv:
            out[normalize_phone(phone)] = rsv.strip()
    return out


def normalize_phone(phone: str) -> str:
    """Keep '+' and digits only, so '+44 7700 900 890' == '+447700900890'."""
    phone = phone.strip()
    digits = "".join(c for c in phone if c.isdigit())
    return ("+" + digits) if phone.startswith("+") else digits


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY")
    llm_model: str = _env("LLM_MODEL", "gemini-4-neon")
    elevenlabs_api_key: str = _env("ELEVENLABS_API_KEY")
    voice_de: str = _env("VOICE_DE")
    voice_en: str = _env("VOICE_EN")
    voice_speed: float = float(_env("VOICE_SPEED", "1.0") or 1.0)
    voice_stability: float = float(_env("VOICE_STABILITY", "0.5") or 0.5)
    twilio_account_sid: str = _env("TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = _env("TWILIO_AUTH_TOKEN")
    twilio_phone_number: str = _env("TWILIO_PHONE_NUMBER")
    public_url: str = _env("PUBLIC_URL").rstrip("/")
    outbound_mode: str = _env("OUTBOUND_MODE", "simulated")  # simulated | live
    demo_contacts: dict[str, str] = field(default_factory=lambda: {
        "cleaning": _env("DEMO_CONTACT_CLEANING"),
        "field_ops": _env("DEMO_CONTACT_FIELD_OPS"),
        "technician": _env("DEMO_CONTACT_TECHNICIAN"),
        "human": _env("DEMO_CONTACT_HUMAN"),
    })
    caller_overrides: dict[str, str] = field(default_factory=lambda: _caller_overrides(_env("DEMO_CALLER_OVERRIDE")))
    sim_now: str = _env("SIM_NOW", "2026-11-28T10:00:00+01:00")


settings = Settings()
