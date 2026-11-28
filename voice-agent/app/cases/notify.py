"""Outbound SMS and calls. Owner: Team C.

CONTRACT (lead): keep the signatures and the result shape. Both modes return the same shape.
OUTBOUND_MODE=simulated (default) only logs. OUTBOUND_MODE=live uses Twilio, and only ever to the
DEMO_CONTACT_* numbers (role based) or to the verified caller. Never to a number from the data pack.

Result: {"ok": bool, "mode": "simulated"|"live", "channel": "sms"|"call", "to_role": str, "to": str|None,
         "sid": str|None, "reply": str|None, "error": str|None}
  reply: in simulated mode a plausible confirmation ("CleanCrew: OK, cleaning moved to 12:00").

Routing in live mode:
  to_role "guest"   -> only the verified caller number the caller passes in `to`.
  any other role    -> only DEMO_CONTACT_<ROLE> (env) or settings.demo_contacts[role]. Without one, that single
                       message falls back to simulated.
  A number that appears anywhere in the data pack is never dialled or texted (falls back to simulated).
  Owners are never contacted directly (AI_POLICY): to_role "owner" returns ok=False.

Live calls (Team A's server handles the audio):
  place_call creates a job token in OUTBOUND_JOBS and lets Twilio fetch
  {PUBLIC_URL}/twilio/outbound-voice?token=<token>. The server reads the job with get_outbound_job(token),
  runs the conversation, then reports back with complete_outbound_job(token, transcript_text, outcome),
  outcome = "confirmed: <note>" | "declined: <note>" | "no_confirmation".
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
from functools import lru_cache
from typing import Any

from app.config import DATA_DIR, normalize_phone, settings
from app.cases import store

log = logging.getLogger("arbio.notify")

OUTBOUND_JOBS: dict[str, dict[str, Any]] = {}

ROLE_LABELS = {
    "cleaning": "Cleaning partner",
    "field_ops": "Field Ops",
    "technician": "Technician",
    "human": "Arbio on call",
    "next_guest": "Next guest",
    "guest": "Guest",
    "property_management": "Property Management",
    "building_management": "Building management",
}


# ---------------------------------------------------------------- settings (read late so tests can patch env)

def _mode() -> str:
    return (os.environ.get("OUTBOUND_MODE") or settings.outbound_mode or "simulated").strip().lower()


def _cfg(env_name: str, attr: str) -> str:
    return (os.environ.get(env_name) or getattr(settings, attr) or "").strip()


def demo_contact(role: str) -> str | None:
    """DEMO_CONTACT_<ROLE> from the environment, else settings.demo_contacts[role]."""
    env = os.environ.get(f"DEMO_CONTACT_{role.upper()}", "").strip()
    number = env or (settings.demo_contacts.get(role) or "").strip()
    return number or None


@lru_cache(maxsize=1)
def data_pack_numbers() -> frozenset[str]:
    """Every phone-like value in the data pack, normalised. These are never dialled."""
    phone_like = re.compile(r"^\+?[\d][\d\s\-/().]{6,}$")
    found: set[str] = set()

    def walk(node: Any, key: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str):
            s = node.strip()
            if ("phone" in key.lower() or s.startswith("+")) and phone_like.match(s):
                n = normalize_phone(s)
                if len(n.lstrip("+")) >= 7:
                    found.add(n)
                    found.add(n.lstrip("+"))

    for path in DATA_DIR.glob("*.json"):
        try:
            walk(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return frozenset(found)


def _is_blocked(number: str) -> bool:
    n = normalize_phone(number)
    return n in data_pack_numbers() or n.lstrip("+") in data_pack_numbers()


def resolve_live_target(to_role: str, to: str | None) -> tuple[str | None, str]:
    """Return (number to use in live mode, reason). number None means: simulate this message."""
    if _mode() != "live":
        return None, "OUTBOUND_MODE is simulated"
    if not (_cfg("TWILIO_ACCOUNT_SID", "twilio_account_sid") and _cfg("TWILIO_AUTH_TOKEN", "twilio_auth_token")
            and _cfg("TWILIO_PHONE_NUMBER", "twilio_phone_number")):
        return None, "Twilio is not configured"
    if to_role == "guest":
        number = (to or "").strip()
        if not number:
            return None, "no verified caller number"
    else:
        number = demo_contact(to_role) or ""
        if not number:
            return None, f"no DEMO_CONTACT_{to_role.upper()} set"
    if _is_blocked(number):
        return None, "number is from the data pack, never dialled"
    return normalize_phone(number), "live"


def _outbound_url(token: str, public_url: str) -> str:
    """Team A's app.server.outbound_voice_url(token) when it matches PUBLIC_URL, else the same URL built here."""
    own = f"{public_url}/twilio/outbound-voice?token={token}"
    try:
        from app.server import outbound_voice_url  # imported late: app.server imports pipecat and this module
        url = outbound_voice_url(token)
        return url if url.startswith(public_url + "/") else own
    except Exception:  # noqa: BLE001  server not available (tests, text mode)
        return own


