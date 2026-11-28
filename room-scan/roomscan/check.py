"""The cleaning check: a vision model looks at frames spread over the walk and fills the checklist.

Gemini 4 Neon when a Google key is set (GEMINI_API_KEY or GOOGLE_API_KEY), else Claude Opus 5.5 (ANTHROPIC_API_KEY);
CHECK_PROVIDER=gemini|claude forces one. Only frames leave the Mac, with every face blurred. One call per scan.
"""

import base64
import json
import os
from pathlib import Path

import cv2
import numpy as np

from roomscan.frames import blur_faces

CLAUDE_MODEL = "claude-opus-5-5"
GEMINI_MODEL = "gemini-4-neon"
GEMINI_FALLBACKS = ["gemini-4-hydrogen"]  # tried in turn when the model above stays overloaded (503/429)
PICTURES = 16  # frames sent to Claude, spread evenly over the walk
SEND_SIDE = 1024

CHECKLIST = [
    "Betten frisch bezogen und ordentlich gemacht (auch Schlafsofa, falls vorhanden)",
    "Handtücher bereitgelegt, passend zur Gästezahl",
    "Müll geleert, keine Müllsäcke oder Abfälle in der Wohnung",
    "Böden sauber (keine Krümel, Haare, Flecken)",
    "Küche: Arbeitsflächen, Spüle, Herd sauber; Geschirr sauber und weggeräumt",
    "Bad: WC, Waschbecken, Dusche/Wanne sauber; Spiegel ohne Streifen",
    "Keine Gegenstände der Vorgäste (Kleidung, Lebensmittel, Flaschen)",
    "Keine sichtbaren Schäden, kein Schimmel, keine Wasserflecken",
]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict", "summary", "rooms_seen", "checks", "issues"],
    "properties": {
        "verdict": {"type": "string", "enum": ["bereit", "nacharbeiten", "unklar"]},
        "summary": {"type": "string"},
        "rooms_seen": {"type": "array", "items": {"type": "string"}},
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["item", "status", "frame", "note"],
                "properties": {
                    "item": {"type": "string"},
                    "status": {"type": "string", "enum": ["ok", "problem", "nicht_gesehen"]},
                    "frame": {"type": "integer"},
                    "note": {"type": "string"},
                },
            },
        },
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "severity", "room", "description", "frame"],
                "properties": {
                    "kind": {"type": "string", "enum": ["sauberkeit", "schaden", "schimmel", "fehlt", "sonstiges"]},
                    "severity": {"type": "string", "enum": ["hoch", "mittel", "niedrig"]},
                    "room": {"type": "string"},
                    "description": {"type": "string"},
                    "frame": {"type": "integer"},
                },
            },
        },
    },
}

SYSTEM = """Du prüfst für eine Ferienwohnungs-Firma, ob eine Wohnung nach der Abreise-Reinigung bereit für die \
nächsten Gäste ist. Eine Reinigungskraft hat die Wohnung nach der Reinigung mit dem Handy abgefilmt; du bekommst \
Einzelbilder aus diesem Video in zeitlicher Reihenfolge, jedes mit seiner Bildnummer.

Regeln:
- Urteile nur über das, was auf den Bildern zu sehen ist. Was kein Bild zeigt, ist "nicht_gesehen", nicht "ok".
- Dieselben Dinge erscheinen oft auf mehreren Bildern. Zähle Gegenstände (z. B. Handtücher, Betten) nur einmal, \
auch wenn sie aus mehreren Blickwinkeln zu sehen sind.
- Gib bei jedem Punkt und jedem Problem die Bildnummer an, auf der man es am besten sieht; -1, wenn es kein Bild gibt.
- "bereit" nur, wenn kein Problem offen ist und alle wichtigen Punkte gesehen wurden. "nacharbeiten", sobald ein \
Problem die Gäste stören würde. "unklar", wenn zu viel nicht zu sehen war.
- Schreibe kurz und sachlich auf Deutsch, so dass die Reinigungskraft sofort weiß, was zu tun ist."""


def provider() -> str | None:
    """Which model runs the check, or None when no key is set."""
    forced = os.environ.get("CHECK_PROVIDER", "").strip().lower()
    if forced in ("gemini", "claude"):
        return forced
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude"
    return None


