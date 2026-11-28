"""Arbio data pack: loading, inheritance and queries. Owner: Team B.

All JSON files in `app.config.DATA_DIR` are loaded once (`data()`, cached). Nothing is ever written back; changes made
during calls live in `app.arbio.state.STATE` and every query here reads through it. Scenario events from
`situations.json` that are not conditional ("If ...") are applied once the simulated clock has passed them
(lock battery and offline events, the cleaning partner's time change, guest messages), so the data looks like the
world at `app.sim.clock.now()`.

Main functions (all return plain dicts / lists):
  Units        unit_view(unit_id)                  merged unit -> building -> property -> city (own values win)
               unit_layers(unit_id)                [unit, building, property, city] raw nodes
  Reservations reservation(rid)                    with overlay changes; stay_phase(r, at)
               find_by_phone(phone, at)            -> (best reservation | None, candidates)
               find_by_name(name, booking_ref, arrival_date, apartment) -> [(reservation, matched_detail)]
  Knowledge    knowledge_for_unit(unit_id, query)  linked to unit/building/property/city, published + aiEligible
  Locks        devices_for_unit(unit_id, at)       device state per check-in step (battery, online, lastSeenAt)
               access_codes(rid, at)               INTERNAL: contains code values, never hand to the LLM
               backup_access(unit_id)              key box location + INTERNAL code candidates
  Jobs         jobs(unit_id, reservation_id, open_only), departure_cleaning(rid), turnover(unit_id, day)
  Availability available_units(start, end, guests, near_unit_id)
  People       people(kind, city), responsible(unit_id, role, at)
  Messages     messages(rid, at), emails_for_unit(unit_id), building_alerts(unit_id, at)
  Safety       redact(text) removes every access / key box / door code from text meant for the LLM
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import Any, Iterable

from app import config
from app.arbio.state import STATE
from app.sim import clock

TZ = clock.TZ
CANCELLED = {"cancelled", "expired", "no_show"}
DEFAULT_CLEANING_HOURS = 2.5


# --------------------------------------------------------------------------------------------------------- loading

class _Data:
    def __init__(self) -> None:
        d = config.DATA_DIR

        def load(name: str) -> Any:
            with open(d / name, encoding="utf-8") as f:
                return json.load(f)

        self.meta = load("_meta.json")
        self.nodes_list: list[dict] = load("properties.json")
        self.units_list: list[dict] = load("units.json")
        self.reservations_list: list[dict] = load("reservations.json")
        self.conversations: list[dict] = load("conversations.json")
        self.knowledge: list[dict] = load("knowledge.json")
        self.people_list: list[dict] = load("people.json")
        self.jobs_list: list[dict] = load("cleaning_and_repairs.json")
        locks = load("smart_locks.json")
        self.devices: dict[str, dict] = {x["resourceId"]: x for x in locks["devices"]}
        self.codes: list[dict] = locks["accessCodes"]
        self.emails: list[dict] = load("emails.json")
        self.situations: list[dict] = load("situations.json")

        self.by_id: dict[str, dict] = {n["resourceId"]: n for n in self.nodes_list + self.units_list}
        self.by_pms: dict[str, dict] = {n["pmsId"]: n for n in self.nodes_list + self.units_list}
        self.units: dict[str, dict] = {u["resourceId"]: u for u in self.units_list}
        self.reservations: dict[str, dict] = {r["resourceId"]: r for r in self.reservations_list}
        self.people: dict[str, dict] = {p["_id"]: p for p in self.people_list}
        self.conv_by_rsv: dict[str, dict] = {c["reservationResourceId"]: c for c in self.conversations}
        self.secrets: set[str] = _collect_secrets(self)


@lru_cache(maxsize=1)
def data() -> _Data:
    return _Data()


def reload() -> None:
    data.cache_clear()


# --------------------------------------------------------------------------------------------------------- helpers

def now() -> datetime:
    return clock.now()


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


def at_time(day: str | date, hhmm: str | None, default: str = "00:00") -> datetime:
    d = date.fromisoformat(day) if isinstance(day, str) else day
    h, m = (hhmm or default).split(":")[:2]
    return datetime.combine(d, time(int(h), int(m)), tzinfo=TZ)


def hhmm(dt: datetime) -> str:
    return dt.astimezone(TZ).strftime("%H:%M")


def fold(text: str) -> str:
    """Lower case, no accents: 'Zielińska' -> 'zielinska'."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower().strip()


def _first(*values: Any) -> Any:
    for v in values:
        if v not in (None, "", [], {}):
            return v
    return None


def _clip(text: str | None, n: int) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# ------------------------------------------------------------------------------------------------------ redaction

_CODE_NEAR = re.compile(r"(?i)\b(code|pin|passcode|türcode|zugangscode)\b([^0-9\n]{0,30})(\d{3,8}#?)")
_DOOR_CODE = re.compile(r"\b\d{3,8}#")
_KEYBOX_CODE = re.compile(r"(?i)key ?box[^\n]*?\bcode\b[^0-9\n]{0,12}(\d{3,8})")


def _collect_secrets(d: _Data) -> set[str]:
    out = {c["code"] for c in d.codes if c.get("code")}
    texts = [u.get("operationalInfo", {}).get("notes") or "" for u in d.units_list]
    texts += [n.get("operationalInfo", {}).get("notes") or "" for n in d.nodes_list]
    texts += [k["latestRevision"]["bodyMarkdown"] for k in d.knowledge]
    texts += [e["body"] for e in d.emails]
    for t in texts:
        out.update(m.group(1) for m in _KEYBOX_CODE.finditer(t))
        out.update(m.group(0).rstrip("#") for m in _DOOR_CODE.finditer(t))
        out.update(m.group(3).rstrip("#") for m in _CODE_NEAR.finditer(t) if not re.fullmatch(r"20\d\d", m.group(3)))
    return {s for s in out if len(s) >= 3}


