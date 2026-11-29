"""One conversation across channels.

The guest calls from the phone, hangs up and then writes in the dashboard chat (or the other way round). To the guest
that is one conversation, so the next contact takes over who they are and what was said. Switching between call and
chat is not a new conversation; only `neu()` starts one ("Neuen Fall starten" / "+" in the dashboard, picking another
guest, a demo reset or a server start).
"""

from __future__ import annotations

from app.context import SUPPORTED_LANGUAGES, CallContext

MAX_LINES = 40

_FADEN: list[CallContext] = []


def neu() -> None:
    _FADEN.clear()


def aufnehmen(ctx: CallContext) -> CallContext:
    """Make `ctx` the next contact of the thread: identity and what was said so far come along."""
    known = next((c for c in reversed(_FADEN) if c.reservation_id), None)
    if known is not None:
        ctx.reservation_id, ctx.unit_id, ctx.guest_name = known.reservation_id, known.unit_id, known.guest_name
        ctx.verified = known.verified
    if _FADEN and _FADEN[-1].language in SUPPORTED_LANGUAGES:
        ctx.language = _FADEN[-1].language
    lines = [f"{'Guest' if line.role == 'guest' else 'You'}: {line.text}"
             for c in _FADEN for line in c.transcript if line.role in ("guest", "agent")]
    ctx.earlier = lines[-MAX_LINES:]  # type: ignore[attr-defined]  read by build_system_prompt
    _FADEN.append(ctx)
    return ctx
