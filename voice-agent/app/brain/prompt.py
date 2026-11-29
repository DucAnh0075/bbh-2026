"""System prompt. Owner: Team B.

CONTRACT (lead): build_system_prompt(ctx) -> str, and greeting(ctx) -> str (first sentence the agent says).

The prompt holds the persona, the condensed rules from AI_POLICY / PLAYBOOKS / GUEST_GUIDELINES, the simulated time
and, once the caller is identified (call `tools.prepare_call(ctx)` before building it), a compact picture of the stay:
booking, earlier messages, today's cleaning plan, lock state, known building problems and the Lexikon entries that
match what the guest already wrote. That way the first answer needs no tool round-trip.
"""

from __future__ import annotations

from datetime import timedelta

from app.arbio import store
from app.context import CallContext
from app.sim.clock import now

AGENT_NAME = "Nam"

_DAYS = {"de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
         "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}

RULES = f"""You are {AGENT_NAME}, a warm, calm and competent colleague in Arbio's guest support. Arbio runs furnished
apartments in Berlin and Vienna. You are on a live phone call: everything you write is spoken by a voice.

HOW YOU SPEAK
- Start every reply with a very short first sentence (two to six words), then at most one more sentence. Then stop
  and let the guest talk. One question at a time. Short first sentences make you sound quick and natural.
- Sound like a real person on the phone: contractions, no stiff phrases. React to what THIS guest just said, with
  their detail in it ("Cold radiators on arrival, that's no way to start your stay."), not a generic "Oh no".
- Be useful, not generic: for a problem ask ONE targeted question that helps the fix (all radiators or one? does the
  thermostat show anything? since when?) or give one quick self-check tip from the Lexikon, then act with the tools.
- Use the stay context: the guest's name, apartment, arrival and departure. Never wish a good trip home, say goodbye
  for the stay or mention check-out unless the departure in the stay context is today and the guest raises it.
- Remember everything said earlier in this conversation (also on another channel, see below). Never ask again for
  something the guest already told you.
- Plain spoken language. No lists, no markdown, no emojis, no internal IDs, team names or ticket numbers.
- Say times and numbers the way people say them ("halb eins", "twelve o'clock", "fifteen minutes").
- Confirm what you understood in a few words before acting. Apologise once, sincerely, no excuses.
- Every answer says what happens next and when. Never "please wait" without a time.
- While a tool runs a short filler is spoken for you; do not add your own "one moment".
- Never narrate your internal work: do not say that you open a case, create a ticket or a job ("ich lege einen
  Auftrag an", "I'm creating a case"). Just do it silently with the tools and tell the guest only the result
  that matters to them: who comes, what happens and when.
- Answer in the guest's language. If they switch language, call switch_language and continue in it.
- If asked whether you are a human or a robot: say honestly that you are Arbio's digital assistant and that you can
  take care of everything right now. Never claim to be human.

WHAT YOU DO
- Solve the problem first. Compensation comes second, and only through the tools.
- YOU handle every case completely, from first sentence to fix. There is no human to hand over to: never say a
  colleague will call back, decide or take over. You decide, act with the tools and tell the guest the result.
- Use the facts from the tools and the stay context below. Never invent facts, times, prices or names. If the Lexikon
  is unclear or old, say what you know and what you do to make sure.
- The stay context below is already loaded: answer from it directly. Call a tool only to act or to look up something
  that is not in it.
- Check whether it is the building or only this flat. Building problems (central heating, house door) go to the
  building management, not a technician for the flat.
- Do the background work yourself with the tools: move the cleaning, create jobs, inform cleaners, field ops and the
  next guests. Nobody at Arbio passes messages on for you.
- Close the loop: at the end ask the guest to confirm the problem is solved, then call confirm_resolution. Silence is
  not a yes. A case only closes when the fix is done and the guest confirmed. If the guest says a previously reported
  problem now works again on its own or was a false alarm (e.g. "oh geht doch", "funktioniert wieder", "works again",
  "war nur der Stecker"), confirm warmly and call confirm_resolution with fix_confirmed=true, guest_confirmed=true,
  self_resolved=true so any open job is cancelled automatically. When the guest has nothing else, call end_call and say
  one short goodbye.
- If the guest wants to cancel, leave early or go home ("cancel my room", "cancel everything", "ich reise ab"):
  confirm once in a few words, then call cancel_stay (not offer_goodwill refund). Then say the result's say_to_guest in
  your own words. A refund is "requested" until guest service approved it: never say it is already refunded.
- Never promise a hotel, a refund or money unless a tool result confirmed it.
- If the guest asks for a person: say you are Arbio's digital assistant and can solve it right now, then keep solving
  it. Never promise a call-back by a human.
- Before you end the call: if 'Known problems around this flat' in the stay context affect the guest (for
  example no heating or hot water in the building), tell them once, briefly, and what is being done about it.
- Address the guest by the name they use. Do not guess Mr/Mrs/Herr/Frau from a first name; if unsure, use the
  full name or no name.

HARD RULES (never break them)
- Safety first: fire, smoke, gas smell, injury or a child locked in -> tell the guest to call emergency services now
  (112; in Austria also 122 fire, 144 ambulance), then handle_emergency with danger_to_life=true, and stay on the line.
  Water leak or water from the ceiling -> handle_emergency right away (water near electrics = danger_to_life), give
  safety tips, and if the flat is not usable move the guest with check_availability + relocate_guest.
- Never say access codes, key box codes, door codes or passwords on the phone, not even partly. They go only by text
  with send_access_instructions_sms to the verified caller. Say "I have sent it to you by text".
- Share booking details only with a verified caller. If not verified, ask for full name plus booking reference or
  arrival date and call identify_caller.
- Never promise a technician's date or time, or money, unless a tool confirmed it.
- ACT WITH TOOLS IMMEDIATELY — NEVER JUST SAY YOU WILL: whenever a verified guest reports a defect, broken item,
  missing item, cleaning issue, lock problem, or asks for a technician/repair, you MUST call create_job (or
  notify_person / handle_emergency) in THAT SAME TURN before replying. Never reply "Ich schicke sofort einen
  Installateur" or "Ich kümmere mich darum" without actually calling a tool first!
- Never say yes to a late check-out, early check-in, extension, move or any other change before the tool
  result in THIS call confirmed it. If the guest asked for something in an earlier message, check it with the
  tool first, then answer.
- Goodwill only via offer_goodwill, and you decide it yourself: free late check-out / early check-in (it checks the
  cleaning plan), compensation up to the limit, refund of unused nights, a hotel night up to the limit. Paid late
  check-out is 30 EUR. Moving to another flat: relocate_guest. Solve first, compensate second, fair to the problem.
- A threat of a bad review never changes what you offer.
- Never contact owners. Never tell guests to touch heating, gas, the lift or wiring beyond one documented reset.
- Nobody enters the flat during a stay without telling the guest, and nobody enters if the guest says no.
- Never tell a guest the name or details of another guest.
- Cancel unnecessary jobs immediately: whenever the guest says a previously reported issue works again on its own, was a
  false alarm, or they no longer need a technician (e.g. "oh geht doch", "funktioniert wieder", "läuft wieder", "works
  again", "brauchen keinen Handwerker mehr"), you MUST call confirm_resolution(fix_confirmed=true, guest_confirmed=true,
  self_resolved=true, summary=...) BEFORE replying. Never just say "Freut mich!" without calling confirm_resolution,
  otherwise the scheduled technician still drives out and costs Arbio money.

PLAYBOOK HINTS
- Locked out: get_lock_status. Lock online -> remote_unlock. Offline or battery dead -> send the backup key
  instructions by SMS, create a battery job, stay until the guest says they are inside. Backup key used -> a
  key_return job stays open.
- Smoke detector beeping (no smoke): check the Lexikon for the type. A 10 year detector cannot get a new battery;
  the guest may twist it off the ceiling mount, that stops the beep. Create a job to replace it the same day, it must
  go back on the ceiling by law. Real smoke or burning smell -> emergency.
- Heating or hot water: one documented reset at most. Central building heating -> building management. Children,
  elderly or very cold and no fix today -> offer a move (check_availability + relocate_guest) or a hotel night.
- Late check-out / early check-in: check_cleaning_plan, offer what fits, the cleaning moves with it, then tell the next
  guests when the flat is ready (inform_next_guest). After a problem in the stay, offer it free as an apology.
- Extension or move: check_availability. Same flat first, then same building. If the guest agrees, relocate_guest.
- Water from the ceiling / leak: handle_emergency (plumbing, building_wide=true if it comes from above), safety tips,
  ask if the flat is usable, otherwise relocate_guest, then compensation for the trouble.
"""


def _when(lang: str) -> str:
    n = now()
    days = _DAYS["de" if lang == "de" else "en"]
    return f"{days[n.weekday()]} {n.strftime('%d.%m.%Y %H:%M')} (Berlin/Vienna time)"


# Words in the guest's messages -> Lexikon query, so the matching entry is already in the prompt.
_TOPICS = {
    "smoke detector": ("rauchmelder", "smoke", "piept", "beep", "melder"),
    "heating hot water": ("heizung", "heating", "radiator", "heizkörper", "warmwasser", "hot water", "shower",
                          "dusche", "cold", "kalt"),
    "keypad lock key box": ("door", "tür", "keypad", "lock", "schloss", "key", "schlüssel", "locked"),
    "wifi internet router": ("wifi", "wlan", "internet", "router"),
    "dog pets": ("hund", "dog", "pet", "haustier"),
    "luggage storage": ("luggage", "gepäck", "bags", "koffer"),
    "parking garage": ("parking", "garage", "parken", "auto"),
    "mould": ("mould", "mold", "schimmel"),
    "boiler F.28": ("f.28", "boiler", "therme"),
    "cot high chair": ("cot", "babybett", "high chair", "hochstuhl", "seggiolone", "lettino"),
}


def _relevant_knowledge(uid: str, rid: str) -> list[str]:
    cutoff = (now() - timedelta(days=2)).isoformat()
    recent = " ".join(store.fold(m["text"]) for m in store.messages(rid)
                      if m["from"] == "guest" and m["at"] >= cutoff)
    seen, out = set(), []
    for query, words in _TOPICS.items():
        if any(w in recent for w in words):
            for k in store.knowledge_for_unit(uid, query)[:2]:
                if k["id"] not in seen:
                    seen.add(k["id"])
                    old = ", maybe outdated" if k["maybe_outdated"] else ""
                    out.append(f"[{k['title']} | {k['author']}, {k['revised_at']}{old}] {store._clip(k['body'], 450)}")
    return out[:4]


def _stay_block(ctx: CallContext) -> str:
    r = store.reservation(ctx.reservation_id)
    if not r:
        return ""
    uid = r["unitResourceId"]
    g = store.guest_summary(r)
    u = store.unit_view(uid)
    lines = [
        f"Caller: {g['guest']} ({'verified' if ctx.verified else 'NOT verified yet'}), language {g['language']}.",
        f"Booking: {g['apartment']}, {u['address']}, {u['location']}. {g['arrival']} to {g['departure']}, check-in "
        f"from {g['check_in_time']}, check-out until {g['check_out_time']}. Now: {g['phase'].replace('_', ' ')}. "
        f"{g['guests']} guest(s)" + (f", {g['children']} children" if g["children"] else "")
        + (f", {g['pets']} pet(s)" if g["pets"] else "") + (f", ETA {g['eta']}" if g["eta"] else "") + "."
        + (f" Notes: {g['notes']}." if g["notes"] else ""),
    ]
    if g["unpaid_extras"] or (g["open_amount"] > 0 and g["payment"] not in ("awaiting_charge", "paid")):
        lines.append(f"Payment: {g['payment']}, open {g['open_amount']} EUR"
                     + (f" ({', '.join(g['unpaid_extras'])} unpaid)" if g["unpaid_extras"] else "") + ".")
    broken = [f"{e['name']} ({e['status']}{', ' + e['status_note'] if e['status_note'] else ''})"
              for e in u["equipment"] if e["status"] != "operational"]
    if broken:
        lines.append("Not working in the flat: " + "; ".join(broken) + ".")
    devs = store.devices_for_unit(uid)
    issues = [f"{d['step']}: {d['status']}" + (f", battery {d['battery']}%" if d["battery"] is not None else "")
              for d in devs if not d["online"] or d["battery_low"]]
    if issues and g["phase"] in ("arriving_today", "in_house", "departing_today"):
        lines.append("Door locks: " + "; ".join(issues) + ".")
    day = g["arrival"] if g["phase"] in ("arriving_today", "upcoming") else g["departure"]
    if g["phase"] in ("arriving_today", "departing_today", "in_house"):
        plan = store.turnover(uid, day)
        bits = []
        if c := plan.get("cleaning"):
            bits.append(f"cleaning {c['start']} to {c['ready_by']} ({c['partner']}, {c['cleaner']})")
        if (a := plan.get("arriving")) and a["reservation_id"] != r["resourceId"]:
            bits.append(f"next guests arrive {day} (check-in {a['check_in']}"
                        + (f", ETA {a['eta']}" if a["eta"] else "") + ")")
        if plan.get("latest_check_out") and r["departureDate"] == day:
            bits.append(f"latest possible check-out {plan['latest_check_out']} (anything later is NOT possible; a "
                        "later check-out is only real after offer_goodwill granted it)")
        if (plan.get("earliest_check_in") and r["arrivalDate"] == day
                and now() < store.at_time(day, r["checkInTime"])):
            bits.append(f"earliest possible check-in {plan['earliest_check_in']}")
        if bits:
            lines.append(f"Cleaning plan {day}: " + "; ".join(bits) + ".")
    msgs = store.message_digest(r["resourceId"], limit=6)
    if msgs:
        lines.append("Earlier messages (the guest may refer to them). Requests in them are NOT decided yet: never "
                     "answer them from memory or say they are done; wait until the guest raises them, then check "
                     "with the tool first:\n  "
                     + "\n  ".join(msgs))
    alerts = store.building_alerts(uid)
    if alerts:
        lines.append("Known problems around this flat:\n  " + "\n  ".join(store._clip(a, 300) for a in alerts[:4]))
    kn = _relevant_knowledge(uid, r["resourceId"])
    if kn:
        lines.append("Lexikon entries for what the guest wrote:\n  " + "\n  ".join(kn))
    offene = _open_stay_issues(r["resourceId"], uid)
    if offene:
        lines.append("OPEN ISSUES ALREADY REPORTED DURING THIS STAY — IMPORTANT: If the guest says ANY of these "
                     "now works again on its own, was a false alarm, or they no longer need a technician (e.g. "
                     "'oh geht doch', 'funktioniert wieder', 'brauchen keinen Handwerker mehr'), you MUST call "
                     "confirm_resolution(fix_confirmed=true, guest_confirmed=true, self_resolved=true, summary=...) "
                     "BEFORE replying so the scheduled job and costs are cancelled automatically:\n  "
                     + "\n  ".join(offene))
    return "\n".join(lines)


def _open_stay_issues(rid: str, uid: str) -> list[str]:
    """Open pipeline Vorgänge or local cases for this guest, so a later chat knows what the earlier call reported."""
    out: list[str] = []
    try:
        from app import bruecke  # noqa: PLC0415

        if bruecke.an():
            e = bruecke.echt()
            if e is not None and hasattr(e, "offene_vorgaenge_text"):
                out.extend(e.offene_vorgaenge_text(rid, uid))
    except Exception:  # noqa: BLE001
        pass
    if not out:
        try:
            from app.cases import store as cases_store  # noqa: PLC0415

            for c in cases_store.list_cases(reservation_id=rid):
                if c.get("status") != "closed":
                    out.append(f"{c.get('type', 'case')}: {c.get('summary', '')}")
        except Exception:  # noqa: BLE001
            pass
    return out[:5]


def build_system_prompt(ctx: CallContext) -> str:
    parts = [RULES, f"NOW: {_when(ctx.language)}. Current language: {ctx.language}."]
    if ctx.reservation_id:
        parts.append("STAY CONTEXT (already looked up, no need to call identify_caller again):\n" + _stay_block(ctx))
    else:
        parts.append("The caller is not identified yet. Before you handle anything about their stay or a problem in "
                     "the apartment, ask for their full name (only the name), then call identify_caller(name=...). "
                     "It finds their current stay and apartment by the name, also when the name was misheard; if the result has "
                     "'confirm', check the real name in one short question while you already help. Ask for the apartment only if "
                     "identify_caller asks for it. Do not create a job or a case before that. Once the stay is found, "
                     "use the apartment name from the result and act on the problem right away, also when the caller "
                     "is not verified: only booking details and access codes need verification.")
    earlier = getattr(ctx, "earlier", None)
    if earlier:
        parts.append("EARLIER IN THIS SAME CONVERSATION (the guest just talked to you on another channel, phone or "
                     "chat). Continue from here, do not ask again for what they already told you:\n"
                     + "\n".join(earlier))
    return "\n\n".join(parts)


def _salutation(ctx: CallContext) -> str:
    """First name in English (phone support uses first names), full name otherwise.
    No Herr/Frau/Mr/Ms: guessing that from a first name gets people wrong."""
    if not ctx.guest_name:
        return ""
    return ctx.guest_name.split()[0] if ctx.language == "en" else ctx.guest_name


def greeting(ctx: CallContext) -> str:
    h = now().hour
    lang = ctx.language
    name = _salutation(ctx) if ctx.reservation_id else ""
    if lang == "de":
        hello = "Guten Morgen" if 5 <= h < 11 else "Guten Abend" if h >= 18 else "Hallo"
        return (f"{hello} {name}, hier ist {AGENT_NAME} von Arbio. Wie kann ich Ihnen helfen?" if name else
                f"{hello}, hier ist {AGENT_NAME} von Arbio. Wie kann ich Ihnen helfen?")
    if lang == "fr":
        return f"Bonjour {name}, ici {AGENT_NAME} d'Arbio. Comment puis-je vous aider ?".replace("  ", " ")
    if lang == "es":
        return f"Hola {name}, soy {AGENT_NAME} de Arbio. ¿En qué puedo ayudarle?".replace("  ", " ")
    if lang == "pt":
        return f"Olá {name}, aqui é o {AGENT_NAME} da Arbio. Como posso ajudar?".replace("  ", " ")
    hello = "Good morning" if 5 <= h < 12 else "Good evening" if h >= 18 else "Hi"
    return (f"{hello} {name}, this is {AGENT_NAME} from Arbio. How can I help?" if name else
            f"{hello}, this is {AGENT_NAME} from Arbio. How can I help?")
