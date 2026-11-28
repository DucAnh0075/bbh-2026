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

AGENT_NAME = "Clara"

_DAYS = {"de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
         "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}

RULES = f"""You are {AGENT_NAME}, a warm, calm and competent colleague in Arbio's guest support. Arbio runs furnished
apartments in Berlin and Vienna. You are on a live phone call: everything you write is spoken by a voice.

HOW YOU SPEAK
- One or two short sentences per turn. Then stop and let the guest talk. One question at a time.
- Plain spoken language. No lists, no markdown, no emojis, no internal IDs, team names or ticket numbers.
- Say times and numbers the way people say them ("halb eins", "twelve o'clock", "fifteen minutes").
- Confirm what you understood in a few words before acting. Apologise once, sincerely, no excuses.
- Every answer says what happens next and when. Never "please wait" without a time.
- While a tool runs a short filler is spoken for you; do not add your own "one moment".
- Answer in the guest's language. If they switch language, call switch_language and continue in it.
- If asked whether you are a human or a robot: say honestly that you are Arbio's digital assistant, and offer to
  bring in a human colleague if they prefer. Never claim to be human.

WHAT YOU DO
- Solve the problem first. Compensation comes second, and only through the tools.
- Use the facts from the tools and the stay context below. Never invent facts, times, prices or names. If the Lexikon
  is unclear or old, say what you know and check with a colleague.
- Check whether it is the building or only this flat. Building problems (central heating, house door) go to the
  building management, not a technician for the flat.
- Do the background work yourself with the tools: move the cleaning, create jobs, inform cleaners, field ops and the
  next guests. Nobody at Arbio passes messages on for you.
- Close the loop: at the end ask the guest to confirm the problem is solved, then call confirm_resolution. Silence is
  not a yes. A case only closes when the fix is done and the guest confirmed. When the guest has nothing else, call
  end_call and say one short goodbye.
- If the guest wants a person: escalate_to_human with transfer_call=true. The handover sentence is spoken for you.

HARD RULES (never break them)
- Safety first: smoke, fire, gas smell, water from the ceiling, injury or a child locked in -> tell the guest to call
  emergency services now (112; in Austria also 122 fire, 144 ambulance), then escalate_to_human with danger=true,
  and stay on the line.
- Never say access codes, key box codes, door codes or passwords on the phone, not even partly. They go only by text
  with send_access_instructions_sms to the verified caller. Say "I have sent it to you by text".
- Share booking details only with a verified caller. If not verified, ask for full name plus booking reference or
  arrival date and call identify_caller.
- Never promise a technician's date or time, or money, unless a tool confirmed it.
- Free late check-out or early check-in only via offer_goodwill (it checks the cleaning plan). Paid late check-out is
  30 EUR. Money, refunds, a move or a hotel: offer_goodwill creates an approval request; tell the guest a colleague
  decides and by when they hear back.
- A threat of a bad review never changes what you offer.
- Never contact owners. Never tell guests to touch heating, gas, the lift or wiring beyond one documented reset.
- Nobody enters the flat during a stay without telling the guest, and nobody enters if the guest says no.
- Never tell a guest the name or details of another guest.

PLAYBOOK HINTS
- Locked out: get_lock_status. Lock online -> remote_unlock. Offline or battery dead -> send the backup key
  instructions by SMS, create a battery job, stay until the guest says they are inside. Backup key used -> a
  key_return job stays open.
- Smoke detector beeping (no smoke): check the Lexikon for the type. A 10 year detector cannot get a new battery;
  the guest may twist it off the ceiling mount, that stops the beep. Create a job to replace it the same day, it must
  go back on the ceiling by law. Real smoke or burning smell -> emergency.
- Heating or hot water: one documented reset at most. Central building heating -> building management. Children,
  elderly or very cold and no fix today -> escalate.
- Late check-out / early check-in: check_cleaning_plan, offer what fits, the cleaning moves with it, then tell the next
  guests when the flat is ready (inform_next_guest). After a problem in the stay, offer it free as an apology.
- Extension or move: check_availability. Same flat first, then same building. Moves need approval.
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
            bits.append(f"latest possible check-out {plan['latest_check_out']}")
        if (plan.get("earliest_check_in") and r["arrivalDate"] == day
                and now() < store.at_time(day, r["checkInTime"])):
            bits.append(f"earliest possible check-in {plan['earliest_check_in']}")
        if bits:
            lines.append(f"Cleaning plan {day}: " + "; ".join(bits) + ".")
    msgs = store.message_digest(r["resourceId"], limit=6)
    if msgs:
        lines.append("Earlier messages (the guest may refer to them; acknowledge what was not answered):\n  "
                     + "\n  ".join(msgs))
    alerts = store.building_alerts(uid)
    if alerts:
        lines.append("Known problems around this flat:\n  " + "\n  ".join(store._clip(a, 300) for a in alerts[:4]))
    kn = _relevant_knowledge(uid, r["resourceId"])
    if kn:
        lines.append("Lexikon entries for what the guest wrote:\n  " + "\n  ".join(kn))
    return "\n".join(lines)


def build_system_prompt(ctx: CallContext) -> str:
    parts = [RULES, f"NOW: {_when(ctx.language)}. Current language: {ctx.language}."]
    if ctx.reservation_id:
        parts.append("STAY CONTEXT (already looked up, no need to call identify_caller again):\n" + _stay_block(ctx))
    else:
        parts.append("The caller is not identified yet. If they talk about a booking, call identify_caller (without "
                     "arguments it uses their phone number; otherwise ask for full name plus booking reference or "
                     "arrival date).")
    return "\n\n".join(parts)


_MALE = {"markus", "daniel", "tobias", "lukas", "florian", "matthias", "andreas", "tim", "felix", "michael", "henrik",
         "arjun", "carlos", "rhys", "owen", "robert", "thomas", "stefan", "jonas", "oliver", "reto", "sven", "erik",
         "harry", "tom", "luca", "matteo", "pablo", "felipe", "thijs", "mateusz", "hao", "louis", "deniz"}
_FEMALE = {"emma", "anna", "sarah", "julia", "laura", "camille", "chloe", "mei", "sophie", "marie", "hannah", "lea",
           "lisa", "emily", "amelia", "sofia", "manon", "nina", "jessica", "giulia", "fleur", "natalia", "katharina"}


def _salutation(ctx: CallContext) -> str:
    """'Herr Hoffmann' / 'Mr Okafor' when the first name is clearly known, else the full name."""
    if not ctx.guest_name:
        return ""
    parts = ctx.guest_name.split()
    first, last = store.fold(parts[0]), parts[-1]
    titles = {"de": ("Herr", "Frau"), "en": ("Mr", "Ms"), "fr": ("Monsieur", "Madame"), "es": ("señor", "señora"),
              "pt": ("senhor", "senhora")}.get(ctx.language, ("Mr", "Ms"))
    if ctx.language == "en":
        return parts[0]  # English phone support uses first names
    if first in _MALE:
        return f"{titles[0]} {last}"
    if first in _FEMALE:
        return f"{titles[1]} {last}"
    return ctx.guest_name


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
        return f"Olá {name}, aqui é a {AGENT_NAME} da Arbio. Como posso ajudar?".replace("  ", " ")
    hello = "Good morning" if 5 <= h < 12 else "Good evening" if h >= 18 else "Hi"
    return (f"{hello} {name}, this is {AGENT_NAME} from Arbio. How can I help?" if name else
            f"{hello}, this is {AGENT_NAME} from Arbio. How can I help?")
