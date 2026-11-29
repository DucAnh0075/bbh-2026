"""Tools for the LLM. Owner: Team B.

CONTRACT (lead):
  TOOL_SCHEMAS: list of provider-neutral tool definitions
      {"name": str, "description": str, "properties": {json-schema props}, "required": [str]}
      Team A converts them to Pipecat FunctionSchema / ToolsSchema, so the LLM stays swappable.
  async dispatch(name, args, ctx) -> dict
      Always returns a JSON-serialisable dict. Never raises for expected problems;
      return {"error": "..."} instead so the agent can say something sensible.
  FILLER: dict[tool name -> {lang: short sentence}] the voice says while a slow tool runs (optional).

Before the greeting the voice layer calls dispatch("identify_caller", {"phone": ctx.caller_number}, ctx) (or the
helper `await prepare_call(ctx)`). A phone equal to ctx.caller_number counts as caller id (verified); in browser
mode `ctx.demo_reservation_id` (optional attribute) wins. Then build_system_prompt(ctx) already holds the stay.
`ctx.on_transfer("end")` hangs up (end_call). There is no handover to a human: the AI solves every case.

Rules built into the tools (not only into the prompt):
  * No tool result ever contains an access code, key box code or door code. Codes only leave by SMS, only for
    ctx.reservation_id, only when ctx.verified, only to the live caller id of a phone call. In browser/text mode, or
    if the caller id is a data-pack number, the SMS goes out with to=None, to_role="guest" and notify routes it.
  * Owners are never contacted. A request to reach the owner goes to property management.
  * Money, moves, hotels and refunds are never granted by a tool: they become an approval_request on the case.
  * Every action is logged on the call's case (app.cases.store).
"""

from __future__ import annotations

import logging
import os
import re
from datetime import date, timedelta
from typing import Any, Awaitable, Callable

from app import bruecke  # Ticket-Pipeline (PIPELINE=an|aus, Standard aus = alter Weg)
from app.arbio import store
from app.arbio.state import STATE
from app.cases import notify
from app.config import normalize_phone
from app.cases import store as cases
from app.context import CallContext
from app.sim.clock import now

log = logging.getLogger(__name__)

# The AI decides goodwill itself within these limits (.env). Above them it offers the maximum.
AUTO_COMPENSATION_MAX_PCT = float(os.environ.get("AUTO_COMPENSATION_MAX_PCT", "30") or 30)
HOTEL_MAX_EUR = float(os.environ.get("HOTEL_MAX_EUR", "180") or 180)

# ------------------------------------------------------------------------------------------------------- schemas

def _s(desc: str, enum: list[str] | None = None, type_: str = "string") -> dict[str, Any]:
    out: dict[str, Any] = {"type": type_, "description": desc}
    if enum:
        out["enum"] = enum
    return out


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "identify_caller",
        "description": "Find the caller's booking. Without arguments it uses the caller's phone number. If that "
                       "fails, ask for the full name plus ONE detail (booking reference, arrival date or apartment) "
                       "and call again. The apartment alone also works. Call before anything about a booking.",
        "properties": {
            "name": _s("Guest's full name as said on the phone"),
            "booking_reference": _s("Booking reference / confirmation number"),
            "arrival_date": _s("Arrival date, YYYY-MM-DD"),
            "apartment": _s("Apartment name or number, e.g. 'Top 7' or 'Studio 11'"),
            "phone": _s("A phone number the guest says (only if different from the caller id)"),
        },
        "required": [],
    },
    {
        "name": "get_stay_context",
        "description": "Full details of the caller's stay: booking, apartment, check-in steps, equipment with "
                       "status, house rules, Lexikon entries, open jobs, today's cleaning/arrivals, known building "
                       "problems and earlier messages. Pass a topic (e.g. 'smoke detector', 'heating') to get only "
                       "the matching Lexikon entries and equipment.",
        "properties": {"topic": _s("Optional topic to focus on")},
        "required": [],
    },
    {
        "name": "search_knowledge",
        "description": "Search the Apartment Lexikon of the caller's flat (unit, building, property, city) for a "
                       "question, e.g. 'boiler F.28', 'luggage', 'pets'. Returns entries with date and author.",
        "properties": {"query": _s("What to look for")},
        "required": ["query"],
    },
    {
        "name": "get_lock_status",
        "description": "Status of every door on the way in: online/offline, battery, last seen, whether a remote "
                       "unlock is possible, code validity window and the backup key option. Never contains codes.",
        "properties": {},
        "required": [],
    },
    {
        "name": "send_access_instructions_sms",
        "description": "Text door code, backup key box instructions, wifi or check-in steps to the verified caller's "
                       "phone. The ONLY way to give codes or passwords: never say them on the phone.",
        "properties": {"what": _s("What to send", ["door_code", "backup_key", "wifi", "check_in_steps"])},
        "required": ["what"],
    },
    {
        "name": "remote_unlock",
        "description": "Open the apartment door remotely for the verified guest. Only works if the lock is online.",
        "properties": {"door": _s("Which door", ["apartment_door", "building_door", "main_gate"])},
        "required": [],
    },
    {
        "name": "check_cleaning_plan",
        "description": "Departure, cleaning time and next arrival for the caller's flat on a day, with the latest "
                       "possible check-out and earliest possible check-in. Use before any late check-out or early "
                       "check-in answer.",
        "properties": {"date": _s("YYYY-MM-DD, default: the relevant day of the stay")},
        "required": [],
    },
    {
        "name": "move_cleaning",
        "description": "Move the cleaning of the caller's flat to a new start time and call the cleaning partner "
                       "to confirm. Refuses if the cleaning would then clash with the next guest's check-in.",
        "properties": {
            "new_time": _s("New start time HH:MM"),
            "reason": _s("Short reason for the cleaner"),
            "date": _s("YYYY-MM-DD, default today"),
        },
        "required": ["new_time", "reason"],
    },
    {
        "name": "cancel_stay",
        "description": "The guest wants to cancel the rest of the stay and leave early (e.g. 'cancel my room', 'I'm "
                       "going home', 'cancel everything'). Shortens the booking, refunds the unused nights, cancels "
                       "the urgent technician visit (the flat is repaired before the next guest) and blocks the flat. "
                       "Use this, not offer_goodwill(refund), when the guest leaves.",
        "properties": {"reason": _s("Why the guest leaves (the problem)")},
        "required": ["reason"],
    },
    {
        "name": "offer_goodwill",
        "description": "You decide goodwill yourself, applied at once. late_checkout / early_checkin: free when the "
                       "cleaning plan allows it (check-out, door code and cleaning move together). compensation: "
                       "money back up to the limit (returns the maximum if the guest asks for more). refund: unused "
                       "nights. hotel: Arbio covers a hotel night up to the limit. For a move use relocate_guest.",
        "properties": {
            "kind": _s("Type of goodwill", ["late_checkout", "early_checkin", "compensation", "refund",
                                            "move", "hotel", "other"]),
            "time": _s("For late_checkout / early_checkin: requested time HH:MM (empty = best possible)"),
            "amount_eur": _s("For compensation/hotel: amount the guest asks for (empty = what you offer)",
                             type_="number"),
            "nights": _s("For refund: number of unused nights", type_="integer"),
            "reason": _s("Why (the problem during the stay)"),
        },
        "required": ["kind", "reason"],
    },
    {
        "name": "check_availability",
        "description": "Free apartments: same flat first (extension), then same building, then same city. "
                       "Without dates it checks the rest of the current stay (for a move). Give dates only for an "
                       "extension.",
        "properties": {
            "start_date": _s("First night YYYY-MM-DD"),
            "end_date": _s("Departure day YYYY-MM-DD"),
            "guests": _s("Number of guests", type_="integer"),
        },
        "required": [],
    },
    {
        "name": "create_case",
        "description": "Open a case (ticket) for a problem. Usually not needed: action tools open one "
                       "automatically. Use for a second, separate problem.",
        "properties": {
            "type": _s("Short type, e.g. smoke_detector, lockout, heating, late_checkout, wifi, noise"),
            "priority": _s("urgent = now, high = 2 h, medium = today, low = 24 h",
                           ["urgent", "high", "medium", "low"]),
            "summary": _s("One sentence"),
            "team": _s("Owning team", ["guest_comm", "property_management", "guest_experience", "central_ops",
                                       "finops"]),
        },
        "required": ["type", "priority", "summary"],
    },
    {
        "name": "create_job",
        "description": "Put a job into the cleaning and repair plan (repair, lock battery, key return, item "
                       "delivery, extra cleaning) with a priority-based due time.",
        "properties": {
            "kind": _s("Job type", ["repair", "battery", "key_return", "replace_item", "deliver_item",
                                    "extra_cleaning"]),
            "title": _s("Short job title, e.g. 'Replace smoke detector in the kids room'"),
            "priority": _s("urgent, high, medium, low", ["urgent", "high", "medium", "low"]),
            "details": _s("What exactly, where, what was tried"),
        },
        "required": ["kind", "title", "priority"],
    },
    {
        "name": "notify_person",
        "description": "Call or text the responsible person (looked up from the data) and get a confirmation. "
                       "Owners are never contacted directly: that request goes to property management.",
        "properties": {
            "role": _s("Who", ["cleaning", "field_ops", "technician", "property_management",
                               "building_management", "owner"]),
            "message": _s("What they need to know or do, in one or two sentences"),
            "channel": _s("call for urgent, sms otherwise", ["call", "sms"]),
            "trade": _s("For technicians: heating, plumbing, electric, appliance, pest"),
        },
        "required": ["role", "message"],
    },
    {
        "name": "inform_next_guest",
        "description": "Text the next guest of this flat (e.g. from when the flat is ready). Never share the "
                       "caller's details with them, and never share theirs with the caller.",
        "properties": {"message": _s("The text for the next guest, in their language")},
        "required": ["message"],
    },
    {
        "name": "update_lexikon",
        "description": "Record a changed fact: mark a device as broken / to be replaced, or add a note to the "
                       "flat's Lexikon (with the source).",
        "properties": {
            "note": _s("The fact, short"),
            "item": _s("Equipment name if a device changed, e.g. 'Smoke detector'"),
            "status": _s("New equipment status", ["operational", "out_of_order", "maintenance", "not_available",
                                                  "to_be_replaced"]),
        },
        "required": ["note"],
    },
    {
        "name": "handle_emergency",
        "description": "Urgent problem: water leak or water from the ceiling, flooding, no power, gas smell, fire "
                       "risk, broken front door, injury. Calls the right emergency technician and the building "
                       "management, and informs the on-call property manager, all in the background. You stay with "
                       "the guest and keep solving it yourself (there is no handover). If life may be at risk, tell "
                       "the guest to call 112 first.",
        "properties": {
            "what": _s("What happened, where, since when, one or two sentences"),
            "trade": _s("Which technician", ["plumbing", "electric", "heating", "locksmith", "other"]),
            "building_wide": _s("True if it comes from the building (ceiling, staircase, neighbours, central "
                                "heating, front door)", type_="boolean"),
            "danger_to_life": _s("True for fire, gas smell, injury, water near electrics", type_="boolean"),
        },
        "required": ["what", "trade"],
    },
    {
        "name": "relocate_guest",
        "description": "Move the guest to another free apartment right now when their flat cannot be used (leak, "
                       "mould, pests, no heating without fix today, double booking). Use an option from "
                       "check_availability. Books it, sends the new address and check-in steps by SMS, blocks the old "
                       "flat and sets up cleaning. Ask the guest first if they agree.",
        "properties": {
            "apartment": _s("Name of the new apartment from check_availability"),
            "reason": _s("Why the guest has to move"),
        },
        "required": ["apartment", "reason"],
    },
    {
        "name": "end_call",
        "description": "End the call when the guest says goodbye or has nothing else. Call confirm_resolution first. "
                       "The call ends right after your goodbye sentence.",
        "properties": {},
        "required": [],
    },
    {
        "name": "switch_language",
        "description": "Switch voice and speech recognition when the guest speaks another language.",
        "properties": {"language": _s("ISO 639-1 code, e.g. de, en, fr, es, pt")},
        "required": ["language"],
    },
    {
        "name": "confirm_resolution",
        "description": "Record that a problem is solved or resolved itself so open cases close and any unnecessary "
                       "technician/repair jobs and costs are cancelled immediately. ALWAYS call this right away "
                       "when the guest confirms a fix worked OR says a previously reported issue works again on its "
                       "own / was a false alarm / they no longer need a technician (set self_resolved=true). A case "
                       "only closes when both fix_confirmed and guest_confirmed are true.",
        "properties": {
            "fix_confirmed": _s("The problem is really fixed (not only planned)", type_="boolean"),
            "guest_confirmed": _s("The guest said it is solved / agreed", type_="boolean"),
            "self_resolved": _s("True ONLY if the guest says a previously reported issue works again on its own / "
                                "was a false alarm / no technician needed anymore (e.g. 'oh geht doch', 'works again')",
                                type_="boolean"),
            "summary": _s("One sentence: outcome and any follow-up"),
        },
        "required": ["fix_confirmed", "guest_confirmed", "summary"],
    },
]