def _twilio_client():  # patched in tests
    from twilio.rest import Client
    return Client(_cfg("TWILIO_ACCOUNT_SID", "twilio_account_sid"), _cfg("TWILIO_AUTH_TOKEN", "twilio_auth_token"))


# ---------------------------------------------------------------- simulated replies

_INSTEAD = re.compile(r"(\d{1,2}[:.]\d{2})\s*(?:instead of|statt|anstatt|rather than)\s*(\d{1,2}[:.]\d{2})", re.I)
_TIME = re.compile(r"\b(\d{1,2}[:.]\d{2})\b")


def _who(to_role: str, person_name: str | None) -> str:
    return person_name or ROLE_LABELS.get(to_role, to_role.replace("_", " ").title())


def simulated_reply(channel: str, to_role: str, purpose: str, script: str, person_name: str | None = None) -> str | None:
    """A plausible answer from the other side. Technicians never promise a date (AI_POLICY)."""
    if to_role == "guest":
        return None
    who = _who(to_role, person_name)
    text = f"{purpose} {script}"
    low = text.lower()
    m = _INSTEAD.search(text)
    times = _TIME.findall(text)
    if to_role == "cleaning":
        if m:
            return f"{who}: OK, we start at {m.group(1).replace('.', ':')} instead of {m.group(2).replace('.', ':')}."
        if times:
            return f"{who}: OK, confirmed. Cleaning starts at {times[0].replace('.', ':')}."
        return f"{who}: OK, noted. We adjust the cleaning and confirm in the app."
    if to_role == "field_ops":
        if any(w in low for w in ("battery", "batterie", "key", "schlüssel", "schluessel")):
            return f"{who}: Got it. I add the battery change and the key return to my route and confirm when done."
        if any(w in low for w in ("smoke", "rauch", "detector", "melder")):
            return f"{who}: Got it. I bring a new smoke detector and confirm once it is mounted."
        return f"{who}: Got it, it is on my list. I confirm when it is done."
    if to_role == "technician":
        if any(w in low for w in ("emergency", "notfall", "leak", "wasser", "water", "flood", "no power", "gas")):
            return f"{who}: Emergency accepted. A technician is on the way and will be there in about 60 minutes."
        return f"{who}: Received. I check my schedule and send you a time slot, I cannot promise a time yet."
    if to_role == "building_management":
        if any(w in low for w in ("emergency", "notfall", "leak", "wasser", "water", "flood")):
            return f"{who}: Emergency line: we send the caretaker to check the flat above and the pipes now."
        return f"{who}: Received, we look into it and report back."
    if to_role == "property_management":
        return f"{who}: Thanks, noted. Keep me posted on the case."
    if to_role == "human":
        return f"{who}: I have the summary and I am taking over from here."
    if to_role == "next_guest":
        return f"{who}: Thank you for letting us know!"
    if to_role in ("property_management", "building_management"):
        return f"{who}: Noted, we take care of it and update the case."
    return f"{who}: Understood ({purpose})."


