"""Cases API and the live ops screen. Owner: Team C. Team A mounts it: `app.include_router(cases_api.router)`.

GET  /api/cases               all cases, newest first (?reservation_id=, ?unit_id=)
GET  /api/cases/{id}          one case with its actions
GET  /api/events              events as JSON (?since=<seq>), polling fallback
GET  /api/events/stream       Server-Sent Events: replays recent events, then streams live (Last-Event-ID aware)
GET  /api/transcripts/{call}  saved transcript of a call
POST /api/demo/reset          forget cases, events and transcripts
GET  /api/lookup              apartment and guest display names for the ops page (no contact data)
GET  /ops                     the live ops page (app/cases/web/ops.html)
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from app.cases import store
from app.config import DATA_DIR

router = APIRouter()

OPS_HTML = Path(__file__).resolve().parent / "web" / "ops.html"
HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 0.5


def _sorted(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(cases, key=lambda c: c.get("updated_at") or "", reverse=True)


@router.get("/api/cases")
def api_cases(reservation_id: str | None = None, unit_id: str | None = None) -> list[dict[str, Any]]:
    return _sorted(store.list_cases(reservation_id=reservation_id, unit_id=unit_id))


@router.get("/api/cases/{case_id}")
def api_case(case_id: str) -> dict[str, Any]:
    case = store.get_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="case not found")
    return case


@router.get("/api/events")
def api_events(since: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    store.sync()
    return store.recent_events(since_seq=since, limit=limit)


def _sse(event: dict[str, Any]) -> str:
    return f"id: {event.get('seq', '')}\nevent: {event.get('type', 'message')}\n" \
           f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


async def event_stream(since: int = 0, once: bool = False,
                       is_disconnected: Any = None) -> AsyncIterator[str]:
    """Replay events after `since`, then stream new ones. once=True stops after the replay (tests)."""
    queue = store.subscribe()
    try:
        yield "retry: 2000\n\n"
        store.sync()
        known = store.recent_events()
        if known and since > int(known[-1].get("seq", 0)):
            since = 0  # the store was reset or restarted since the client's last event
        last = since
        for event in store.recent_events(since_seq=since):
            last = max(last, int(event.get("seq", 0)))
            yield _sse(event)
        if once:
            return
        idle = 0.0
        while True:
            if is_disconnected is not None and await is_disconnected():
                return
            try:
                event = await asyncio.wait_for(queue.get(), timeout=POLL_SECONDS)
            except asyncio.TimeoutError:
                store.sync()  # events written by another process (text chat, scenario) land in the queue
                idle += POLL_SECONDS
                if idle >= HEARTBEAT_SECONDS:
                    idle = 0.0
                    yield ": ping\n\n"
                continue
            idle = 0.0
            seq = int(event.get("seq", 0))
            if event.get("type") != "reset" and seq <= last:
                continue  # already sent in the replay
            last = seq  # after a reset the numbering starts again at 1
            yield _sse(event)
    finally:
        store.unsubscribe(queue)


@router.get("/api/events/stream")
async def api_events_stream(request: Request, since: int | None = None, once: bool = False) -> StreamingResponse:
    if since is None:
        try:
            since = int(request.headers.get("last-event-id", "0") or 0)
        except ValueError:
            since = 0
    return StreamingResponse(event_stream(since, once, request.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/transcripts/{call_id}")
def api_transcript(call_id: str) -> dict[str, Any]:
    if not call_id or any(not (c.isalnum() or c in "-_") for c in call_id):
        raise HTTPException(status_code=400, detail="bad call id")
    data = store.load_transcript(call_id)
    if data is None:
        raise HTTPException(status_code=404, detail="transcript not found")
    return data


_LOOKUP: dict[str, Any] | None = None


def _load_lookup() -> dict[str, Any]:
    units: dict[str, str] = {}
    reservations: dict[str, dict[str, Any]] = {}
    try:
        for u in json.loads((DATA_DIR / "units.json").read_text(encoding="utf-8")):
            units[u["resourceId"]] = ((u.get("profile") or {}).get("name")) or u["resourceId"]
        for r in json.loads((DATA_DIR / "reservations.json").read_text(encoding="utf-8")):
            g = r.get("guest") or {}
            reservations[r["resourceId"]] = {"guest": g.get("fullName"), "unit_id": r.get("unitResourceId"),
                                             "language": g.get("preferredLanguage"),
                                             "arrival": r.get("arrivalDate"), "departure": r.get("departureDate")}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"units": units, "reservations": reservations}


@router.get("/api/lookup")
def api_lookup() -> dict[str, Any]:
    global _LOOKUP
    if _LOOKUP is None:
        _LOOKUP = _load_lookup()
    return _LOOKUP


@router.post("/api/demo/reset")
def api_reset() -> dict[str, Any]:
    store.reset()
    try:
        from app.cases import notify
        notify.OUTBOUND_JOBS.clear()
    except Exception:  # noqa: BLE001
        pass
    try:
        from app import chat
        chat.reset()
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}


@router.get("/ops", include_in_schema=False)
def ops_page() -> FileResponse:
    return FileResponse(OPS_HTML, media_type="text/html")


def standalone_app() -> Any:
    """Just the ops page and the cases API, for when the voice server is not running."""
    from fastapi import FastAPI
    from fastapi.responses import RedirectResponse

    app = FastAPI(title="Arbio ops")
    app.include_router(router)
    app.add_api_route("/", lambda: RedirectResponse("/ops"), include_in_schema=False)
    return app


if __name__ == "__main__":  # python -m app.cases.api [--port 8001]
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="Serve /ops and /api/* without the voice server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    print(f"Ops page: http://{args.host}:{args.port}/ops")
    uvicorn.run(standalone_app(), host=args.host, port=args.port, log_level="warning")