def _jpeg(path: Path) -> bytes:
    image = cv2.imread(str(path))
    h, w = image.shape[:2]
    scale = SEND_SIDE / max(h, w)
    if scale < 1:
        image = cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", blur_faces(image), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return jpg.tobytes()


def _task(flat: str, guests: int | None, note: str) -> str:
    task = [f"Wohnung: {flat or 'unbekannt'}"]
    if guests:
        task.append(f"Nächste Buchung: {guests} Gäste (so viele Handtuch-Sets und Schlafplätze werden gebraucht).")
    if note:
        task.append(f"Notiz der Reinigungskraft: {note}")
    task.append("Prüfe diese Punkte und gib sie in derselben Reihenfolge zurück:")
    task += [f"- {item}" for item in CHECKLIST]
    task.append("Liste darunter jedes einzelne Problem, das du siehst, auch wenn es zu keinem Punkt passt.")
    return "\n".join(task)


def check(frame_paths: list[Path], flat: str, guests: int | None, note: str) -> dict:
    """Ask the model for the checklist; return the parsed result plus model and cost data."""
    which = provider()
    if which is None:
        raise RuntimeError("Kein API-Schlüssel für die Prüfung")
    picks = [int(i) for i in sorted(set(np.linspace(0, len(frame_paths) - 1,
                                                    min(PICTURES, len(frame_paths))).round().astype(int)))]
    pictures = [(i, _jpeg(frame_paths[i])) for i in picks]
    task = _task(flat, guests, note)
    result, usage = (_gemini if which == "gemini" else _claude)(pictures, task)
    result["frames_sent"] = picks
    result["usage"] = usage
    return result


def _gemini(pictures: list[tuple[int, bytes]], task: str) -> tuple[dict, dict]:
    from google import genai
    from google.genai import errors, types

    parts: list = []
    for i, jpg in pictures:
        parts.append(f"Bild {i}")
        parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
    parts.append(task)
    # reads GEMINI_API_KEY or GOOGLE_API_KEY; 429 and 5xx ("high demand") are retried with growing pauses
    client = genai.Client(http_options=types.HttpOptions(
        retry_options=types.HttpRetryOptions(attempts=4, initial_delay=4.0, max_delay=30.0)))
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        response_mime_type="application/json",
        response_json_schema=SCHEMA,
        thinking_config=types.ThinkingConfig(thinking_level="HIGH"),
        max_output_tokens=16000,
    )
    models = [GEMINI_MODEL] + [m for m in GEMINI_FALLBACKS if m != GEMINI_MODEL]
    for model in models:
        try:
            response = client.models.generate_content(model=model, contents=parts, config=config)
            break
        except (errors.ServerError, errors.ClientError) as error:
            overloaded = isinstance(error, errors.ServerError) or error.code == 429
            if not overloaded or model == models[-1]:
                raise
    candidate = (response.candidates or [None])[0]
    reason = getattr(candidate, "finish_reason", None)
    if candidate is None or (reason is not None and reason.name != "STOP"):
        blocked = getattr(response.prompt_feedback, "block_reason", None)
        raise RuntimeError(f"Gemini hat nicht fertig geantwortet ({reason.name if reason else blocked})")
    result = json.loads(response.text)
    meta = response.usage_metadata
    out = (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)
    usage = {"model": model, "input_tokens": meta.prompt_token_count, "output_tokens": out,
             "cost_usd": round((meta.prompt_token_count or 0) * 3e-6 + out * 15e-6, 3),
             "request_id": response.response_id}
    return result, usage


def _claude(pictures: list[tuple[int, bytes]], task: str) -> tuple[dict, dict]:
    import anthropic

    content: list[dict] = []
    for i, jpg in pictures:
        content.append({"type": "text", "text": f"Bild {i}"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.standard_b64encode(jpg).decode()}})
    content.append({"type": "text", "text": task})
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=16000,
        system=SYSTEM,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # a policy decline is retried on another model inside the same call
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": content}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude hat die Prüfung abgelehnt")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Antwort von Claude war zu lang und wurde abgeschnitten")
    result = json.loads(next(b.text for b in response.content if b.type == "text"))
    u = response.usage
    usage = {"model": response.model, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
             "cost_usd": round(u.input_tokens * 4e-6 + u.output_tokens * 20e-6, 3),
             "request_id": response._request_id}
    return result, usage