FILLER: dict[str, dict[str, str]] = {
    # identify_caller / get_stay_context are fast: no filler, the answer follows right away
    "search_knowledge": {"de": "Ich schaue kurz in unsere Unterlagen.", "en": "Let me check our notes."},
    "get_lock_status": {"de": "Ich prüfe gerade das Türschloss.", "en": "I'm checking the door lock right now."},
    "send_access_instructions_sms": {"de": "Ich schicke Ihnen das gleich per SMS.",
                                     "en": "I'm sending that to you by text now."},
    "remote_unlock": {"de": "Ich versuche, die Tür aus der Ferne zu öffnen.",
                      "en": "I'm trying to open the door remotely."},
    "check_cleaning_plan": {"de": "Ich schaue in den Reinigungsplan.", "en": "Let me look at the cleaning plan."},
    "move_cleaning": {"de": "Ich spreche kurz mit der Reinigung.", "en": "I'm checking with the cleaning team."},
    "offer_goodwill": {"de": "Einen Moment, ich trage das ein.", "en": "One moment, I'm setting that up."},
    "check_availability": {"de": "Ich schaue, was frei ist.", "en": "Let me see what's available."},
    "notify_person": {"de": "Ich gebe das gleich weiter.", "en": "I'm passing that on right now."},
    "inform_next_guest": {"de": "Ich gebe den nächsten Gästen Bescheid.", "en": "I'll let the next guests know."},
    "handle_emergency": {"de": "Ich alarmiere sofort den Notdienst.", "en": "I'm alerting the emergency service now."},
    "relocate_guest": {"de": "Ich buche Ihnen jetzt die neue Wohnung.", "en": "I'm booking the new apartment now."},
    "cancel_stay": {"de": "Ich storniere das für Sie.", "en": "I'm cancelling that for you."},
}

PRIORITY_DUE = {"urgent": timedelta(0), "high": timedelta(hours=2), "low": timedelta(hours=24)}


# ------------------------------------------------------------------------------------------------------- helpers

def _t(ctx: CallContext, de: str, en: str) -> str:
    return de if ctx.language == "de" else en


def _due(priority: str) -> str:
    n = now()
    if priority in PRIORITY_DUE:
        due = n + PRIORITY_DUE[priority]
    else:  # medium: same working day
        due = n.replace(hour=18, minute=0, second=0, microsecond=0)
        if due <= n:
            due = n + timedelta(hours=4)
    return due.isoformat(timespec="minutes")


def _tail(phone: str | None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-2:] if digits else "?"


def _case(ctx: CallContext, type_: str, priority: str, summary: str, team: str = "guest_comm") -> dict:
    """The call's open case (created on first use). One call = one guest problem, unless create_case is used."""
    for cid in ctx.case_ids:
        c = cases.get_case(cid)
        if c and c["status"] != "closed":
            if _RANK.get(priority, 9) < _RANK.get(c["priority"], 9) and hasattr(cases, "update_case"):
                c = cases.update_case(cid, priority=priority)  # an urgent step raises the case priority
            return c
    return cases.create_case(ctx, type_, priority, summary, team)


_RANK = {"urgent": 0, "high": 1, "medium": 2, "low": 3}


def _act(ctx: CallContext, kind: str, target: str, text: str, status: str = "done", result: str | None = None,
         type_: str = "guest_request", priority: str = "medium", team: str = "guest_comm") -> dict:
    case = _case(ctx, type_, priority, text, team)
    cases.add_action(case["id"], kind, target, text, status, result)
    return case


def _need_booking(ctx: CallContext) -> dict | None:
    if not ctx.reservation_id or not store.reservation(ctx.reservation_id):
        return {"error": "caller not identified yet: call identify_caller first (ask name + booking detail)"}
    return None


def _need_verified(ctx: CallContext) -> dict | None:
    return _need_booking(ctx) or (None if ctx.verified else {
        "error": "identity not verified: ask for the full name and the booking reference or arrival date, "
                 "then call identify_caller"})


def _lang_for(languages: list[str] | None) -> str:
    return "de" if not languages or "de" in languages else "en"


def _stay_summary(r: dict) -> dict:
    g = store.guest_summary(r)
    u = store.unit_view(r["unitResourceId"])
    out = {
        "guest": g["guest"], "apartment": g["apartment"], "address": u["address"], "where": u["location"],
        "arrival": g["arrival"], "departure": g["departure"], "check_in_from": g["check_in_time"],
        "check_out_until": g["check_out_time"], "phase": g["phase"], "guests": g["guests"],
    }
    for k in ("children", "pets", "eta", "notes", "invoice_to"):
        if g.get(k):
            out[k] = g[k]
    if g["unpaid_extras"] or (g["open_amount"] > 0 and g["payment"] not in ("awaiting_charge", "paid")):
        out["payment"] = {"state": g["payment"], "open_eur": g["open_amount"], "unpaid_extras": g["unpaid_extras"]}
    return out


