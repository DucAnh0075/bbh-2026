"""CallContext: one object per call, passed to every tool. Owner: lead. Shared contract for A, B and C.

Change it only through the lead, so the three parts stay compatible.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Literal

from app.sim.clock import now_iso

Channel = Literal["phone", "browser", "text"]
Role = Literal["guest", "agent", "tool", "system"]

# Languages the agent speaks and hears. Anything else falls back to English.
SUPPORTED_LANGUAGES = ("de", "en", "fr", "es", "pt")


_STOPWORDS = {
    "de": {"ich", "und", "nicht", "das", "ist", "wir", "sie", "bitte", "hallo", "danke", "es", "die", "der", "ein",
           "eine", "haben", "kann", "können", "mit", "auf", "noch", "auch", "hier", "gibt", "wohnung", "was", "wie"},
    "en": {"the", "and", "is", "my", "you", "please", "hello", "thanks", "it", "we", "can", "with", "not", "have",
           "this", "there", "what", "how", "apartment", "door", "i'm", "don't", "of", "to"},
    "fr": {"je", "et", "est", "pas", "le", "la", "les", "nous", "vous", "bonjour", "merci", "une", "appartement"},
    "es": {"yo", "y", "es", "no", "el", "los", "las", "nosotros", "hola", "gracias", "una", "apartamento", "por"},
    "pt": {"eu", "e", "é", "não", "os", "as", "nós", "olá", "obrigado", "obrigada", "uma", "apartamento", "você"},
}


def detect_language(text: str) -> str | None:
    """Cheap stop-word guess of the guest's language, so voice and recognition follow a switch at once.
    Returns None when the text is too short or unclear."""
    words = [w.strip(".,!?;:\"'()").lower() for w in text.split()]
    if len(words) < 3:
        return None
    scores = {lang: sum(w in sw for w in words) for lang, sw in _STOPWORDS.items()}
    best = max(scores, key=scores.get)
    second = sorted(scores.values())[-2]
    return best if scores[best] >= 2 and scores[best] > second else None


@dataclass
class TranscriptLine:
    role: Role
    text: str
    at: str  # ISO time from the simulated clock


@dataclass
class CallContext:
    channel: Channel
    caller_number: str | None = None      # E.164 as delivered by Twilio, None in browser/text mode
    language: str = "en"                   # current conversation language (ISO 639-1)
    demo_reservation_id: str | None = None  # browser/text mode: which demo guest is "calling" (wins over phone)
    call_id: str = field(default_factory=lambda: "call-" + uuid.uuid4().hex[:12])
    started_at: str = field(default_factory=now_iso)

    # Filled by identify_caller (Team B)
    reservation_id: str | None = None
    unit_id: str | None = None
    guest_name: str | None = None
    verified: bool = False                 # identity confirmed (phone match, or name + booking detail)

    # Filled by the case tools (Team B via Team C's store)
    case_ids: list[str] = field(default_factory=list)
    transcript: list[TranscriptLine] = field(default_factory=list)

    # Set by the voice pipeline (Team A). Tools call it to switch STT language and TTS voice mid-call.
    on_language_change: Callable[[str], Awaitable[None]] | None = None
    # Set by the voice pipeline (Team A). Tools call it to end or transfer the call.
    on_transfer: Callable[[str], Awaitable[None]] | None = None

    def add_line(self, role: Role, text: str) -> None:
        self.transcript.append(TranscriptLine(role=role, text=text, at=now_iso()))

    async def set_language(self, lang: str) -> str:
        lang = (lang or "en").lower()[:2]
        if lang not in SUPPORTED_LANGUAGES:
            lang = "en"
        if lang != self.language:
            self.language = lang
            if self.on_language_change:
                await self.on_language_change(lang)
        return lang