def redact(text: str | None) -> str | None:
    """Remove access, key box and door codes from text that goes to the LLM (AI_POLICY: codes only by SMS)."""
    if not text:
        return text
    for s in sorted(data().secrets, key=len, reverse=True):
        text = re.sub(rf"(?<!\d){re.escape(s)}#?(?!\d)", "[code: by SMS only]", text)
    return _CODE_NEAR.sub(lambda m: m.group(0) if re.fullmatch(r"20\d\d", m.group(3))
                          else f"{m.group(1)}{m.group(2)}[code: by SMS only]", text)


# --------------------------------------------------------------------------------------------- scenario timeline

def scenario_events(at: datetime | None = None, kinds: Iterable[str] | None = None) -> list[dict]:
    """Unconditional events from situations.json that happened before `at` (default: now)."""
    at = at or now()
    out = []
    for s in data().situations:
        for e in s["whatCanStillHappen"]:
            if e["text"].lstrip().startswith("If ") or _dt(e["at"]) > at:
                continue
            if kinds and e["kind"] not in kinds:
                continue
            out.append({**e, "situation": s["id"], "situation_refs": s.get("refs", {})})
    return sorted(out, key=lambda e: e["at"])


# ------------------------------------------------------------------------------------------------------ units

def unit_layers(unit_id: str) -> list[dict]:
    d = data()
    node = d.units.get(unit_id)
    out = []
    while node is not None:
        out.append(node)
        node = d.by_pms.get(node.get("parent")) if node.get("parent") else None
    return out  # unit, building, property, city


def _layer(unit_id: str, name: str) -> dict:
    return next((n for n in unit_layers(unit_id) if n["layer"] == name), {})


def unit_name(unit_id: str | None) -> str | None:
    u = data().units.get(unit_id or "")
    return u["profile"]["name"] if u else None


def city_of(unit_id: str) -> str:
    return _layer(unit_id, "city").get("city", "")


def building_label(unit_id: str) -> str | None:
    notes = (_layer(unit_id, "building").get("operationalInfo") or {}).get("notes") or ""
    m = re.match(r"\s*([^:.]+?)\s*[:.]", notes)
    return m.group(1) if m and len(m.group(1)) < 50 and ("building" in m.group(1).lower()) else None


def equipment(unit_id: str) -> list[dict]:
    out = []
    for e in data().units[unit_id].get("equipmentAndAmenities", []):
        if e.get("suppressed"):
            continue
        ch = STATE.equipment_changes.get(e["resourceId"], {})
        out.append({"id": e["resourceId"], "name": e["name"], "type": e["type"],
                    "status": ch.get("status", e["status"]),
                    "status_note": ch.get("statusNote", e.get("statusNote")),
                    "location": e.get("location"), "brand": e.get("brand"), "model": e.get("model"),
                    "notes": e.get("notes"), "availability": e.get("availabilityType")})
    return out


def check_in_steps(unit_id: str) -> list[dict]:
    steps = []
    for node in unit_layers(unit_id):
        for s in (node.get("accessInfo") or {}).get("checkInSteps") or []:
            lock = s.get("lock") or {}
            steps.append({
                "order": s.get("order"), "name": s.get("name"), "layer": node["layer"],
                "access_point": s.get("accessPoint"),
                "method": [m.get("type") for m in s.get("accessMethods", [])],
                "instructions": " ".join(m.get("instructions") or "" for m in s.get("accessMethods", [])).strip(),
                "lock_type": lock.get("type"), "classification": lock.get("classification"),
                "provider": lock.get("provider"), "smart_lock_id": lock.get("smartLockResourceId"),
                "storage": lock.get("storageBrand"), "note": s.get("additionalInfo"),
            })
    return sorted(steps, key=lambda s: (s["order"] or 99))


