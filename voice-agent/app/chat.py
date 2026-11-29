"""Live-Text-Chat-API für das vereinheitlichte ArbioOS-Dashboard.

Bindet `app.textmode.TextSession` (dasselbe Gemini-Gehirn, dieselben Tools und dieselbe
Ticket-Pipeline-Brücke wie im Telefonat) direkt an HTTP-Endpunkte, damit Gäste im Dashboard
live schreiben können und sofort echte KI-Antworten, Tool-Aufrufe und Pipeline-Tickets erhalten.

    POST /api/chat/start   {guest?, sim_now?}          -> startet Sitzung + Begrüßung
    POST /api/chat/send    {call_id?, guest?, text}    -> schickt Gastnachricht, liefert KI-Antwort
    POST /api/chat/end     {call_id}                   -> beendet Sitzung
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from loguru import logger

from app.cases import store as cases_store
from app.textmode import TextSession

router = APIRouter(prefix="/api/chat")

_SESSIONS: dict[str, tuple[TextSession, asyncio.Lock]] = {}


def reset() -> None:
    """Vergisst offene Text-Sitzungen (bei Demo-Reset)."""
    _SESSIONS.clear()


def _err(text: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"fehler": text}, status_code=status)


async def _body(request: Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


async def _create_session(guest: str = "", sim_now: str | None = None) -> tuple[TextSession, asyncio.Lock, str]:
    from app.server import browser_context  # noqa: PLC0415

    if sim_now:
        try:
            from app.sim.clock import set_now  # noqa: PLC0415

            set_now(sim_now)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"chat: bad sim_now {sim_now!r}: {e}")

    ctx = browser_context(guest or "unknown-de")
    ctx.channel = "text"
    session = TextSession(ctx)
    greeting = await session.start()
    if not session.phone:
        # TextSession.start ruft call_started nur nach identify_caller mit Telefonnummer;
        # für unbekannte Gäste hier nachziehen, damit das Dashboard die Sitzung sofort anzeigt.
        cases_store.call_started(ctx)
    lock = asyncio.Lock()
    _SESSIONS[ctx.call_id] = (session, lock)
    return session, lock, greeting


def _meta(session: TextSession) -> dict[str, Any]:
    ctx = session.ctx
    return {
        "call_id": ctx.call_id,
        "guest": ctx.guest_name,
        "reservation_id": ctx.reservation_id,
        "unit_id": ctx.unit_id,
        "verified": ctx.verified,
        "language": ctx.language,
    }


@router.post("/start")
async def api_chat_start(request: Request) -> JSONResponse:
    body = await _body(request)
    guest = str(body.get("guest") or "").strip()
    sim_now = body.get("sim_now")
    try:
        session, _lock, greeting = await _create_session(guest, sim_now)
    except Exception as e:  # noqa: BLE001
        logger.exception(f"chat start failed: {e}")
        return _err(f"Chat konnte nicht gestartet werden: {e}", 503)
    return JSONResponse({"ok": True, **_meta(session), "greeting": greeting})


@router.post("/send")
async def api_chat_send(request: Request) -> JSONResponse:
    body = await _body(request)
    text = str(body.get("text") or "").strip()
    if not text:
        return _err("Feld text fehlt", 400)
    call_id = str(body.get("call_id") or "").strip()
    guest = str(body.get("guest") or "").strip()
    sim_now = body.get("sim_now")

    entry = _SESSIONS.get(call_id) if call_id else None
    greeting: str | None = None
    try:
        if entry is None:
            session, lock, greeting = await _create_session(guest, sim_now)
        else:
            session, lock = entry
        async with lock:
            before = len(session.tool_log)
            reply = await session.send(text)
            new_tools = [
                {"name": tc.name, "args": tc.args, "result": tc.result}
                for tc in session.tool_log[before:]
            ]
    except Exception as e:  # noqa: BLE001
        logger.exception(f"chat send failed: {e}")
        return _err(f"KI-Antwort fehlgeschlagen: {e}", 503)

    out: dict[str, Any] = {"ok": True, **_meta(session), "reply": reply, "tool_calls": new_tools}
    if greeting is not None:
        out["greeting"] = greeting
    return JSONResponse(out)


@router.post("/end")
async def api_chat_end(request: Request) -> JSONResponse:
    body = await _body(request)
    call_id = str(body.get("call_id") or "").strip()
    entry = _SESSIONS.pop(call_id, None) if call_id else None
    if entry is not None:
        session, _lock = entry
        try:
            await session.end()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"chat end failed: {e}")
    return JSONResponse({"ok": True})