def _relevant_day(r: dict) -> str:
    today = now().date().isoformat()
    if r["arrivalDate"] >= today:
        return r["arrivalDate"]
    return r["departureDate"] if r["departureDate"] >= today else today


def _sms_target(ctx: CallContext) -> str | None:
    """The only number a guest SMS may go to: the live caller id of a phone call. Never a number from the data pack.

    In browser / text test mode (and if the caller id equals a data-pack number) this is None and the SMS is sent
    with to=None, to_role="guest": app.cases.notify routes it (simulated log, or the verified demo phone).
    """
    if ctx.channel != "phone" or not ctx.caller_number:
        return None
    return None if normalize_phone(ctx.caller_number) in _datapack_phones() else ctx.caller_number


def _datapack_phones() -> set[str]:
    out = set()
    for r in store.data().reservations_list:
        for k in ("phone", "reservationPagePhone"):
            if r["guest"].get(k):
                out.add(normalize_phone(r["guest"][k]))
    return out


# --------------------------------------------------------------------------------------------------------- tools

def _aehnlich(frage: str, ziel: str) -> float:
    """Token similarity 0..1: every spoken token against its best match in the target ("wang" ~ "huang")."""
    from difflib import SequenceMatcher

    f = [t for t in re.split(r"[^a-z0-9]+", store.fold(frage)) if t]
    z = [t for t in re.split(r"[^a-z0-9]+", store.fold(ziel)) if t]
    if not f or not z:
        return 0.0
    def paar(a: str, b: str) -> float:
        if a.isdigit() or b.isdigit():
            return 1.0 if a == b else 0.0
        return SequenceMatcher(None, a, b).ratio()
    return sum(max(paar(t, u) for u in z) for t in f) / len(f)


def _aehnlicher_aufenthalt(name: str, apartment: str) -> dict | None:
    """The current stay whose guest name or apartment is clearly the most similar to what was heard."""
    jetzt = [r for r in store.all_reservations()
             if store.stay_phase(r) in ("in_house", "arriving_today", "departing_today")]
    wertung = []
    for r in jetzt:
        n = _aehnlich(name, r["guest"].get("fullName") or "") if name else 0.0
        a = _aehnlich(apartment, store.unit_name(r["unitResourceId"]) or "") if apartment else 0.0
        wertung.append((max(n if n >= 0.75 else 0.0, a if a >= 0.75 else 0.0) + 0.1 * (n + a), r))
    wertung.sort(key=lambda x: x[0], reverse=True)
    if not wertung or wertung[0][0] < 0.8:
        return None
    if len(wertung) > 1 and wertung[0][0] - wertung[1][0] < 0.1:
        return None  # two guests sound alike: ask for a detail
    return wertung[0][1]


async def identify_caller(args: dict, ctx: CallContext) -> dict:
    name = (args.get("name") or "").strip()
    spoken_phone = (args.get("phone") or "").strip()
    match: dict | None = None
    verified = False
    how = None
    others = 0
    if name:
        hits = store.find_by_name(name, args.get("booking_reference"), args.get("arrival_date"),
                                  args.get("apartment"))
        if spoken_phone:  # name + phone the guest says counts as a detail
            p = normalize_phone(spoken_phone).lstrip("+")
            hits = [(r, d or ("phone" if normalize_phone(r["guest"].get("phone") or "")
                                 .lstrip("+") == p else None)) for r, d in hits]
            hits.sort(key=lambda x: x[1] is None)
        here = [r for r, _ in hits if store.stay_phase(r) in ("in_house", "arriving_today", "departing_today")]
        if hits and hits[0][1]:
            match, verified, how = hits[0][0], True, f"name + {hits[0][1]}"
            others = sum(1 for _, d in hits if d) - 1
        elif len(here) == 1:
            # the name belongs to exactly one guest staying with us right now: that is the caller's stay
            # (not verified: problems in the flat are handled, booking details and codes still need a detail)
            match, how = here[0], "name (only current stay with that name, not verified)"
        elif hits:
            return {"found": False, "name_matches": len(hits),
                    "ask": "Name found. Ask for ONE detail to confirm: booking reference, arrival date or apartment."}
    demo_rid = getattr(ctx, "demo_reservation_id", None)  # browser test mode: the guest picked in the UI
    if match is None and not name and demo_rid and store.reservation(demo_rid):
        match, verified, how = store.reservation(demo_rid), True, "browser demo guest"
    if match is None and not name:
        phone = spoken_phone or ctx.caller_number
        # caller id counts (also when the pipeline passes it as `phone`); a number someone just says does not
        is_caller_id = bool(ctx.caller_number) and (
            not spoken_phone or normalize_phone(spoken_phone) == normalize_phone(ctx.caller_number))
        match, cands = store.find_by_phone(phone)
        if match:
            verified = is_caller_id
            how = "caller id" if verified else "spoken phone number (not verified)"
            others = len(cands) - 1
    if match is None and (args.get("apartment") or "").strip():
        # a caller who only knows where they are staying: the guest in that apartment right now (not verified)
        apt = store.fold(args["apartment"])
        here = [r for r in store.all_reservations()
                if store.stay_phase(r) in ("in_house", "arriving_today", "departing_today")
                and len(apt) >= 3 and (apt in store.fold(store.unit_name(r["unitResourceId"]) or "")
                                       or store.fold(store.unit_name(r["unitResourceId"]) or "?") in apt)]
        inside = [r for r in here if r["lifecycleState"] == "during_stay"]  # turnover day: who is in there now
        here = inside if len(inside) == 1 else here
        if len(here) == 1:
            match, how = here[0], "apartment (current stay, not verified)"
        elif len(here) > 1:
            return {"found": False, "ask": "Several stays match that apartment. Ask for the full name."}
    confirm = None
    if match is None and (name or (args.get("apartment") or "").strip()):
        # Speech recognition mishears names and places ("Jensen Wang", "Sperrufer 4"): take the clearly most similar
        # guest who is staying with us right now (not verified; Nam confirms the name with the caller).
        match = _aehnlicher_aufenthalt(name, args.get("apartment") or "")
        if match is not None:
            how = "similar name or apartment (current stay, not verified)"
            confirm = f"Heard '{name or args.get('apartment')}'. Confirm with the guest: {match['guest'].get('fullName')}?"
    hint = getattr(ctx, "demo_hint", None)  # web phone demo caller: we know who is calling, only the name is asked
    if match is None and hint and store.reservation(hint):
        match, how = store.reservation(hint), "demo caller (not verified)"
    if match is None:
        return {"found": False,
                "ask": "No booking found. Ask for the full name and the apartment, booking reference or arrival date."}

    ctx.reservation_id = match["resourceId"]
    ctx.unit_id = match["unitResourceId"]
    ctx.guest_name = match["guest"].get("fullName")
    ctx.verified = ctx.verified or verified
    lang = await ctx.set_language(match["guest"].get("preferredLanguage") or ctx.language)
    out = {"found": True, "verified": ctx.verified, "matched_by": how, "language": lang,
           **({"confirm": confirm} if confirm else {}),
           "stay": _stay_summary(match), "messages_so_far": store.message_digest(match["resourceId"], limit=6)}
    if others > 0:
        out["other_bookings_with_same_contact"] = others
    if not ctx.verified:
        out["ask"] = ("Not verified: before sharing booking details or codes, confirm the name and the booking "
                      "reference or arrival date. A problem in the apartment needs no verification: take the "
                      "report and act on it now (create_job / handle_emergency).")
    return out