def unit_view(unit_id: str) -> dict:
    """The unit with everything it inherits. Lists (check-in steps, notes, contacts) are merged over all layers."""
    unit, *_ = layers = unit_layers(unit_id)
    building, prop, city = (_layer(unit_id, x) for x in ("building", "property", "city"))
    up, pp, bp = unit.get("profile") or {}, prop.get("profile") or {}, building.get("profile") or {}
    rules = [n.get("houseRules") or {} for n in layers]
    contacts, seen = [], set()
    for n in layers:
        for c in n.get("pointOfContacts") or []:
            key = (c.get("type"), c.get("lastName"))
            if key not in seen:
                seen.add(key)
                contacts.append({"type": c.get("type"),
                                 "name": " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x)})
    return {
        "id": unit_id, "name": up.get("name"), "unit_number": up.get("unitNumber"), "type": up.get("unitType"),
        "city": city.get("city"), "property": pp.get("name"), "property_id": prop.get("resourceId"),
        "building_id": building.get("resourceId"), "building": building_label(unit_id),
        "address": _first(up.get("address", {}) and up.get("address", {}).get("fullAddress"),
                          (bp.get("address") or {}).get("fullAddress"), (pp.get("address") or {}).get("fullAddress")),
        "location": up.get("locationInBuilding"), "floor": up.get("floor"), "area_m2": up.get("area"),
        "max_guests": unit.get("maxOccupancy"), "bedrooms": unit.get("bedrooms"), "beds": up.get("beds"),
        "max_pets": unit.get("maxPetsAllowed"), "fees": (up.get("fees") or []) + (pp.get("fees") or []),
        "wifi": _first(up.get("wifiDetails"), bp.get("wifiDetails")),
        "technical": up.get("technical"), "facilities": up.get("facilities"),
        "check_in_steps": check_in_steps(unit_id),
        "equipment": equipment(unit_id),
        "check_out_time": _first(*(r.get("checkOutTime") for r in rules)),
        "check_out_instructions": _first(*(r.get("checkOutInstructions") for r in rules)),
        "fire_safety": _first(*(r.get("fireSafetyInstructions") for r in rules)),
        "first_aid": _first(*(r.get("firstAidInstructions") for r in rules)),
        "garbage": _first(*(r.get("garbageDisposal") for r in rules)),
        "parking": (prop.get("accessInfo") or {}).get("parking"),
        "elevator": ((building.get("otherDetails") or {}).get("elevator")),
        "contacts": contacts,
        "notes": [{"layer": n["layer"], "text": n["operationalInfo"]["notes"]}
                  for n in layers if (n.get("operationalInfo") or {}).get("notes")],
        "check_in_hints": [n["operationalInfo"]["checkInHints"] for n in layers
                           if (n.get("operationalInfo") or {}).get("checkInHints")],
        "faqs": [f for n in layers for f in (n.get("operationalInfo") or {}).get("faqs") or []],
        "nearby": [{"title": x["title"], "description": x.get("description")}
                   for n in layers for x in n.get("nearby") or []],
        "lexikon_notes": [n for n in STATE.lexikon_notes if n["unit_id"] == unit_id],
    }


def cleaning_hours(unit_id: str) -> float:
    for n in unit_layers(unit_id):
        m = re.search(r"(?i)cleaning takes (\d+(?:[.,]\d+)?)\s*h", (n.get("operationalInfo") or {}).get("notes") or "")
        if m:
            return float(m.group(1).replace(",", "."))
    return DEFAULT_CLEANING_HOURS


# --------------------------------------------------------------------------------------------------- reservations

def reservation(rid: str | None) -> dict | None:
    r = data().reservations.get(rid or "")
    if r is None:
        return None
    ch = STATE.reservation_changes.get(rid)
    return {**r, **ch} if ch else r


def get_reservation(rid: str) -> dict | None:
    """Alias used by Team C's text mode (scripts/text_chat.py --reservation)."""
    return reservation(rid)


def all_reservations() -> list[dict]:
    return [reservation(rid) for rid in data().reservations]


def stay_phase(r: dict, at: datetime | None = None) -> str:
    """cancelled | upcoming | arriving_today | in_house | departing_today | departed (by simulated date)."""
    if r["lifecycleState"] in CANCELLED:
        return "cancelled"
    today = (at or now()).date().isoformat()
    if r["arrivalDate"] > today:
        return "upcoming"
    if r["departureDate"] < today or r["lifecycleState"] in ("completed",):
        return "departed"
    if r["departureDate"] == today:
        return "departing_today"
    if r["arrivalDate"] == today and r["lifecycleState"] != "during_stay":
        return "arriving_today"
    return "in_house"


def _rank(r: dict, at: datetime) -> tuple:
    phase = stay_phase(r, at)
    today = at.date()
    arr, dep = date.fromisoformat(r["arrivalDate"]), date.fromisoformat(r["departureDate"])
    if phase == "in_house" or (phase == "departing_today" and r["lifecycleState"] == "during_stay"):
        return (0, 0)
    if phase in ("arriving_today", "upcoming") and (arr - today).days <= 14:
        return (1, (arr - today).days)
    if phase == "departing_today":
        return (2, 0)
    if phase == "upcoming":
        return (3, (arr - today).days)
    return (4, (today - dep).days)


def find_by_phone(phone: str | None, at: datetime | None = None) -> tuple[dict | None, list[dict]]:
    """Caller id -> most relevant reservation. DEMO_CALLER_OVERRIDE wins, cancelled bookings are ignored."""
    if not phone:
        return None, []
    at = at or now()
    p = config.normalize_phone(phone)
    override = config.settings.caller_overrides.get(p)
    if override and reservation(override):
        return reservation(override), [reservation(override)]
    digits = p.lstrip("+")
    cands = []
    for r in all_reservations():
        if stay_phase(r, at) == "cancelled":
            continue
        for field in ("phone", "reservationPagePhone"):
            v = r["guest"].get(field)
            if v and config.normalize_phone(v).lstrip("+") == digits:
                cands.append(r)
                break
    cands.sort(key=lambda r: _rank(r, at))
    return (cands[0] if cands else None), cands


def find_by_name(name: str, booking_ref: str | None = None, arrival_date: str | None = None,
                 apartment: str | None = None, at: datetime | None = None) -> list[tuple[dict, str | None]]:
    """Reservations whose guest matches `name`, each with the detail that matched (None = name only)."""
    at = at or now()
    tokens = [t for t in re.split(r"[\s,]+", fold(name)) if len(t) > 1]
    if not tokens:
        return []
    ref = re.sub(r"[\s-]", "", fold(booking_ref or ""))
    apt = fold(apartment or "")
    out = []
    for r in all_reservations():
        if stay_phase(r, at) == "cancelled":
            continue
        full = fold(r["guest"].get("fullName", ""))
        last = fold(r["guest"].get("lastName", ""))
        if not (all(t in full for t in tokens) or last in tokens):
            continue
        matched = None
        if ref and ref in {re.sub(r"[\s-]", "", fold(r.get(k) or "")) for k in
                           ("externalId", "channelReservationId", "resourceId")}:
            matched = "booking_ref"
        elif arrival_date and arrival_date[:10] == r["arrivalDate"]:
            matched = "arrival_date"
        elif apt and len(apt) >= 2:
            uname = fold(unit_name(r["unitResourceId"]) or r.get("listingName", ""))
            number = fold(data().units[r["unitResourceId"]]["profile"].get("unitNumber") or "")
            if apt in uname or uname in apt or (number and re.search(rf"\b{re.escape(number)}\b", apt)):
                matched = "apartment"
        out.append((r, matched))
    out.sort(key=lambda x: (x[1] is None, _rank(x[0], at)))
    return out


def next_arrival(unit_id: str, after_day: str) -> dict | None:
    rs = [r for r in all_reservations() if r["unitResourceId"] == unit_id and r["lifecycleState"] not in CANCELLED
          and r["arrivalDate"] >= after_day]
    return min(rs, key=lambda r: r["arrivalDate"]) if rs else None


def departure_on(unit_id: str, day: str) -> dict | None:
    return next((r for r in all_reservations() if r["unitResourceId"] == unit_id and r["departureDate"] == day
                 and r["lifecycleState"] not in CANCELLED), None)


def arrival_on(unit_id: str, day: str) -> dict | None:
    return next((r for r in all_reservations() if r["unitResourceId"] == unit_id and r["arrivalDate"] == day
                 and r["lifecycleState"] not in CANCELLED), None)


def previous_departure(unit_id: str, before_day: str) -> dict | None:
    rs = [r for r in all_reservations() if r["unitResourceId"] == unit_id and r["lifecycleState"] not in CANCELLED
          and r["departureDate"] <= before_day]
    return max(rs, key=lambda r: r["departureDate"]) if rs else None


def guest_summary(r: dict) -> dict:
    g = r["guest"]
    comp = g.get("composition") or {}
    extras = [e for e in (r.get("pricing") or {}).get("extras") or []]
    return {
        "reservation_id": r["resourceId"], "guest": g.get("fullName"), "language": g.get("preferredLanguage"),
        "apartment": unit_name(r["unitResourceId"]), "unit_id": r["unitResourceId"],
        "arrival": r["arrivalDate"], "departure": r["departureDate"],
        "check_in_time": r.get("checkInTime"), "check_out_time": r.get("checkOutTime"),
        "eta": (g.get("trip") or {}).get("estimatedArrivalTime"),
        "guests": comp.get("numberOfGuests"), "children": comp.get("children"), "pets": comp.get("pets"),
        "notes": (r.get("operationalData") or {}).get("guestNotes"),
        "invoice_to": (r.get("operationalData") or {}).get("invoiceTo"),
        "channel": r.get("channelName"), "booking_ref": r.get("channelReservationId"),
        "payment": r.get("paymentState"),
        "open_amount": round((r.get("totalPrice") or 0) - (r.get("totalPaid") or 0), 2),
        "unpaid_extras": [e["name"] for e in extras if e.get("status") == "unpaid"],
        "phase": stay_phase(r),
    }


# ------------------------------------------------------------------------------------------------------ knowledge

def _lang(text: str, tags: list[str]) -> str:
    if "de" in tags:
        return "de"
    t = f" {fold(text)} "
    return "de" if sum(w in t for w in (" und ", " der ", " die ", " nicht ", " ist ", " haben ")) >= 2 else "en"


def knowledge_for_unit(unit_id: str, query: str | None = None, include_internal: bool = False,
                       at: datetime | None = None) -> list[dict]:
    """Knowledge entries linked to the unit or anything above it. Bodies are redacted (no codes)."""
    at = at or now()
    ids = {n["resourceId"]: n["layer"] for n in unit_layers(unit_id)}
    out = []
    for k in data().knowledge:
        links = [l for l in k.get("links", []) if l.get("resourceId") in ids and l.get("linkMode") != "exclude"]
        if not links or k.get("status") != "published":
            continue
        if not k.get("aiEligible") and not include_internal:
            continue
        rev = k["latestRevision"]
        author = data().people.get(rev.get("createdBy"), {})
        revised = _dt(rev.get("createdAt"))
        age = (at - revised).days if revised else None
        out.append({
            "id": k["resourceId"], "title": rev.get("title"), "layer": ids[links[0]["resourceId"]],
            "body": redact(rev.get("bodyMarkdown", "").strip()), "tags": rev.get("tags", []),
            "language": _lang(rev.get("bodyMarkdown", ""), rev.get("tags", [])),
            "revised_at": rev.get("createdAt", "")[:10], "revision": rev.get("revision"),
            "author": author.get("name"), "author_role": author.get("description"),
            "age_days": age, "maybe_outdated": bool(age and age > 365),
        })
    for n in STATE.lexikon_notes:
        if n["unit_id"] == unit_id:
            out.append({"id": n["id"], "title": "Note from a call", "layer": "unit", "body": n["text"], "tags": [],
                        "language": _lang(n["text"], []), "revised_at": n["at"][:10], "revision": 1,
                        "author": n["source"], "author_role": "Arbio agent", "age_days": 0, "maybe_outdated": False})
    order = {"unit": 0, "building": 1, "property": 2, "city": 3}
    out.sort(key=lambda k: order.get(k["layer"], 9))
    if query:
        out = [k for k in out if _matches(query, f"{k['title']} {k['body']} {' '.join(k['tags'])}")]
    return out


_SYNONYMS = {
    "rauchmelder": "smoke detector", "melder": "detector", "piept": "beep", "heizung": "heating",
    "warmwasser": "hot water", "dusche": "shower", "schlüssel": "key", "schluessel": "key", "tür": "door",
    "schloss": "lock", "hund": "dog", "haustier": "pet", "wlan": "wifi", "internet": "wifi", "router": "wifi",
    "parken": "parking", "garage": "parking", "gepäck": "luggage", "babybett": "cot", "reinigung": "cleaning",
    "therme": "boiler", "keybox": "key box", "schlüsselbox": "key box",
}


def _matches(query: str, text: str) -> bool:
    q, t = fold(query), fold(text)
    words = [w for w in re.split(r"\W+", q) if len(w) >= 3]
    words += [fold(_SYNONYMS[w]) for w in list(words) if w in _SYNONYMS]
    return any(w in t for w in words) or (q and q in t)


# ----------------------------------------------------------------------------------------------------------- locks

def device_state(device_id: str, at: datetime | None = None) -> dict | None:
    base = data().devices.get(device_id)
    if base is None:
        return None
    dev = dict(base)
    for e in scenario_events(at, kinds=("device_event",)):
        if e["refs"].get("smartLockResourceId") != device_id:
            continue
        m = re.search(r"battery[^0-9]*(\d+)\s*%", e["text"], re.I)
        if m:
            dev.update(batteryLevel=int(m.group(1)), lastSeenAt=e["at"])
        if re.search(r"not reachable|offline", e["text"], re.I):
            dev.update(status="offline")
        if re.search(r"opened", e["text"], re.I):
            dev.update(lastSeenAt=e["at"])
    dev.update(STATE.device_changes.get(device_id, {}))
    return dev


def devices_for_unit(unit_id: str, at: datetime | None = None) -> list[dict]:
    out = []
    for s in check_in_steps(unit_id):
        if not s["smart_lock_id"]:
            continue
        d = device_state(s["smart_lock_id"], at) or {}
        battery = d.get("batteryLevel")
        out.append({"step": s["name"], "order": s["order"], "device_id": s["smart_lock_id"], "name": d.get("name"),
                    "provider": d.get("provider"), "kind": d.get("deviceKind"), "status": d.get("status"),
                    "online": d.get("status") == "online", "battery": battery,
                    "battery_low": battery is not None and battery <= 20, "lock_state": d.get("lockState"),
                    "last_seen": d.get("lastSeenAt"),
                    "remote_unlock_possible": d.get("provider") == "vendor_b" and d.get("status") == "online"})
    return out


def access_codes(rid: str, at: datetime | None = None) -> list[dict]:
    """INTERNAL. Contains the code values. Only the SMS tool may use them; never return them to the LLM."""
    at = at or now()
    out = []
    for c in data().codes:
        if c["reservationResourceId"] != rid:
            continue
        until = STATE.code_valid_until.get(rid, c["validUntil"])
        vf, vu = _dt(c["validFrom"]), _dt(until)
        status = "cancelled" if c["status"] == "cancelled" else (
            "scheduled" if at < vf else "expired" if at >= vu else "active")
        dev = data().devices.get(c["smartLockResourceId"], {})
        out.append({**c, "validUntil": until, "status": status, "device_name": dev.get("name")})
    return out


def backup_access(unit_id: str, at: datetime | None = None) -> dict:
    """Backup way in (key box). `code_candidates` is INTERNAL (code values); the rest can go to the LLM."""
    steps = [s for s in check_in_steps(unit_id) if s["classification"] == "backup" or "key_box" in s["method"]]
    cands = []
    u = data().units[unit_id]
    notes = (u.get("operationalInfo") or {}).get("notes") or ""
    for line in notes.splitlines():
        for m in _KEYBOX_CODE.finditer(line):
            cands.append({"code": m.group(1), "source": "unit notes", "date": u.get("updatedAt", "")[:10],
                          "author": None, "uncertain": "?" in line, "text": redact(line.strip())})
    ids = {n["resourceId"] for n in unit_layers(unit_id)}
    for k in data().knowledge:
        if not any(l.get("resourceId") in ids for l in k.get("links", [])):
            continue
        rev = k["latestRevision"]
        for m in _KEYBOX_CODE.finditer(rev["bodyMarkdown"]):
            cands.append({"code": m.group(1), "source": f"knowledge {k['resourceId']} ({rev.get('title')})",
                          "date": rev.get("createdAt", "")[:10],
                          "author": data().people.get(rev.get("createdBy"), {}).get("name"), "uncertain": False})
    # Certain sources first, then dated knowledge entries (newest first), then free-text unit notes.
    cands.sort(key=lambda c: (c["uncertain"], c["source"] == "unit notes", _neg_date(c["date"])))
    codes = list(dict.fromkeys(c["code"] for c in cands))
    return {
        "available": bool(steps),
        "location": steps[0]["instructions"] if steps else None,
        "storage": steps[0]["storage"] if steps else None,
        "code_on_file": bool(codes),
        "sources_disagree": len(codes) > 1,
        "sources": [{k: v for k, v in c.items() if k != "code"} for c in cands],
        "code_candidates": codes,  # INTERNAL
    }


def _neg_date(d: str) -> int:
    return -int(d.replace("-", "") or 0)


# ------------------------------------------------------------------------------------------------------------ jobs

def _apply_job(j: dict, at: datetime) -> dict:
    j = dict(j)
    # scenario: partner updates like "Dario can start Top 7 only at 12:00 instead of 11:00 today"
    for e in scenario_events(at, kinds=("partner_update",)):
        m = re.search(r"at (\d{1,2}:\d\d) instead of (\d{1,2}:\d\d)", e["text"])
        units = e["refs"].get("unitResourceIds") or e["situation_refs"].get("unitResourceIds") or []
        if (m and j["unitResourceId"] in units and j["department"] == "housekeeping"
                and j.get("scheduledDate") == e["at"][:10] and j.get("scheduledTime") == m.group(2).zfill(5)):
            j.update(scheduledTime=m.group(1).zfill(5), changedBy=f"{e['by']} ({e['at'][11:16]})")
    j.update(STATE.job_changes.get(j["jobId"], {}))
    return j


def jobs(unit_id: str | None = None, reservation_id: str | None = None, open_only: bool = False,
         at: datetime | None = None) -> list[dict]:
    at = at or now()
    out = []
    for j in data().jobs_list + STATE.new_jobs:
        if unit_id and j["unitResourceId"] != unit_id:
            continue
        if reservation_id and j.get("reservationResourceId") != reservation_id:
            continue
        j = _apply_job(j, at)
        if open_only and j["status"] == "finished":
            continue
        out.append(j)
    return sorted(out, key=lambda j: (j.get("scheduledDate") or "9999", j.get("scheduledTime") or ""))


def job_brief(j: dict) -> dict:
    return {"job_id": j["jobId"], "name": j["name"], "department": j["department"], "status": j["status"],
            "date": j.get("scheduledDate"), "time": j.get("scheduledTime"), "assignees": j.get("assignees"),
            "notes": _clip(j.get("notes"), 160)}


def departure_cleaning(rid: str, at: datetime | None = None) -> dict | None:
    return next((j for j in jobs(reservation_id=rid, at=at) if j["department"] == "housekeeping"), None)


def _partner_hours(unit_id: str) -> tuple[str, str] | None:
    p = cleaning_partner(unit_id)
    m = re.search(r"(\d{1,2}:\d\d) to (\d{1,2}:\d\d)", (p or {}).get("attributes", {}).get("availability", ""))
    return (m.group(1).zfill(5), m.group(2).zfill(5)) if m else None


def turnover(unit_id: str, day: str | None = None, at: datetime | None = None) -> dict:
    """Departure, cleaning and arrival for one unit and day, with the latest check-out / earliest check-in that fit."""
    at = at or now()
    day = day or at.date().isoformat()
    dep, arr = departure_on(unit_id, day), arrival_on(unit_id, day)
    hours = cleaning_hours(unit_id)
    dur = timedelta(hours=hours)
    clean = departure_cleaning(dep["resourceId"], at) if dep else None
    partner = _partner_hours(unit_id)
    out: dict[str, Any] = {"date": day, "unit": unit_name(unit_id), "cleaning_hours": hours}
    if dep:
        out["departing"] = {"reservation_id": dep["resourceId"], "guest": dep["guest"]["fullName"],
                            "check_out": dep["checkOutTime"]}
    if clean:
        start = at_time(day, clean.get("scheduledTime"), "11:00")
        out["cleaning"] = {"job_id": clean["jobId"], "start": hhmm(start), "ready_by": hhmm(start + dur),
                           "cleaner": ", ".join(clean.get("assignees") or []) or None,
                           "partner": (cleaning_partner(unit_id) or {}).get("name"), "status": clean["status"],
                           "changed_by": clean.get("changedBy")}
    if arr:
        out["arriving"] = {"reservation_id": arr["resourceId"], "guest": arr["guest"]["fullName"],
                           "check_in": arr["checkInTime"], "eta": (arr["guest"].get("trip") or {}).get(
                               "estimatedArrivalTime"), "guests": arr["guest"]["composition"].get("numberOfGuests"),
                           "pets": arr["guest"]["composition"].get("pets"),
                           "notes": (arr.get("operationalData") or {}).get("guestNotes"),
                           "payment": arr.get("paymentState"),
                           "unpaid_extras": [e["name"] for e in arr["pricing"].get("extras", [])
                                             if e.get("status") == "unpaid"]}
    # latest check-out: cleaning must finish before the next check-in and inside the partner's working hours
    limits = []
    if arr:
        limits.append(at_time(day, arr["checkInTime"]) - dur)
    if partner:
        limits.append(at_time(day, partner[1]) - dur)
    if dep:
        latest = min(limits) if limits else at_time(day, "14:00")
        base = at_time(day, dep["checkOutTime"])
        out["latest_check_out"] = hhmm(max(latest, base))
        out["late_check_out_possible"] = latest > base
    # earliest check-in: after the departure and the cleaning
    if arr:
        if dep:
            start = max(at_time(day, dep["checkOutTime"]),
                        at_time(day, clean.get("scheduledTime"), "11:00") if clean else at_time(day, "11:00"))
            out["earliest_check_in"] = hhmm(start + dur)
        else:
            out["earliest_check_in"] = "12:00" if at < at_time(day, "12:00") else hhmm(at)
    return out


# --------------------------------------------------------------------------------------------------- availability

def available_units(start: str, end: str, guests: int = 1, near_unit_id: str | None = None,
                    exclude_reservation: str | None = None) -> list[dict]:
    """Free units for [start, end) that fit `guests`, ordered: same unit, same building, same property, same city."""
    near = unit_layers(near_unit_id) if near_unit_id else []
    near_ids = [n["resourceId"] for n in near]
    out = []
    for uid, u in data().units.items():
        if (u.get("maxOccupancy") or 0) < guests:
            continue
        busy = [r for r in all_reservations() if r["unitResourceId"] == uid and r["lifecycleState"] not in CANCELLED
                and r["resourceId"] != exclude_reservation and r["arrivalDate"] < end and r["departureDate"] > start]
        if busy:
            continue
        ids = [n["resourceId"] for n in unit_layers(uid)]
        rel = "other_city"
        for i, name in enumerate(("same_unit", "same_building", "same_property", "same_city")):
            if near_ids and len(near_ids) > i and near_ids[i] in ids:
                rel = name
                break
        out.append({"unit_id": uid, "name": u["profile"]["name"], "relation": rel, "city": city_of(uid),
                    "max_guests": u.get("maxOccupancy"), "bedrooms": u.get("bedrooms"),
                    "max_pets": u.get("maxPetsAllowed"),
                    "downgrade": bool(near_unit_id and (u.get("bedrooms") or 0) < (
                        data().units[near_unit_id].get("bedrooms") or 0))})
    order = {"same_unit": 0, "same_building": 1, "same_property": 2, "same_city": 3, "other_city": 4}
    return sorted(out, key=lambda x: (order[x["relation"]], x["downgrade"]))


def free_nights(unit_id: str, start: str, end: str, exclude_reservation: str | None = None) -> list[str]:
    """Nights (ISO dates) in [start, end) on which the unit is free."""
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    rs = [r for r in all_reservations() if r["unitResourceId"] == unit_id and r["lifecycleState"] not in CANCELLED
          and r["resourceId"] != exclude_reservation]
    out = []
    while s < e:
        d = s.isoformat()
        if not any(r["arrivalDate"] <= d < r["departureDate"] for r in rs):
            out.append(d)
        s += timedelta(days=1)
    return out


# ---------------------------------------------------------------------------------------------------------- people

def people(kind: str | None = None, city: str | None = None) -> list[dict]:
    out = []
    for p in data().people_list:
        if kind and p["type"].lower() != kind.lower():
            continue
        if city and (p.get("attributes") or {}).get("city") not in (city, None):
            continue
        out.append(p)
    return out


def person(name: str) -> dict | None:
    f = fold(name)
    return next((p for p in data().people_list if fold(p["name"]) == f), None) or next(
        (p for p in data().people_list if f and f in fold(p["name"])), None)


def _city_key(unit_id: str) -> str:
    return city_of(unit_id)  # "Berlin" | "Wien"


def cleaning_partner(unit_id: str) -> dict | None:
    city = _city_key(unit_id)
    return next((p for p in data().people_list if p["type"] == "Team" and "Cleaning partner" in (p.get(
        "description") or "") and (p.get("attributes") or {}).get("city") == city), None)


def _weekend(at: datetime) -> bool:
    return at.weekday() >= 5


def _brief(p: dict, role: str, why: str | None = None) -> dict:
    a = p.get("attributes") or {}
    parent = data().people.get(p.get("parent") or "", {})
    return {"name": p["name"], "role": role, "kind": p["type"], "team": parent.get("name"),
            "languages": a.get("languages"), "availability": a.get("availability"), "note": why}


def responsible(unit_id: str, role: str, at: datetime | None = None, trade: str | None = None) -> dict | None:
    """Who to contact for a role at this unit right now. Never returns phone numbers or emails.

    role: cleaning | field_ops | property_management | technician | building_management | human |
          guest_experience | central_ops | finops
    """
    at = at or now()
    city = _city_key(unit_id)
    pm_team = "property_management_de" if city == "Berlin" else "property_management_at"
    team_ids = {p["name"]: p["_id"] for p in data().people_list if p["type"] == "Team"}
    members = lambda team: [p for p in data().people_list if p.get("parent") == team_ids.get(team)]  # noqa: E731

    if role == "cleaning":
        partner = cleaning_partner(unit_id)
        today_job = next((j for j in jobs(unit_id=unit_id, open_only=True, at=at)
                          if j["department"] == "housekeeping" and j.get("scheduledDate") >= at.date().isoformat()),
                         None)
        cleaner = person(today_job["assignees"][0]) if today_job and today_job.get("assignees") else None
        out = _brief(partner, "cleaning") if partner else {"role": "cleaning"}
        if cleaner:
            out["cleaner"] = cleaner["name"]
            out["cleaner_languages"] = (cleaner.get("attributes") or {}).get("languages")
        return out

    if role in ("field_ops", "property_management"):
        staff = members(pm_team)
        weekend = _weekend(at)
        if role == "field_ops":
            cands = [p for p in staff if "field ops" in (p.get("description") or "").lower()]
            ok = [p for p in cands if not (weekend and "not reachable on weekends" in
                                            (p.get("attributes") or {}).get("availability", "").lower())]
            if ok:
                return _brief(ok[0], "field_ops")
        oncall = [p for p in staff if "on call" in (p.get("attributes") or {}).get("availability", "").lower()
                  and "not reachable" not in (p.get("attributes") or {}).get("availability", "").lower()]
        # Berlin: "Jonas ... On call this weekend: Sophie" -> prefer the person who IS on call
        explicit = [p for p in oncall if re.search(r"(?i)^on call|, on call", (p.get("attributes") or {}).get(
            "availability", ""))]
        pick = (explicit or oncall or staff or [None])[0] if weekend else next(
            (p for p in staff if "manager" in (p.get("description") or "").lower()), (staff or [None])[0])
        why = "on call this weekend" if weekend else None
        if role == "field_ops" and pick:
            why = "field ops not reachable on weekends, property manager on call" if weekend else why
        return _brief(pick, role, why) if pick else None

    if role == "technician":
        techs = [p for p in data().people_list if p["type"] == "Technician"
                 and (p.get("attributes") or {}).get("city") == city]
        t = fold(trade or "")
        def score(p: dict) -> int:
            desc = fold(p.get("description") or "")
            words = {"heating": ["heating", "boiler", "plumbing"], "hot water": ["heating", "plumbing"],
                     "electric": ["electric"], "pest": ["pest"], "appliance": ["appliances", "electric"],
                     "washing": ["appliances", "electric"], "lock": ["lock"], "plumbing": ["plumbing"]}
            keys = next((v for k, v in words.items() if k in t), [t] if t else [])
            return sum(k in desc for k in keys)
        techs.sort(key=score, reverse=True)
        return _brief(techs[0], "technician") if techs else None

    if role == "building_management":
        for n in unit_layers(unit_id):
            for c in n.get("pointOfContacts") or []:
                if c.get("type") == "property_manager_external":
                    name = " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x)
                    return {"name": name, "role": "building_management", "kind": "external",
                            "note": "Building management (Hausverwaltung): common parts, central heating, house door"}
        return None

    if role == "human":
        gc = members("guest_comm_de_at")
        hour = at.hour
        if hour >= 23 or hour < 7:
            night = [p for p in gc if "night" in (p.get("attributes") or {}).get("availability", "").lower()]
            if night:
                return _brief(night[0], "human", "night phone")
        return {"name": "Guest Communication", "role": "human", "kind": "Team",
                "availability": "07:00 to 23:00"}

    if role in ("guest_experience", "central_ops", "finops"):
        t = next((p for p in data().people_list if p["type"] == "Team" and p["name"] == role), None)
        return _brief(t, role) if t else None
    return None


# -------------------------------------------------------------------------------------------- messages and emails

def messages(rid: str, at: datetime | None = None) -> list[dict]:
    """All messages of a reservation until `at`, incl. scenario guest messages that already happened. Redacted."""
    at = at or now()
    out = []
    conv = data().conv_by_rsv.get(rid)
    for m in (conv or {}).get("messages", []):
        if _dt(m["date"]) > at:
            continue
        who = "guest" if m.get("isIncoming") else (m.get("sentBy") or "Arbio")
        text = m.get("body", "")
        if who == "Arbio (automatic message)" and ("code" in text.lower() or "check-in from" in text.lower()):
            text = "[automatic check-in guide with codes, steps and wifi]" if "code" in text.lower() else text
        out.append({"at": m["date"], "from": who, "text": redact(text)})
    for e in scenario_events(at, kinds=("guest_message",)):
        if e["refs"].get("reservationResourceId") == rid:
            out.append({"at": e["at"], "from": "guest", "text": redact(e["text"]), "live_event": True})
    return sorted(out, key=lambda m: m["at"])


def message_digest(rid: str, at: datetime | None = None, limit: int = 8) -> list[str]:
    """Short lines 'HH:MM guest: ...' of the recent conversation (skips booking confirmations)."""
    lines = []
    for m in messages(rid, at):
        if m["from"] == "Arbio (automatic message)" and "thank you for booking" in m["text"].lower():
            continue
        when = m["at"][5:10].replace("-", ".") + " " + m["at"][11:16]
        lines.append(f"{when} {m['from']}: {_clip(m['text'], 200)}")
    return lines[-limit:]


def _email_keys(unit_id: str) -> tuple[list[str], list[str], list[str]]:
    """(property keywords, this building keywords, other building keywords) for plain-text email search."""
    prop = _layer(unit_id, "property")
    addr = (prop.get("profile") or {}).get("address") or {}
    street = addr.get("street") or ""
    keys = [k for k in {street, (prop.get("profile") or {}).get("name", ""),
                        re.sub(r"(?i)stra(ß|ss)e$", "str", street)} if k]
    label = fold(building_label(unit_id) or "")
    mine = []
    if "front" in label:
        mine = ["vorderhaus", "front building", " vh"]
    elif "back" in label:
        mine = ["hinterhaus", "back building", " hh"]
    other = {"vorderhaus": ["hinterhaus", "back building", " hh "],
             "hinterhaus": ["vorderhaus", "front building", " vh "]}
    others = other.get(mine[0], []) if mine else []
    return keys, mine, others


def emails_for_unit(unit_id: str, at: datetime | None = None, since_days: int = 30) -> list[dict]:
    """Ops mailbox emails that mention this flat's property/building (emails are not linked by id)."""
    at = at or now()
    keys, mine, others = _email_keys(unit_id)
    uname = fold(unit_name(unit_id) or "")
    number = fold(data().units[unit_id]["profile"].get("unitNumber") or "")
    out = []
    for e in data().emails:
        rec = _dt(e["receivedAt"])
        if rec > at or (at - rec).days > since_days:
            continue
        text = f" {fold(e['subject'])} {fold(e['body'])} "
        if not any(fold(k) in text for k in keys) and uname not in text:
            continue
        mentions_mine = any(k in text for k in mine)
        if not mentions_mine and any(k in text for k in others):
            continue  # about another building of the same property
        if number and re.search(r"\btop\s*\d+", text) and not re.search(rf"\btop\s*{re.escape(number.replace('top', '').strip())}\b", text):
            continue  # names another flat ("Top 12") of the same building
        out.append({"at": e["receivedAt"], "from": e["from"]["name"], "subject": e["subject"],
                    "summary": redact(_clip(e["body"], 400)), "gist": redact(_gist(e["body"])), "read": e.get("read"),
                    "about_building": mentions_mine})
    return out


def _gist(body: str) -> str:
    """The lines of an email that carry facts (times, dates, problems), without greetings and signatures."""
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    keep = [l for l in lines if re.search(r"\d{1,2}[:.]\d{2}|\d{1,2}\.\d{1,2}\.|code|#", l, re.I)
            or any(w in fold(l) for w in _ISSUE_WORDS)]
    keep = [l for l in keep if not re.match(r"(?i)(datum|date|von|from|betreff|subject):", l)]
    return " ".join(keep or lines[:3])


_ISSUE_WORDS = ("hot water", "warm water", "heating", "radiator", "cold", "warmwasser", "heizung", "kalt",
                "no water", "power", "strom", "lift", "door", "tür", "internet", "wifi")


def building_alerts(unit_id: str, at: datetime | None = None) -> list[str]:
    """Known problems around this flat: ops emails about the building and today's complaints from neighbours."""
    at = at or now()
    out = []
    for e in emails_for_unit(unit_id, at, since_days=14):
        flag = "" if e["read"] else " (unread in the ops mailbox)"
        out.append(f"Email {e['at'][5:10]} from {e['from']}: {e['subject']}. {_clip(e['gist'], 300)}{flag}")
    building = _layer(unit_id, "building").get("resourceId")
    today = at.date().isoformat()
    for r in all_reservations():
        uid = r["unitResourceId"]
        if uid == unit_id or _layer(uid, "building").get("resourceId") != building:
            continue
        for m in messages(r["resourceId"], at):
            if m["from"] == "guest" and m["at"][:10] == today and any(w in fold(m["text"]) for w in _ISSUE_WORDS):
                out.append(f"Neighbour flat {unit_name(uid)} today {m['at'][11:16]}: {_clip(m['text'], 160)}")
    return out