# ---------------------------------------------------------------- helpers

def _result(ok: bool, mode: str, channel: str, to_role: str, to: str | None, sid: str | None = None,
            reply: str | None = None, error: str | None = None) -> dict[str, Any]:
    return {"ok": ok, "mode": mode, "channel": channel, "to_role": to_role, "to": to,
            "sid": sid, "reply": reply, "error": error}


def _record(case_id: str | None, kind: str, target: str, text: str, status: str,
            result: str | None) -> dict[str, Any] | None:
    if not case_id:
        return None
    try:
        return store.add_action(case_id, kind, target, text, status, result)
    except KeyError:
        log.warning("notify: unknown case %s, action not recorded", case_id)
        return None


def _outbound_event(res: dict[str, Any], text: str, case_id: str | None, person_name: str | None,
                    note: str | None = None) -> None:
    store.log_event("outbound", case_id, channel=res["channel"], to_role=res["to_role"], mode=res["mode"],
                    person_name=person_name, text=text, reply=res["reply"], ok=res["ok"], error=res["error"],
                    note=note)


_CODE = re.compile(r"\d[\d\s#*-]{2,}\d")


def redact(text: str) -> str:
    """Mask digit runs (access codes, key box codes) before text goes to logs, events or the case history.
    The SMS itself still carries the full text; only what we store is masked."""
    return _CODE.sub(lambda m: "•" * 4 if sum(c.isdigit() for c in m.group()) >= 4 else m.group(), text)


# ---------------------------------------------------------------- SMS

async def send_sms(to: str, text: str, to_role: str = "guest", case_id: str | None = None,
                   person_name: str | None = None) -> dict[str, Any]:
    """Text a guest (to = their verified number) or a role (to is ignored, the DEMO_CONTACT is used live)."""
    logged = redact(text)  # codes never reach logs, events or the case history
    if to_role == "owner":
        res = _result(False, "simulated", "sms", to_role, None,
                      error="Owners are only contacted by property management, never directly (AI_POLICY).")
        _outbound_event(res, logged, case_id, person_name)
        return res

    number, reason = resolve_live_target(to_role, to)
    target = _who(to_role, person_name)
    if number:
        try:
            client = _twilio_client()
            msg = await asyncio.to_thread(client.messages.create, to=number,
                                          from_=_cfg("TWILIO_PHONE_NUMBER", "twilio_phone_number"), body=text)
            res = _result(True, "live", "sms", to_role, number, sid=getattr(msg, "sid", None))
            _record(case_id, "sms", target, logged, "done", "sent")
        except Exception as e:  # noqa: BLE001  Twilio errors must not break the call
            log.exception("send_sms failed")
            res = _result(False, "live", "sms", to_role, number, error=f"SMS failed: {e}")
            _record(case_id, "sms", target, logged, "failed", str(e))
        _outbound_event(res, logged, case_id, person_name)
        return res

    reply = simulated_reply("sms", to_role, "sms", text, person_name)
    shown_to = to if to_role == "guest" else None
    res = _result(True, "simulated", "sms", to_role, shown_to, reply=reply)
    _record(case_id, "sms", target, logged, "confirmed" if reply else "done", reply or "sent (simulated)")
    log.info("SMS (simulated, %s) to %s: %s", reason, to_role, logged)
    _outbound_event(res, logged, case_id, person_name, note=reason)
    return res


# ---------------------------------------------------------------- calls

