"""Cases, actions and call transcripts. Owner: Team C.

CONTRACT (lead): keep these function names, arguments and return shapes. Team B's tools call them.
This first version is a minimal working stub so B can build against it; C replaces the body
(persistence in runtime/cases.json, events for the dashboard, close rules) without changing signatures.

Case dict:   {"id", "type", "priority", "status", "summary", "team", "reservation_id", "unit_id",
              "call_id", "created_at", "updated_at", "actions": [Action], "guest_confirmed": bool, "fix_confirmed": bool}
Action dict: {"id", "at", "kind", "target", "text", "status", "result"}
  kind:   "call" | "sms" | "email" | "job" | "note" | "approval_request" | "handover"
  status: "planned" | "done" | "confirmed" | "failed"
"""

from __future__ import annotations

import uuid
from typing import Any

from app.context import CallContext
from app.sim.clock import now_iso

PRIORITIES = ("urgent", "high", "medium", "low")
_CASES: dict[str, dict[str, Any]] = {}


def create_case(ctx: CallContext, type: str, priority: str, summary: str, team: str) -> dict[str, Any]:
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
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "actions": [],
        "guest_confirmed": False,
        "fix_confirmed": False,
    }
    _CASES[case["id"]] = case
    ctx.case_ids.append(case["id"])
    return case


def add_action(case_id: str, kind: str, target: str, text: str, status: str = "done",
               result: str | None = None) -> dict[str, Any]:
    action = {"id": "act-" + uuid.uuid4().hex[:8], "at": now_iso(), "kind": kind, "target": target,
              "text": text, "status": status, "result": result}
    case = _CASES[case_id]
    case["actions"].append(action)
    case["updated_at"] = action["at"]
    return action


def close_case(case_id: str, fix_confirmed: bool, guest_confirmed: bool) -> dict[str, Any]:
    """A case only closes when both the fix and the guest are confirmed (AI_POLICY). Otherwise it stays open."""
    case = _CASES[case_id]
    case["fix_confirmed"] = case["fix_confirmed"] or fix_confirmed
    case["guest_confirmed"] = case["guest_confirmed"] or guest_confirmed
    if case["fix_confirmed"] and case["guest_confirmed"]:
        case["status"] = "closed"
    case["updated_at"] = now_iso()
    return case


def get_case(case_id: str) -> dict[str, Any] | None:
    return _CASES.get(case_id)


def list_cases(reservation_id: str | None = None, unit_id: str | None = None) -> list[dict[str, Any]]:
    return [c for c in _CASES.values()
            if (reservation_id is None or c["reservation_id"] == reservation_id)
            and (unit_id is None or c["unit_id"] == unit_id)]


def append_transcript(ctx: CallContext) -> None:
    """Persist the call transcript at the end of the call (stub: no-op)."""
    return None