async def get_stay_context(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    r = store.reservation(ctx.reservation_id)
    uid = r["unitResourceId"]
    u = store.unit_view(uid)
    topic = (args.get("topic") or "").strip()
    eq = u["equipment"]
    kn = store.knowledge_for_unit(uid, topic or None)
    if topic:
        eq = [e for e in eq if store._matches(topic, f"{e['name']} {e.get('notes') or ''} {e.get('location')}")]
    out: dict[str, Any] = {
        "booking": _stay_summary(r),
        "apartment": {
            "name": u["name"], "address": u["address"], "where": u["location"], "building": u["building"],
            "max_guests": u["max_guests"], "bedrooms": u["bedrooms"], "max_pets": u["max_pets"],
            "fees": [f"{f['name']} {f['amount']} {f['currency']}" for f in u["fees"]],
            "technical": u["technical"], "laundry": (u["facilities"] or {}).get("laundry"),
            "wifi_network": (u["wifi"] or {}).get("ssid"), "wifi_password": "by SMS only",
            "elevator": (u["elevator"] or {}).get("instructions"),
            "parking": (u["parking"] or {}).get("instructions"),
        },
        "equipment": [f"{e['name']} ({e['location']}): {e['status']}"
                      + (f", {e['status_note']}" if e["status_note"] else "")
                      + (f", {e['notes']}" if e["notes"] else "") for e in eq],
        "lexikon": [{"title": k["title"], "text": store._clip(k["body"], 700 if topic else 350),
                     "from": f"{k['layer']}, {k['author']}, {k['revised_at']}"
                             + (", maybe outdated" if k["maybe_outdated"] else "")} for k in kn],
    }
    if not topic:
        out["check_in_steps"] = [f"{s['order']}. {s['name']}: {store.redact(s['instructions'])}"
                                 for s in u["check_in_steps"]]
        out["house_rules"] = {"check_out": r.get("checkOutTime"),
                              "check_out_steps": [c["description"] for c in u["check_out_instructions"] or []],
                              "emergency": [c["description"] for c in u["fire_safety"] or []]}
        out["internal_notes"] = [f"{n['layer']}: {store.redact(store._clip(n['text'], 300))}" for n in u["notes"]]
        out["open_jobs"] = [store.job_brief(j) for j in store.jobs(unit_id=uid, open_only=True)
                            if (j.get("scheduledDate") or "9999") <= r["departureDate"] or not j.get("scheduledDate")
                            ][:6]
        out["cleaning_plan"] = store.turnover(uid, _relevant_day(r))
        out["building_alerts"] = store.building_alerts(uid)
        out["messages"] = store.message_digest(r["resourceId"], limit=8)
        out["cases"] = [{"id": c["id"], "type": c["type"], "status": c["status"], "summary": c["summary"]}
                        for c in cases.list_cases(reservation_id=r["resourceId"])]
    return out


async def search_knowledge(args: dict, ctx: CallContext) -> dict:
    if not ctx.unit_id:
        return {"error": "caller not identified yet: call identify_caller first"}
    kn = store.knowledge_for_unit(ctx.unit_id, args.get("query") or "")
    return {"results": [{"title": k["title"], "text": store._clip(k["body"], 900), "language": k["language"],
                         "from": f"{k['layer']}, {k['author']}, {k['revised_at']}",
                         "maybe_outdated": k["maybe_outdated"]} for k in kn[:4]] or "nothing found"}


async def get_lock_status(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    r = store.reservation(ctx.reservation_id)
    uid = r["unitResourceId"]
    devices = store.devices_for_unit(uid)
    codes = store.access_codes(r["resourceId"])
    backup = store.backup_access(uid)
    door = next((d for d in devices if d["provider"] == "vendor_b"), None)
    out: dict[str, Any] = {
        "doors": [{"step": d["step"], "status": d["status"], "battery": d["battery"], "last_seen": d["last_seen"],
                   "remote_unlock_possible": d["remote_unlock_possible"]} for d in devices],
        "guest_code": ({"status": codes[0]["status"], "valid_from": codes[0]["validFrom"][:16],
                        "valid_until": codes[0]["validUntil"][:16], "same_code_for_all_doors": len(
                            {c["code"] for c in codes}) == 1} if codes else "no code on file"),
        "backup_key": {"available": backup["available"], "where": backup["location"],
                       "code_on_file": backup["code_on_file"],
                       "how_to_give": "send_access_instructions_sms with what=backup_key"},
    }
    knowledge = store.knowledge_for_unit(uid, "keypad lock battery")
    if knowledge:
        out["lexikon"] = store._clip(knowledge[0]["body"], 300)
    if door and not door["online"]:
        out["diagnosis"] = (f"Apartment lock offline (battery {door['battery']}%, last seen "
                            f"{(door['last_seen'] or '')[11:16]}). Remote unlock impossible. Use the backup key by "
                            "SMS and create a battery job.")
    elif door and door["battery_low"]:
        out["diagnosis"] = f"Apartment lock online but battery low ({door['battery']}%). Create a battery job."
    return out


def _sms_text(ctx: CallContext, what: str, r: dict) -> tuple[str | None, str, dict]:
    """(sms text with secrets, redacted text for the case log, extra info) or (None, error, {})."""
    u = store.unit_view(r["unitResourceId"])
    de = ctx.language == "de"
    first = r["guest"].get("firstName") or ""
    extra: dict[str, Any] = {}
    if what == "door_code":
        codes = [c for c in store.access_codes(r["resourceId"]) if c["status"] in ("active", "scheduled")]
        if not codes:
            return None, "no valid door code for this booking (stay over or not set up): offer relocate_guest or send backup_key instructions", {}
        code = codes[0]
        steps = " ".join(f"{s['order']}. {s['name']}: {s['instructions']}" for s in u["check_in_steps"]
                         if s["classification"] != "backup")
        frm, until = code["validFrom"][:16].replace("T", " "), code["validUntil"][:16].replace("T", " ")
        text = (f"Hallo {first}, Ihr persönlicher Code für alle Türen: {code['code']} (gültig {frm} bis {until}). "
                f"{steps}" if de else
                f"Hi {first}, your personal code for all doors: {code['code']} (valid {frm} to {until}). {steps}")
    elif what == "backup_key":
        b = store.backup_access(r["unitResourceId"])
        if not b["available"] or not b["code_candidates"]:
            return None, "no backup key box code on file for this flat: call field_ops (notify_person)", {}
        main, alt = b["code_candidates"][0], (b["code_candidates"][1:] or [None])[0]
        where = re.sub(r"(?i)^only if the keypad does not work:\s*|\s*ask us for the code\.?", "", b["location"])
        if de:
            text = (f"Hallo {first}, Ersatzschlüssel für {u['name']}: {where} Code der Schlüsselbox: {main}"
                    + (f" (falls er nicht passt: {alt})" if alt else "")
                    + f". Wohnung: {u['location']}. Bitte behalten Sie den Schlüssel, wir sagen Ihnen, wie Sie ihn "
                      "zurückgeben.")
        else:
            text = (f"Hi {first}, backup key for {u['name']}: {where} Key box code: {main}"
                    + (f" (if it does not open, try {alt})" if alt else "")
                    + f". Apartment: {u['location']}. Please keep the key, we will tell you how to return it.")
        extra = {"sources_disagree": b["sources_disagree"], "sources": b["sources"]}
    elif what == "wifi":
        w = u["wifi"] or {}
        if not w.get("ssid"):
            return None, "no wifi details on file for this flat", {}
        text = (f"WLAN {u['name']}: {w['ssid']} / Passwort: {w.get('password')}. Router: {w.get('routerLocation')}."
                if de else
                f"Wifi {u['name']}: {w['ssid']} / password: {w.get('password')}. Router: {w.get('routerLocation')}.")
    elif what == "check_in_steps":
        steps = " ".join(f"{s['order']}. {s['name']}: {store.redact(s['instructions'])}" for s in u["check_in_steps"]
                         if s["classification"] != "backup")
        text = f"{u['name']}, {u['address']}, {u['location']}. {steps}"
    else:
        return None, f"unknown 'what': {what}", {}
    return text, store.redact(text), extra


async def send_access_instructions_sms(args: dict, ctx: CallContext) -> dict:
    if err := _need_verified(ctx):
        return err
    to = _sms_target(ctx)
    if ctx.channel == "phone" and not ctx.caller_number:
        return {"error": "no usable phone number on this call (number withheld): codes can only go by SMS to the "
                         "number the guest calls from. Ask them to call from the phone number of the booking, or verify with name plus booking reference."}
    what = args.get("what") or "door_code"
    r = store.reservation(ctx.reservation_id)
    text, logged, extra = _sms_text(ctx, what, r)
    if text is None:
        return {"sent": False, "error": logged}
    res = await notify.send_sms(to=to, text=text, to_role="guest")
    ok = bool(res.get("ok"))
    tail = _tail(ctx.caller_number or r["guest"].get("phone"))  # browser/text mode: the booking's phone
    case = _act(ctx, "sms", f"guest {r['guest']['fullName']} (…{tail})",
                f"SMS {what}: {logged}", "done" if ok else "failed", res.get("error"),
                type_="lockout" if what in ("backup_key", "door_code") else "guest_request",
                priority="urgent" if what == "backup_key" else "medium")
    out: dict[str, Any] = {"sent": ok, "to": f"the guest's mobile, number ending {tail}", "contains": what,
                           "case_id": case["id"]}
    if not ok:
        out["error"] = res.get("error") or "SMS failed"
    if what == "backup_key" and ok:
        job = _create_job(ctx, "key_return", f"Backup key used: put it back into the key box ({store.unit_name(ctx.unit_id)})",
                          "high", "Guest got the backup key box instructions by SMS. Check the key at the next "
                          "visit or cleaning.")
        out["job_created"] = job["title"]
        if extra.get("sources_disagree"):
            cases.add_action(case["id"], "note", "property_management",
                             "Key box code differs between Lexikon sources: "
                             + "; ".join(f"{s['source']} {s['date']}" for s in extra["sources"])
                             + ". SMS gave the newest knowledge entry first and the other as fallback. Please fix "
                               "the Lexikon.", "planned")
            out["note"] = "Our records disagree on the key box code; the SMS has the likely code plus a fallback."
        out["say"] = _t(ctx, "Sagen Sie dem Gast, wo die Box ist (Fahrradraum) und dass der Code per SMS kommt.",
                        "Tell the guest where the box is and that the code is in the text message.")
    return out


async def remote_unlock(args: dict, ctx: CallContext) -> dict:
    if err := _need_verified(ctx):
        return err
    r = store.reservation(ctx.reservation_id)
    if store.stay_phase(r) not in ("arriving_today", "in_house", "departing_today"):
        return {"ok": False, "reason": "this booking is not staying in the flat today"}
    door = args.get("door") or "apartment_door"
    devices = store.devices_for_unit(r["unitResourceId"])
    steps = {s["smart_lock_id"]: s for s in store.check_in_steps(r["unitResourceId"])}
    dev = next((d for d in devices if steps.get(d["device_id"], {}).get("access_point") == door), None)
    if dev is None:
        return {"ok": False, "reason": f"no smart lock at {door}"}
    if not dev["online"]:
        _act(ctx, "note", dev["name"] or door, f"Remote unlock failed: {dev['name']} offline, battery "
             f"{dev['battery']}%", "failed", type_="lockout", priority="urgent")
        return {"ok": False, "reason": f"lock offline (battery {dev['battery']}%, last seen "
                                       f"{(dev['last_seen'] or '')[11:16]})",
                "next": "send_access_instructions_sms what=backup_key, then create_job battery"}
    if dev["provider"] != "vendor_b":
        return {"ok": False, "reason": "this door has a pin pad without remote opening; the guest's code works there"}
    STATE.change_device(dev["device_id"], source=f"remote_unlock {ctx.call_id}", lockState="unlocked")
    case = _act(ctx, "note", dev["name"], f"Door {dev['name']} unlocked remotely for verified guest",
                type_="lockout", priority="urgent")
    return {"ok": True, "door": dev["step"], "say": _t(ctx, "Tür ist offen, bitte jetzt drücken.",
                                                       "Door is unlocked, please push it now."),
            "case_id": case["id"]}


async def check_cleaning_plan(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    r = store.reservation(ctx.reservation_id)
    plan = store.turnover(r["unitResourceId"], args.get("date") or _relevant_day(r))
    for k in ("departing", "arriving"):  # never expose the other guest's name to the caller
        if k in plan and plan[k]["reservation_id"] != r["resourceId"]:
            plan[k] = {**{x: v for x, v in plan[k].items() if x not in ("guest", "reservation_id", "notes")},
                       "who": "another guest"}
    return plan


async def _move_cleaning(ctx: CallContext, new_time: str, reason: str, day: str | None = None) -> dict:
    r = store.reservation(ctx.reservation_id)
    uid = r["unitResourceId"]
    day = day or now().date().isoformat()
    plan = store.turnover(uid, day)
    clean = plan.get("cleaning")
    if not clean:
        return {"ok": False, "reason": f"no cleaning planned for {day}"}
    if not re.fullmatch(r"\d{1,2}:\d\d", new_time or ""):
        return {"ok": False, "reason": "new_time must be HH:MM"}
    new_time = new_time.zfill(5)
    if new_time == clean["start"]:
        return {"ok": True, "cleaning": {"date": day, "start": new_time, "ready_by": clean["ready_by"]},
                "note": "cleaning already planned at that time" + (f" (changed by {clean['changed_by']})"
                                                                  if clean.get("changed_by") else "")}
    ready = store.at_time(day, new_time) + timedelta(hours=plan["cleaning_hours"])
    arr = plan.get("arriving")
    if arr and ready > store.at_time(day, arr["check_in"]):
        latest = store.hhmm(store.at_time(day, arr["check_in"]) - timedelta(hours=plan["cleaning_hours"]))
        return {"ok": False, "reason": f"clash: next guest checks in at {arr['check_in']}, cleaning takes "
                                       f"{plan['cleaning_hours']:g} h", "latest_start": latest}
    who = store.responsible(uid, "cleaning") or {}
    lang = _lang_for(who.get("cleaner_languages"))
    flat = store.unit_name(uid)
    script = (f"Hallo, hier ist Arbio. Bitte die Reinigung {flat} am {day} von {clean['start']} auf {new_time} "
              f"verschieben. Grund: {reason}. Können Sie das bestätigen?" if lang == "de" else
              f"Hi, this is Arbio. Please move the cleaning of {flat} on {day} from {clean['start']} to {new_time}. "
              f"Reason: {reason}. Can you confirm?")
    case = _case(ctx, "late_checkout", "medium", f"Move cleaning {flat} {day} {clean['start']} -> {new_time}. {reason}")
    res = await notify.place_call(to_role="cleaning", purpose=f"Move cleaning {flat} to {new_time}", script=script,
                                  person_name=who.get("cleaner") or who.get("name"), case_id=case["id"],
                                  language=lang)
    ok = bool(res.get("ok"))
    if ok:
        STATE.move_job(clean["job_id"], source=f"move_cleaning {ctx.call_id}", scheduledTime=new_time,
                       notes=f"Moved from {clean['start']} ({reason})")
    return {"ok": ok, "cleaning": {"date": day, "from": clean["start"], "start": new_time,
                                   "ready_by": store.hhmm(ready)},
            "partner": who.get("name"), "cleaner": who.get("cleaner"), "partner_reply": res.get("reply"),
            "case_id": case["id"], **({"error": res.get("error")} if not ok else {})}


async def move_cleaning(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    return await _move_cleaning(ctx, args.get("new_time", ""), args.get("reason") or "guest request",
                                args.get("date"))


def _answer_by(team: str) -> str:
    """When the guest hears back. Always today (GUEST_GUIDELINES: answer the same day)."""
    n = now()
    due = n + timedelta(hours=2)
    if due.date() != n.date():
        due = n.replace(hour=23, minute=0)
    return store.hhmm(due)


async def cancel_stay(args: dict, ctx: CallContext) -> dict:
    """Guest leaves early: the pipeline shortens the booking, refunds the rest and cancels the urgent repair."""
    if err := _need_booking(ctx):
        return err
    reason = (args.get("reason") or "").strip()
    plan = bruecke.storno(ctx, reason)
    if plan is None:
        case = _case(ctx, "guest_request", "medium", f"Guest cancels the stay and leaves early: {reason}")
        return {"ok": True, "case_id": case["id"],
                "say": _t(ctx, "Die Stornierung ist aufgenommen, die Erstattung der Restnächte folgt.",
                          "The cancellation is recorded, the unused nights will be refunded.")}
    out: dict[str, Any] = {"ok": True, "cancelled": True}
    if plan.get("abreise"):
        out["new_departure"] = plan["abreise"]
    if plan.get("naechte") is not None:
        out["refunded_nights"] = plan["naechte"]
    if plan.get("erstattung_eur") is not None:
        out["refund_eur"] = plan["erstattung_eur"]
        out["refund_status"] = "requested, guest service approves it today, then it goes back to the original payment"
    if plan.get("eilauftrag_abgesagt"):
        out["urgent_technician"] = "today's urgent visit is cancelled"
    out["say_to_guest"] = _storno_satz(ctx, plan)
    return out


def _storno_satz(ctx: CallContext, plan: dict) -> str:
    """What Nam tells the guest, only from what the pipeline really did (refund is requested, not paid yet)."""
    betrag = plan.get("erstattung_eur")
    n = plan.get("naechte")
    ab = plan.get("abreise")
    teile_de, teile_en = [], []
    if ab:
        teile_de.append(f"Ihr Aufenthalt endet am {ab}")
        teile_en.append(f"your stay now ends on {ab}")
    if betrag:
        euro = f"{float(betrag):.0f}"
        teile_de.append(f"die Erstattung von {euro} Euro für {n} Nächte ist beantragt, der Gästeservice gibt sie heute frei")
        teile_en.append(f"we have requested a refund of {euro} euros for {n} nights, guest service approves it today")
    if plan.get("eilauftrag_abgesagt"):
        teile_de.append("der Handwerker-Termin heute ist abgesagt")
        teile_en.append("today's technician visit is cancelled")
    teile_de.append("repariert wird, nachdem Sie abgereist sind")
    teile_en.append("the repair happens after you have left")
    return _t(ctx, ", ".join(teile_de).capitalize() + ".", ", ".join(teile_en).capitalize() + ".")


async def offer_goodwill(args: dict, ctx: CallContext) -> dict:
    if err := _need_verified(ctx):
        return err
    kind = args.get("kind") or "other"
    reason = args.get("reason") or ""
    r = store.reservation(ctx.reservation_id)
    uid = r["unitResourceId"]
    want = (args.get("time") or "").strip()

    if kind == "late_checkout":
        day = r["departureDate"]
        plan = store.turnover(uid, day)
        latest = plan.get("latest_check_out") or r["checkOutTime"]
        if not plan.get("late_check_out_possible"):
            _act(ctx, "note", "guest", f"Late check-out not possible ({reason}); next arrival/cleaning blocks it",
                 type_="late_checkout")
            return {"granted": False, "check_out_stays": r["checkOutTime"], "reason": "next guest / cleaning"}
        until = want.zfill(5) if re.fullmatch(r"\d{1,2}:\d\d", want) else latest
        if until > latest:
            return {"granted": False, "requested": until, "latest_possible": latest,
                    "why": "the next guests arrive and the cleaning needs "
                           f"{plan['cleaning_hours']:g} h" if plan.get("arriving") else "cleaning partner hours",
                    "next": f"offer {latest} instead and call offer_goodwill again with time={latest} if accepted"}
        old = r["checkOutTime"]
        moved = None
        clean = plan.get("cleaning")
        if clean and clean["start"] < until:
            moved = await _move_cleaning(ctx, until, f"free late check-out until {until} ({reason})", day)
            if not moved.get("ok"):
                return {"granted": False, "reason": "cleaning could not be moved", "detail": moved}
        STATE.change_reservation(r["resourceId"], source=f"offer_goodwill {ctx.call_id}", checkOutTime=until)
        STATE.extend_codes(r["resourceId"], store.at_time(day, until).isoformat(), source="late check-out")
        case = _act(ctx, "note", "guest", f"Free late check-out {old} -> {until} as goodwill: {reason}. Door code "
                    f"extended to {until}.", type_="late_checkout")
        bruecke.zusage(ctx, "spaet_checkout", until)  # PIPELINE=an: the pipeline keeps an eye on the promise
        out = {"granted": True, "check_out": until, "free": True, "door_code_extended_to": until,
               "cleaning": (moved or {}).get("cleaning") or clean, "case_id": case["id"]}
        if plan.get("arriving"):  # tell the next guests right away, so it never depends on the model remembering
            ready = store.hhmm(store.at_time(day, until) + timedelta(hours=plan["cleaning_hours"]))
            ready = max(ready, plan["arriving"].get("check_in") or ready)
            nxt = store.next_arrival(uid, day)
            lang = ((nxt or {}).get("guest") or {}).get("preferredLanguage", "en")
            msg = (f"Hallo, hier ist Arbio. Ihre Wohnung {r['listingName']} ist heute ab {ready} Uhr für Sie bereit."
                   if lang == "de" else
                   f"Hi, this is Arbio. Your apartment {r['listingName']} is ready for you today from {ready}.")
            told = await inform_next_guest({"message": msg}, ctx)
            out["next_guests_informed"] = f"yes, flat ready from {ready}" if told.get("sent") else "no"
        return out

    if kind == "early_checkin":
        day = r["arrivalDate"]
        plan = store.turnover(uid, day)
        earliest = plan.get("earliest_check_in") or r["checkInTime"]
        until = want.zfill(5) if re.fullmatch(r"\d{1,2}:\d\d", want) else earliest
        if until < earliest:
            return {"granted": False, "requested": until, "earliest_possible": earliest,
                    "why": "the flat is cleaned after the previous guests leave"}
        STATE.change_reservation(r["resourceId"], source=f"offer_goodwill {ctx.call_id}", checkInTime=until)
        case = _act(ctx, "note", "guest", f"Free early check-in at {until} as goodwill: {reason}",
                    type_="early_checkin")
        bruecke.zusage(ctx, "frueh_checkin", until)
        out = {"granted": True, "check_in": until, "free": True, "case_id": case["id"]}
        g = store.guest_summary(r)
        if g["unpaid_extras"] or g["open_amount"] > 0:
            out["payment_open"] = {"open_eur": g["open_amount"], "unpaid": g["unpaid_extras"],
                                   "say": "a payment link for the open amount comes by text"}
        return out

    pricing = r.get("pricing") or {}
    stay_total = float(pricing.get("accommodation") or r.get("totalPrice") or 0)
    nights_total = max(1, (date.fromisoformat(r["departureDate"]) - date.fromisoformat(r["arrivalDate"])).days)
    nightly = float(pricing.get("nightlyRate") or 0) or stay_total / nights_total
    if kind == "move":
        return {"granted": False, "next": "use check_availability, then relocate_guest (you move the guest yourself)"}
    if kind in ("compensation", "other", "refund", "hotel"):
        # PIPELINE=an: money is decided by the guest experience lead (approval), never granted by the tool itself.
        plan = bruecke.entschaedigung(ctx, kind, args.get("amount_eur"), args.get("nights"), reason)
        if plan is not None:
            bis = plan["plan"].get("bis")
            return {"granted": False, "decision_pending": True, "decided_by": "our guest experience lead",
                    "answer_by": bis, "case_id": plan.get("case_id"),
                    "say": "Tell the guest honestly that a colleague decides on the gesture today"
                           + (f" and they hear back by {bis}" if bis else " and they hear back today")
                           + ". Do not promise an amount. Do not mention internal cases or tickets."}
    if kind in ("compensation", "other"):
        limit = round(stay_total * AUTO_COMPENSATION_MAX_PCT / 100)
        asked = args.get("amount_eur")
        if asked and float(asked) > limit:
            return {"granted": False, "requested_eur": asked, "max_eur": limit,
                    "why": f"limit is {AUTO_COMPENSATION_MAX_PCT:g}% of the stay",
                    "next": f"offer {limit} EUR; if the guest accepts call offer_goodwill again with amount_eur={limit}"}
        amount = float(asked) if asked else min(limit, max(10, round(nightly * 0.5 / 10) * 10))
        # One compensation per booking: a second call raises the total, it never adds a second payment.
        already = float(r.get("compensationTotal") or 0)  # kept in the call overlay (STATE)
        if amount <= already:
            return {"granted": True, "amount_eur": round(already), "note": "already granted in this call, no change"}
        STATE.change_reservation(r["resourceId"], source=f"offer_goodwill {ctx.call_id}", compensationTotal=amount)
        case = _act(ctx, "note", "finops", f"Compensation {'raised to' if already else ''} {amount:.0f} EUR in total "
                    f"for {r['guest']['fullName']} ({store.unit_name(uid)}): {reason}. Refund booked to the original "
                    f"payment method.", type_="goodwill_compensation", priority="medium", team="finops")
        return {"granted": True, "amount_eur": round(amount), "total_not_extra": bool(already),
                "paid_back_to": "original payment method, 3 to 5 days", "case_id": case["id"]}
    if kind == "refund":
        n_nights = int(args.get("nights") or 1)
        amount = round(nightly * n_nights)
        case = _act(ctx, "note", "finops", f"Refund {n_nights} unused night(s) = {amount} EUR for "
                    f"{r['guest']['fullName']}: {reason}", type_="goodwill_refund", priority="medium", team="finops")
        return {"granted": True, "nights": n_nights, "amount_eur": amount,
                "paid_back_to": "original payment method, 3 to 5 days", "case_id": case["id"]}
    if kind == "hotel":
        case = _act(ctx, "note", "finops", f"Hotel night covered up to {HOTEL_MAX_EUR:.0f} EUR for "
                    f"{r['guest']['fullName']}: {reason}. Guest replies to our SMS with the receipt.",
                    type_="goodwill_hotel", priority="high", team="finops")
        return {"granted": True, "covered_up_to_eur": round(HOTEL_MAX_EUR),
                "how": "guest books, replies to our SMS with the receipt, we pay it back",
                "better_option": "check_availability first: a free Arbio flat is usually better than a hotel",
                "case_id": case["id"]}
    return {"granted": False, "error": f"unknown kind {kind}"}


async def check_availability(args: dict, ctx: CallContext) -> dict:
    r = store.reservation(ctx.reservation_id) if ctx.reservation_id else None
    start, end = args.get("start_date"), args.get("end_date")
    if r and not (start and end):  # default: the rest of the current stay, from today
        start = start or max(r["arrivalDate"], now().date().isoformat())
        end = end or r["departureDate"]
    if start and end and start >= end:
        end = (date.fromisoformat(start) + timedelta(days=1)).isoformat()
    if not (start and end):
        return {"error": "need start_date and end_date (YYYY-MM-DD)"}
    guests = int(args.get("guests") or (r["guest"]["composition"]["numberOfGuests"] if r else 1))
    near = r["unitResourceId"] if r else None
    free = store.available_units(start, end, guests, near, exclude_reservation=ctx.reservation_id)
    moving = bool(r) and not (args.get("start_date") and args.get("end_date") and args["start_date"] >= r["departureDate"])
    if moving:  # a move (rest of the stay): the guest's own flat is not an option
        free = [f for f in free if f["relation"] != "same_unit"]
    out: dict[str, Any] = {"same_flat_free": any(f["relation"] == "same_unit" for f in free),
                           "options": [{k: f[k] for k in ("name", "relation", "max_guests", "bedrooms", "downgrade")}
                                       for f in free[:4]]}
    if near and not out["same_flat_free"]:
        nights = store.free_nights(near, start, end, exclude_reservation=ctx.reservation_id)
        out["same_flat_free_nights"] = nights
    if not free:
        out["note"] = ("no other apartment is free for these nights. Do not search again. Offer instead: a hotel "
                       "night via offer_goodwill kind=hotel, or staying with the repair under way, plus compensation.")
    out["next"] = "offer the best option to the guest; if they agree, relocate_guest moves them right away"
    return out


async def create_case_tool(args: dict, ctx: CallContext) -> dict:
    team = args.get("team") or "guest_comm"
    c = cases.create_case(ctx, args.get("type") or "guest_request", args.get("priority") or "medium",
                          args.get("summary") or "", team)
    return {"case_id": c["id"], "priority": c["priority"], "due": _due(c["priority"])}


_JOB_ROLE = {"repair": "technician", "battery": "field_ops", "key_return": "field_ops", "replace_item": "field_ops",
             "deliver_item": "cleaning", "extra_cleaning": "cleaning"}


def _create_job(ctx: CallContext, kind: str, title: str, priority: str, details: str = "",
                trade: str | None = None) -> dict:
    uid = ctx.unit_id
    role = _JOB_ROLE.get(kind, "field_ops")
    who = store.responsible(uid, role, trade=trade) or {}
    assignee = who.get("cleaner") or who.get("name")
    due = _due(priority)
    job = STATE.add_job({"unitResourceId": uid, "listingExternalId": store.data().units[uid].get("idReference"),
                         "reservationResourceId": ctx.reservation_id, "name": title,
                         "department": "housekeeping" if role == "cleaning" else "maintenance",
                         "scheduledDate": due[:10], "scheduledTime": due[11:16], "priority": priority,
                         "assignees": [assignee] if assignee else [], "notes": details or None},
                        source=f"create_job {ctx.call_id}")
    # PIPELINE=an: the pipeline turns the report into department tickets; they show up on the call's case (mirror).
    plan = bruecke.auftrag(ctx, kind, title, priority, details, trade)
    if plan is not None:
        return {"job_id": job["jobId"], "title": title, "assigned_to": assignee, "role": role,
                "due": (plan["plan"].get("bis") or due), "case_id": plan.get("case_id"), "plan": plan["plan"],
                "say": plan["say"]}
    case = _act(ctx, "job", f"{role}: {assignee}", f"{title} (priority {priority}, due {due[:16]}). {details}",
                "planned", type_=kind, priority=priority)
    return {"job_id": job["jobId"], "title": title, "assigned_to": assignee, "role": role, "due": due,
            "case_id": case["id"]}


async def create_job(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    out = _create_job(ctx, args.get("kind") or "repair", args.get("title") or "Repair",
                      args.get("priority") or "medium", args.get("details") or "", args.get("trade"))
    if isinstance(out, dict) and "error" not in out and "say" not in out:
        out["say"] = ("Tell the guest a colleague takes care of it. Do not promise a time of day; any visit during "
                      "the stay is announced to the guest first, and nobody comes in if they say no.")
    return out


async def notify_person(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    role = args.get("role") or "field_ops"
    message = args.get("message") or ""
    routed = None
    if role == "owner":  # AI_POLICY: owners only hear from property management
        role, routed = "property_management", "Owners are never contacted directly; passed to property management."
        message = f"For the owner (please contact them): {message}"
    who = store.responsible(ctx.unit_id, role, trade=args.get("trade"))
    if not who:
        return {"error": f"nobody found for role {role} at this flat"}
    name = who.get("cleaner") if role == "cleaning" and who.get("cleaner") else who.get("name")
    flat = store.unit_name(ctx.unit_id)
    text = f"Arbio – {flat}: {message}"
    channel = args.get("channel") or ("call" if role in ("field_ops", "cleaning") else "sms")
    case = _case(ctx, "guest_request", "medium", message)
    if channel == "call":
        res = await notify.place_call(to_role=role, purpose=store._clip(message, 80), script=text, person_name=name,
                                      case_id=case["id"], language=_lang_for(who.get("languages")))
    else:
        res = await notify.send_sms(to=None, text=text, to_role=role, case_id=case["id"], person_name=name)
    ok = bool(res.get("ok"))
    plan = bruecke.benachrichtigung(ctx, role, message, args.get("trade"))
    out = {"ok": ok, "contacted": name, "role": role, "channel": channel, "reply": res.get("reply"),
           "availability": who.get("availability"), "case_id": (plan or {}).get("case_id") or case["id"]}
    if plan is not None:
        out["plan"] = plan["plan"]
    if routed:
        out["note"] = routed
    if not ok:
        out["error"] = res.get("error")
    out["say"] = ("Tell the guest the colleague has been informed. Do not promise a time or that someone comes "
                  "'soon' unless the reply names a confirmed time; visits during the stay are announced first.")
    return out


async def inform_next_guest(args: dict, ctx: CallContext) -> dict:
    if err := _need_booking(ctx):
        return err
    r = store.reservation(ctx.reservation_id)
    nxt = store.next_arrival(r["unitResourceId"], r["departureDate"])
    if not nxt or nxt["resourceId"] == r["resourceId"]:
        return {"sent": False, "reason": "no next guest found for this flat"}
    case = _case(ctx, "guest_request", "medium", "Inform the next guest")
    res = await notify.send_sms(to=None, text=args.get("message") or "", to_role="next_guest", case_id=case["id"],
                                person_name=f"next guest {nxt['guest']['fullName']} ({nxt['resourceId']})")
    ok = bool(res.get("ok"))
    return {"sent": ok, "to": "next guest of this flat", "arrival": nxt["arrivalDate"],
            "their_language": nxt["guest"].get("preferredLanguage"), "case_id": case["id"]}


async def update_lexikon(args: dict, ctx: CallContext) -> dict:
    if not ctx.unit_id:
        return {"error": "caller not identified yet"}
    note = args.get("note") or ""
    out: dict[str, Any] = {}
    item, status = args.get("item"), args.get("status")
    if item:
        eq = next((e for e in store.equipment(ctx.unit_id) if store._matches(item, e["name"])), None)
        if eq and status:
            STATE.change_equipment(eq["id"], status, note, source=f"call {ctx.call_id}")
            out["equipment"] = f"{eq['name']}: {status}"
        elif not eq:
            out["equipment"] = f"no equipment called {item} in this flat; saved as note"
    n = STATE.add_lexikon_note(ctx.unit_id, note, source=f"call {ctx.call_id} ({ctx.guest_name or 'guest'})")
    case = _act(ctx, "note", "lexikon", f"Lexikon: {note}" + (f" [{out.get('equipment')}]" if item else ""))
    return {"saved": True, "note_id": n["id"], "case_id": case["id"], **out}


async def handle_emergency(args: dict, ctx: CallContext) -> dict:
    """Alert everyone who has to act, in the background. The AI stays with the guest; nobody takes over the call."""
    what = args.get("what") or "emergency"
    trade = args.get("trade") or "other"
    uid = ctx.unit_id
    flat = store.unit_name(uid) or "unknown flat"
    case = _case(ctx, "emergency", "urgent", f"{what} ({flat})", team="property_management")
    calls = []
    tech = store.responsible(uid, "technician", trade=trade) if uid else None
    res = await notify.place_call(to_role="technician", purpose=f"EMERGENCY {trade}: {store._clip(what, 60)}",
                                  script=f"Emergency in {flat}: {what}. Guest {ctx.guest_name or 'unknown'} is in the "
                                         f"flat. Please come as soon as possible.",
                                  person_name=(tech or {}).get("name"), case_id=case["id"], language=ctx.language)
    calls.append({"who": (tech or {}).get("name") or f"{trade} emergency service", "reply": res.get("reply")})
    if args.get("building_wide") and uid:
        bm = store.responsible(uid, "building_management")
        res = await notify.place_call(to_role="building_management", purpose=f"EMERGENCY: {store._clip(what, 60)}",
                                      script=f"Emergency in the building of {flat}: {what}.",
                                      person_name=(bm or {}).get("name"), case_id=case["id"], language="de")
        calls.append({"who": (bm or {}).get("name") or "building management", "reply": res.get("reply")})
    plan = bruecke.notfall(ctx, args) if uid else None  # PIPELINE=an: Vorgang with danger flag in the pipeline
    if uid and plan is None:
        _create_job(ctx, "repair", f"Emergency repair: {store._clip(what, 60)}", "urgent", what, trade)
    pm = store.responsible(uid, "property_management") if uid else None
    await notify.send_sms(to=None, text=f"FYI emergency in {flat}: {what}. Handled by the AI agent, technician "
                                        f"alerted. Case {case['id']}.", to_role="property_management",
                          case_id=case["id"], person_name=(pm or {}).get("name"))
    out: dict[str, Any] = {
        "alerted": calls, "case_id": case["id"],
        "say": "Tell the guest who is coming and when (only times from the replies). Give practical safety tips "
               "(keep away from sockets and lights near water, catch the water, move valuables). Ask whether the "
               "flat is still usable; if not, check_availability and offer relocate_guest. Stay on the line."}
    if plan is not None:
        out["plan"] = plan["plan"]
    if args.get("danger_to_life"):
        out["say_first"] = _t(ctx, "Bitte rufen Sie sofort den Notruf 112 und verlassen Sie die Wohnung.",
                              "Please call 112 now and leave the flat.")
    return out


async def relocate_guest(args: dict, ctx: CallContext) -> dict:
    """Move the booking to a free flat at once (overlay), SMS the new details, block the old flat, set up cleaning."""
    if err := _need_booking(ctx):
        return err
    r = store.reservation(ctx.reservation_id)
    old_uid = r["unitResourceId"]
    start = max(r["arrivalDate"], now().date().isoformat())
    guests = int(r["guest"]["composition"]["numberOfGuests"] or 1)
    free = [f for f in store.available_units(start, r["departureDate"], guests, old_uid,
                                             exclude_reservation=ctx.reservation_id) if f["unit_id"] != old_uid]
    want = (args.get("apartment") or "").strip()
    pick = (next((f for f in free if f["name"].lower() == want.lower()), None)
            or next((f for f in free if store._matches(want, f["name"])), None)) if want else (free[0] if free else None)
    if not pick:
        return {"moved": False, "error": "that apartment is not free for the rest of the stay",
                "options": [f["name"] for f in free[:4]] or "none: offer a hotel night (offer_goodwill kind=hotel)"}
    new_uid = pick["unit_id"]
    reason = args.get("reason") or ""
    STATE.change_reservation(r["resourceId"], source=f"relocate_guest {ctx.call_id}", unitResourceId=new_uid,
                             listingName=pick["name"])
    ctx.unit_id = new_uid
    bruecke.umzug(ctx, new_uid)  # PIPELINE=an: the pipeline learns the guest moved (no hold/offer for the old flat)
    v = store.unit_view(new_uid)
    case = _act(ctx, "note", "central_ops", f"Moved {r['guest']['fullName']} from {store.unit_name(old_uid)} to "
                f"{pick['name']} ({start} to {r['departureDate']}): {reason}. Old flat blocked.",
                type_="relocation", priority="urgent", team="central_ops")
    steps = "; ".join(str(st.get("text") or st.get("title") or st.get("name") or "")
                      for st in (v.get("check_in_steps") or [])[:4] if isinstance(st, dict))
    if ctx.language == "de":
        sms = (f"Arbio: Ihre neue Wohnung {pick['name']}, {v.get('address')}, {v.get('location') or ''}. {steps} "
               f"Ihr Türcode kommt in einer separaten SMS.")
    else:
        sms = (f"Arbio: your new apartment {pick['name']}, {v.get('address')}, {v.get('location') or ''}. {steps} "
               f"Your door code follows in a separate text.")
    to = ctx.caller_number if (ctx.channel == "phone" and ctx.caller_number) else None
    await notify.send_sms(to=to, text=sms, to_role="guest", case_id=case["id"])
    cleaning = store.responsible(new_uid, "cleaning")
    await notify.place_call(to_role="cleaning", purpose=f"Guest moves into {pick['name']} today",
                            script=f"A guest moves into {pick['name']} today because of: {reason}. Please check the "
                                   f"flat is ready, and plan the cleaning of {store.unit_name(old_uid)} after repair.",
                            person_name=(cleaning or {}).get("cleaner") or (cleaning or {}).get("name"),
                            case_id=case["id"], language="de")
    return {"moved": True, "new_apartment": pick["name"], "address": v.get("address"), "relation": pick["relation"],
            "downgrade": pick["downgrade"], "sms_sent": True, "case_id": case["id"],
            "say": "Tell the guest the new address and that the details came by text; say any downgrade honestly."}


_GUEST_ALERT = re.compile(r"heiz|heating|warmwasser|hot water|radiator|strom|power|aufzug|lift|wasser|water|"
                          r"türcode|door code", re.I)


def _pending_alert(ctx: CallContext, consume: bool = True) -> str | None:
    """A known building problem that affects the guest (heating, hot water, power, lift, new door code), once per call.
    Lock trouble of neighbours and noise complaints are not for the guest."""
    if getattr(ctx, "_alert_told", False) or not ctx.unit_id:
        return None
    alerts = [a for a in store.building_alerts(ctx.unit_id) if _GUEST_ALERT.search(a)]
    if not alerts:
        return None
    if consume:
        ctx._alert_told = True  # type: ignore[attr-defined]
    return " | ".join(store._clip(a, 220) for a in alerts[:3])


async def end_call(args: dict, ctx: CallContext) -> dict:
    """Hang up after the goodbye (the voice layer waits until the goodbye has been spoken)."""
    if ctx.on_transfer:
        try:
            await ctx.on_transfer("end")
        except Exception as e:
            log.warning("end call failed: %s", e)
            return {"ending": False, "error": str(e)}
    if alert := _pending_alert(ctx):
        return {"ending": True, "say": "Before the goodbye, tell the guest in one or two sentences about this known "
                f"problem in the building and what it means for them (no codes): {alert}. Then a short goodbye."}
    return {"ending": True, "say": "Say a short, warm goodbye now (one sentence)."}


async def switch_language(args: dict, ctx: CallContext) -> dict:
    return {"language": await ctx.set_language(args.get("language", "en"))}


async def confirm_resolution(args: dict, ctx: CallContext) -> dict:
    fix, guest = bool(args.get("fix_confirmed")), bool(args.get("guest_confirmed"))
    self_resolved = bool(args.get("self_resolved"))
    summary = args.get("summary") or ""
    if not ctx.case_ids:
        _act(ctx, "note", "call", f"Call summary: {summary}")
    bruecke.abschluss(ctx, fix, guest, summary, self_resolved=self_resolved)  # PIPELINE=an: guest confirmation / rollback
    out = []
    for cid in list(ctx.case_ids):
        if not cases.get_case(cid):
            continue
        cases.add_action(cid, "note", "call", f"Call summary: {summary}")
        open_jobs = [a for a in cases.get_case(cid)["actions"] if a["kind"] == "job" and a["status"] == "planned"]
        # The fix is only confirmed by whoever does the job (AI_POLICY), not by the call itself. A case that mirrors a
        # pipeline Vorgang is closed by the pipeline when the Vorgang is done.
        mirrored = bruecke.gespiegelt(cid)
        c = cases.close_case(cid, fix_confirmed=fix and not open_jobs and not mirrored, guest_confirmed=guest)
        out.append({"case_id": cid, "status": c["status"], "open_jobs": len(open_jobs)})
    still_open = [c for c in out if c["status"] != "closed"]
    res: dict[str, Any] = {"cases": out, "note": (
        "all closed" if not still_open else
        "stays open until the jobs are done and confirmed; that is normal, do not mention case status to the guest")}
    if alert := _pending_alert(ctx, consume=False):  # end_call repeats it if the goodbye comes later
        res["before_goodbye"] = ("Tell the guest in one or two sentences about this known problem in the building and "
                                 f"what it means for them (no codes): {alert}")
    return res


async def prepare_call(ctx: CallContext) -> dict:
    """Identify the caller from caller id before the greeting (Team A). Safe to call when caller_number is None."""
    if not ctx.caller_number:
        return {"found": False}
    return await identify_caller({}, ctx)


_HANDLERS: dict[str, Callable[[dict, CallContext], Awaitable[dict]]] = {
    "identify_caller": identify_caller,
    "get_stay_context": get_stay_context,
    "search_knowledge": search_knowledge,
    "get_lock_status": get_lock_status,
    "send_access_instructions_sms": send_access_instructions_sms,
    "remote_unlock": remote_unlock,
    "check_cleaning_plan": check_cleaning_plan,
    "move_cleaning": move_cleaning,
    "offer_goodwill": offer_goodwill,
    "cancel_stay": cancel_stay,
    "check_availability": check_availability,
    "create_case": create_case_tool,
    "create_job": create_job,
    "notify_person": notify_person,
    "inform_next_guest": inform_next_guest,
    "update_lexikon": update_lexikon,
    "handle_emergency": handle_emergency,
    "relocate_guest": relocate_guest,
    "switch_language": switch_language,
    "end_call": end_call,
    "confirm_resolution": confirm_resolution,
}


async def dispatch(name: str, args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
    handler = _HANDLERS.get(name)
    if handler is None:
        return {"error": f"unknown tool {name}"}
    try:
        result = await handler(dict(args or {}), ctx)
    except Exception as e:  # contract: never raise for expected problems
        log.exception("tool %s failed", name)
        return {"error": f"{name} failed: {type(e).__name__}: {e}"}
    return result