async def place_call(to_role: str, purpose: str, script: str, person_name: str | None = None,
                     case_id: str | None = None, language: str = "en") -> dict[str, Any]:
    """Call a responsible person (cleaning, field_ops, technician, human)."""
    if to_role == "owner":
        res = _result(False, "simulated", "call", to_role, None,
                      error="Owners are only contacted by property management, never directly (AI_POLICY).")
        _outbound_event(res, script, case_id, person_name)
        return res

    number, reason = resolve_live_target(to_role, None)
    public_url = _cfg("PUBLIC_URL", "public_url").rstrip("/")
    if number and not public_url:
        number, reason = None, "PUBLIC_URL is not set"
    target = _who(to_role, person_name)
    summary = f"{purpose}: {script}" if purpose else script

    if number:
        token = secrets.token_urlsafe(16)
        job = {"token": token, "purpose": purpose, "script": script, "to_role": to_role,
               "person_name": person_name, "language": language, "case_id": case_id,
               "status": "dialing", "action_id": None, "call_sid": None}
        OUTBOUND_JOBS[token] = job
        # record first: Twilio may fetch the job (and even finish the call) before calls.create returns
        action = _record(case_id, "call", target, summary, "planned", "calling…")
        job["action_id"] = action["id"] if action else None
        try:
            client = _twilio_client()
            call = await asyncio.to_thread(client.calls.create, to=number,
                                           from_=_cfg("TWILIO_PHONE_NUMBER", "twilio_phone_number"),
                                           url=_outbound_url(token, public_url))
            job["call_sid"] = getattr(call, "sid", None)
            res = _result(True, "live", "call", to_role, number, sid=job["call_sid"],
                          reply=f"Calling {target} now, the answer will be logged on the case.")
        except Exception as e:  # noqa: BLE001
            log.exception("place_call failed")
            OUTBOUND_JOBS.pop(token, None)
            res = _result(False, "live", "call", to_role, number, error=f"Call failed: {e}")
            if case_id and job["action_id"]:
                store.update_action(case_id, job["action_id"], status="failed", result=str(e))
        _outbound_event(res, summary, case_id, person_name)
        return res

    reply = simulated_reply("call", to_role, purpose, script, person_name)
    res = _result(True, "simulated", "call", to_role, None, reply=reply)
    _record(case_id, "call", target, summary, "confirmed", reply)
    log.info("CALL (simulated, %s) to %s: %s", reason, to_role, summary)
    _outbound_event(res, summary, case_id, person_name, note=reason)
    return res


def get_outbound_job(token: str) -> dict[str, Any] | None:
    """For Team A's /twilio/outbound-voice: what this call is about."""
    job = OUTBOUND_JOBS.get(token or "")
    if job is None:
        return None
    return {k: job[k] for k in ("token", "purpose", "script", "to_role", "person_name", "language", "case_id")}


def parse_outcome(outcome: str) -> tuple[str, str]:
    """Team A's outcome string -> (action status, note).

    "confirmed: <note>" -> confirmed · "declined: <note>" -> failed · "no_confirmation" (or anything else) -> failed.
    No answer is not a yes (AI_POLICY).
    """
    head, _, note = (outcome or "").partition(":")
    head, note = head.strip().lower(), note.strip()
    if head == "confirmed":
        return "confirmed", note or "confirmed"
    if head in ("declined", "failed"):
        return "failed", f"declined: {note}" if note else "declined"
    return "failed", "no confirmation"


def complete_outbound_job(token: str, transcript_text: str, outcome: str) -> dict[str, Any] | None:
    """Team A reports the end of an outbound call (see parse_outcome for the outcome strings).

    Updates the call action on the case (planned -> confirmed/failed) and returns the job, or None if unknown.
    """
    job = OUTBOUND_JOBS.get(token or "")
    if job is None:
        return None
    status, note = parse_outcome(outcome)
    job["status"] = status
    job["outcome"] = outcome
    job["transcript"] = transcript_text
    result = note if len(note) <= 500 else note[:497] + "…"
    case_id = job.get("case_id")
    if case_id:
        updated = None
        if job.get("action_id"):
            updated = store.update_action(case_id, job["action_id"], status=status, result=result)
        if updated is None:
            _record(case_id, "call", _who(job["to_role"], job.get("person_name")),
                    f"{job['purpose']}: call finished", status, result)
    store.log_event("outbound", case_id, channel="call", to_role=job["to_role"], mode="live",
                    person_name=job.get("person_name"), text=job["purpose"], reply=result,
                    ok=status == "confirmed", error=None, note="call completed", transcript=transcript_text)
    return dict(job)
