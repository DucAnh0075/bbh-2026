"""Outbound SMS and calls. Owner: Team C.

CONTRACT (lead): keep the signatures and the result shape. Both modes return the same shape.
OUTBOUND_MODE=simulated (default) only logs. OUTBOUND_MODE=live uses Twilio, and only ever to the
DEMO_CONTACT_* numbers (role based) or to the verified caller. Never to a number from the data pack.

Result: {"ok": bool, "mode": "simulated"|"live", "channel": "sms"|"call", "to_role": str, "to": str|None,
         "sid": str|None, "reply": str|None, "error": str|None}
  reply: in simulated mode a plausible confirmation ("CleanCrew: OK, cleaning moved to 12:00").
"""

from __future__ import annotations

from typing import Any


async def send_sms(to: str, text: str, to_role: str = "guest") -> dict[str, Any]:
    """Text a guest (to = their verified number) or a role. Stub: simulated only."""
    return {"ok": True, "mode": "simulated", "channel": "sms", "to_role": to_role, "to": to,
            "sid": None, "reply": None, "error": None}


async def place_call(to_role: str, purpose: str, script: str, person_name: str | None = None) -> dict[str, Any]:
    """Call a responsible person (cleaning, field_ops, technician, human). Stub: simulated only."""
    return {"ok": True, "mode": "simulated", "channel": "call", "to_role": to_role, "to": None,
            "sid": None, "reply": f"{person_name or to_role}: understood ({purpose}).", "error": None}
