"""Cases, actions and call transcripts. Owner: Team C.

CONTRACT (lead): keep these function names, arguments and return shapes. Team B's tools call them.

Case dict:   {"id", "type", "priority", "status", "summary", "team", "reservation_id", "unit_id",
              "call_id", "created_at", "updated_at", "actions": [Action], "guest_confirmed": bool, "fix_confirmed": bool}
             (+ "guest_name", "language" for the ops screen)
Action dict: {"id", "at", "kind", "target", "text", "status", "result"}
  kind:   "call" | "sms" | "email" | "job" | "note" | "approval_request" | "handover"
  status: "planned" | "done" | "confirmed" | "failed"

Persistence (all under runtime/, gitignored):
  runtime/cases.json                 every case, rewritten atomically (temp file + replace) after each change
  runtime/events.jsonl               one JSON line per change, for dashboards:
                                     {"seq", "id", "at", "type", "case_id", ...}
  runtime/transcripts/<call_id>.json the call context and transcript, written by append_transcript(ctx)

Event types: case_created, action_added, action_updated, case_updated, transcript (call saved),
             call_started, transcript_line (live line), outbound (any SMS/call, also without a case), reset.

Live updates: `subscribe()` returns an asyncio.Queue that receives every event dict; `unsubscribe(q)` removes it.
Publishing is thread safe (Twilio calls run in worker threads). `sync()` picks up events and cases written by
another process (e.g. scripts/text_chat.py while the server shows /ops), so the ops page follows those too.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from app.config import RUNTIME_DIR
from app.context import CallContext
from app.sim.clock import now_iso

PRIORITIES = ("urgent", "high", "medium", "low")
ACTION_KINDS = ("call", "sms", "email", "job", "note", "approval_request", "handover")
ACTION_STATUSES = ("planned", "done", "confirmed", "failed")
CASE_STATUSES = ("open", "in_progress", "waiting", "closed")

_CASES: dict[str, dict[str, Any]] = {}
_LOCK = threading.RLock()
_RUNTIME: Path = RUNTIME_DIR
_LOADED = False
_SEQ = 0
_POS = 0                       # bytes of events.jsonl already read
_CASES_MTIME: int | None = None
_RECENT: deque[dict[str, Any]] = deque(maxlen=500)
_SEEN: set[str] = set()
_SEEN_ORDER: deque[str] = deque()
_SUBSCRIBERS: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []


# ---------------------------------------------------------------- files

def runtime_dir() -> Path:
    return _RUNTIME


def _clear_memory() -> None:
    global _SEQ, _POS, _CASES_MTIME
    _CASES.clear()
    _RECENT.clear()
    _SEEN.clear()
    _SEEN_ORDER.clear()
    _SEQ = 0
    _POS = 0
    _CASES_MTIME = None


def set_runtime_dir(path: str | Path) -> None:
    """Point the store at another folder (tests). Clears the in-memory state and reloads from there."""
    global _RUNTIME, _LOADED
    with _LOCK:
        _RUNTIME = Path(path)
        _clear_memory()
        _LOADED = False


def _cases_file() -> Path:
    return _RUNTIME / "cases.json"


def _events_file() -> Path:
    return _RUNTIME / "events.jsonl"


def transcripts_dir() -> Path:
    return _RUNTIME / "transcripts"


def _atomic_write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _load_cases_file() -> None:
    global _CASES_MTIME
    f = _cases_file()
    _CASES.clear()
    _CASES_MTIME = _mtime(f)
    if _CASES_MTIME is None:
        return
    try:
        for case in json.loads(f.read_text(encoding="utf-8")):
            _CASES[case["id"]] = case
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        pass  # a broken file must not stop a live call; it is rewritten on the next change


def _remember(event: dict[str, Any]) -> bool:
    """Keep an event in memory. False if it is already known (our own line, read back from the file)."""
    global _SEQ
    eid = event.get("id")
    if eid:
        if eid in _SEEN:
            return False
        _SEEN.add(eid)
        _SEEN_ORDER.append(eid)
        if len(_SEEN_ORDER) > 5000:
            _SEEN.discard(_SEEN_ORDER.popleft())
    _RECENT.append(event)
    _SEQ = max(_SEQ, int(event.get("seq", 0) or 0))
    return True


def _read_new_events() -> list[dict[str, Any]]:
    """Read the complete lines appended to events.jsonl since the last read (by any process)."""
    global _POS, _SEQ
    path = _events_file()
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    if size < _POS:  # the file was reset by another process
        _RECENT.clear()
        _SEEN.clear()
        _SEEN_ORDER.clear()
        _SEQ = 0
        _POS = 0
    if size == _POS:
        return []
    with path.open("rb") as f:
        f.seek(_POS)
        chunk = f.read()
    end = chunk.rfind(b"\n")
    if end < 0:
        return []  # half a line, wait for the rest
    _POS += end + 1
    fresh = []
    for raw in chunk[: end + 1].splitlines():
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if _remember(event):
            fresh.append(event)
    return fresh


def _sync_locked() -> list[dict[str, Any]]:
    fresh = _read_new_events()
    if _mtime(_cases_file()) != _CASES_MTIME:
        _load_cases_file()
    return fresh


def _ensure_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    with _LOCK:
        if _LOADED:
            return
        _load_cases_file()
        _read_new_events()
        _LOADED = True


def sync() -> list[dict[str, Any]]:
    """Pick up what another process wrote (new events, cases.json) and push new events to subscribers."""
    _ensure_loaded()
    with _LOCK:
        fresh = _sync_locked()
    for event in fresh:
        _publish(event)
    return fresh


def _save() -> None:
    global _CASES_MTIME
    _atomic_write(_cases_file(), list(_CASES.values()))
    _CASES_MTIME = _mtime(_cases_file())


# ---------------------------------------------------------------- events + pub/sub

def subscribe(maxsize: int = 1000) -> asyncio.Queue:
    """Queue that receives every new event. Call from inside the event loop that will read it."""
    q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
    with _LOCK:
        _SUBSCRIBERS.append((asyncio.get_running_loop(), q))
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    with _LOCK:
        _SUBSCRIBERS[:] = [(lp, sq) for lp, sq in _SUBSCRIBERS if sq is not q]


def _put(q: asyncio.Queue, event: dict[str, Any]) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass  # a slow dashboard drops events rather than blocking a call


def _publish(event: dict[str, Any]) -> None:
    try:
        current = asyncio.get_running_loop()
    except RuntimeError:
        current = None
    for loop, q in list(_SUBSCRIBERS):
        if loop.is_closed():
            continue
        if loop is current:
            _put(q, event)
        else:
            try:
                loop.call_soon_threadsafe(_put, q, event)
            except RuntimeError:
                pass  # the loop closed in the meantime


def log_event(type: str, case_id: str | None = None, **data: Any) -> dict[str, Any]:
    """Append an event to runtime/events.jsonl and push it to all subscribers."""
    global _SEQ
    _ensure_loaded()
    with _LOCK:
        foreign = _read_new_events()  # keeps seq numbers unique when another process writes too
        _SEQ += 1
        event = {"seq": _SEQ, "id": uuid.uuid4().hex[:12], "at": now_iso(), "type": type, "case_id": case_id,
                 **data}
        path = _events_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
        _remember(event)
    for e in foreign:
        _publish(e)
    _publish(event)
    return event


def recent_events(since_seq: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    _ensure_loaded()
    with _LOCK:
        events = [e for e in _RECENT if int(e.get("seq", 0)) > since_seq]
    return events[-limit:]


# ---------------------------------------------------------------- cases

def _case_view(case: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in case.items() if k != "actions"}


def create_case(ctx: CallContext, type: str, priority: str, summary: str, team: str) -> dict[str, Any]:
    _ensure_loaded()
    at = now_iso()
    case = {
        "id": "case-" + uuid.uuid4().hex[:8],
        "type": type,
        "priority": priority if priority in PRIORITIES else "medium",
        "status": "open",
        "summary": summary,
        "team": team,
        "reservation_id": ctx.reservation_id,
        "unit_id": ctx.unit_id,
        "call_id": ctx.call_id,
        "created_at": at,
        "updated_at": at,
        "actions": [],
        "guest_confirmed": False,
        "fix_confirmed": False,
        "guest_name": ctx.guest_name,
        "language": ctx.language,
    }
    with _LOCK:
        _sync_locked()
        _CASES[case["id"]] = case
        _save()
    if case["id"] not in ctx.case_ids:
        ctx.case_ids.append(case["id"])
    log_event("case_created", case["id"], case=_case_view(case))
    return case


def add_action(case_id: str, kind: str, target: str, text: str, status: str = "done",
               result: str | None = None) -> dict[str, Any]:
    _ensure_loaded()
    action = {"id": "act-" + uuid.uuid4().hex[:8], "at": now_iso(), "kind": kind, "target": target,
              "text": text, "status": status if status in ACTION_STATUSES else "done", "result": result}
    with _LOCK:
        _sync_locked()
        case = _CASES[case_id]  # KeyError for an unknown case, as before
        case["actions"].append(action)
        case["updated_at"] = action["at"]
        if case["status"] == "open":
            case["status"] = "in_progress"
        _save()
    log_event("action_added", case_id, action=action, case=_case_view(case))
    return action


def update_action(case_id: str, action_id: str, status: str | None = None,
                  result: str | None = None) -> dict[str, Any] | None:
    """Change the status/result of an earlier action (e.g. a live call that got its answer). None if not found."""
    _ensure_loaded()
    with _LOCK:
        _sync_locked()
        case = _CASES.get(case_id)
        if case is None:
            return None
        action = next((a for a in case["actions"] if a["id"] == action_id), None)
        if action is None:
            return None
        if status in ACTION_STATUSES:
            action["status"] = status
        if result is not None:
            action["result"] = result
        case["updated_at"] = now_iso()
        _save()
    log_event("action_updated", case_id, action=action, case=_case_view(case))
    return action


def update_case(case_id: str, **fields: Any) -> dict[str, Any]:
    """Change priority, status (not 'closed', use close_case), summary or team."""
    _ensure_loaded()
    with _LOCK:
        _sync_locked()
        case = _CASES[case_id]
        for key, value in fields.items():
            if key == "priority" and value in PRIORITIES:
                case["priority"] = value
            elif key == "status" and value in CASE_STATUSES and value != "closed":
                case["status"] = value
            elif key in ("summary", "team"):
                case[key] = value
        case["updated_at"] = now_iso()
        _save()
    log_event("case_updated", case_id, case=_case_view(case))
    return case


def close_case(case_id: str, fix_confirmed: bool, guest_confirmed: bool) -> dict[str, Any]:
    """A case only closes when both the fix and the guest are confirmed (AI_POLICY). Otherwise it stays open."""
    _ensure_loaded()
    with _LOCK:
        _sync_locked()
        case = _CASES[case_id]
        case["fix_confirmed"] = bool(case["fix_confirmed"] or fix_confirmed)
        case["guest_confirmed"] = bool(case["guest_confirmed"] or guest_confirmed)
        if case["fix_confirmed"] and case["guest_confirmed"]:
            case["status"] = "closed"
        case["updated_at"] = now_iso()
        _save()
    log_event("case_updated", case_id, case=_case_view(case))
    return case


def get_case(case_id: str) -> dict[str, Any] | None:
    sync()
    return _CASES.get(case_id)


def list_cases(reservation_id: str | None = None, unit_id: str | None = None) -> list[dict[str, Any]]:
    sync()
    return [c for c in _CASES.values()
            if (reservation_id is None or c["reservation_id"] == reservation_id)
            and (unit_id is None or c["unit_id"] == unit_id)]


# ---------------------------------------------------------------- calls + transcripts

def _ctx_view(ctx: CallContext) -> dict[str, Any]:
    return {"call_id": ctx.call_id, "channel": ctx.channel, "caller_number": ctx.caller_number,
            "language": ctx.language, "started_at": ctx.started_at, "reservation_id": ctx.reservation_id,
            "unit_id": ctx.unit_id, "guest_name": ctx.guest_name, "verified": ctx.verified,
            "case_ids": list(ctx.case_ids)}


def call_started(ctx: CallContext) -> dict[str, Any]:
    """Announce a call to the ops screen. Call again after identify_caller to update guest/apartment."""
    return log_event("call_started", None, call=_ctx_view(ctx))


def transcript_line(ctx: CallContext, role: str, text: str) -> dict[str, Any]:
    """Stream one transcript line to the ops screen (does not touch ctx.transcript)."""
    return log_event("transcript_line", None, call_id=ctx.call_id, role=role, text=text,
                     call=_ctx_view(ctx))


def watch_call(ctx: CallContext) -> CallContext:
    """One line for a pipeline: announce the call and stream every ctx.add_line() to the ops screen.

    Wraps add_line on this ctx instance only (CallContext itself is unchanged). Safe to call twice.
    """
    if getattr(ctx, "_ops_watched", False):
        return ctx
    original = ctx.add_line

    def add_line(role: str, text: str) -> None:
        original(role, text)  # type: ignore[arg-type]
        try:
            transcript_line(ctx, role, text)
        except Exception:  # noqa: BLE001  the ops screen must never break a call
            pass

    ctx.add_line = add_line  # type: ignore[method-assign]
    ctx._ops_watched = True  # type: ignore[attr-defined]
    try:
        call_started(ctx)
    except Exception:  # noqa: BLE001
        pass
    return ctx


def append_transcript(ctx: CallContext) -> None:
    """Persist the call transcript at the end of the call: runtime/transcripts/<call_id>.json."""
    _ensure_loaded()
    data = {**_ctx_view(ctx), "ended_at": now_iso(),
            "transcript": [{"role": ln.role, "text": ln.text, "at": ln.at} for ln in ctx.transcript]}
    _atomic_write(transcripts_dir() / f"{_safe_id(ctx.call_id)}.json", data)
    log_event("transcript", None, call_id=ctx.call_id, lines=len(ctx.transcript), call=_ctx_view(ctx))
    return None


def _safe_id(call_id: str) -> str:
    return "".join(c for c in call_id if c.isalnum() or c in "-_") or "call"


def load_transcript(call_id: str) -> dict[str, Any] | None:
    path = transcripts_dir() / f"{_safe_id(call_id)}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- reset

def reset(transcripts: bool = True) -> None:
    """Forget all cases and events (tests, demo restart). Also deletes the runtime files."""
    global _LOADED
    with _LOCK:
        _clear_memory()
        for f in (_cases_file(), _events_file()):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        if transcripts and transcripts_dir().exists():
            shutil.rmtree(transcripts_dir(), ignore_errors=True)
        _LOADED = True
    log_event("reset", None)
