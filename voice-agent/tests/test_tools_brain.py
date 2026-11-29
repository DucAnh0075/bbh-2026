"""Tool behaviour, policy guards and prompt. Notify is mocked (no SMS, no calls). Owner: Team B."""

from __future__ import annotations

import json

import pytest

from app import config
from app.arbio import store
from app.arbio.state import STATE
from app.brain import prompt, tools
from app.cases import store as cases
from app.context import CallContext
from tests.arbio_fixtures import *  # noqa: F401,F403
from tests.arbio_fixtures import HOFFMANN_PHONE, OKAFOR_PHONE, S02_NOW, S06_NOW, run, secrets_in

HOFFMANN, OKAFOR, BERGER = "rsv-20f03ee86992", "rsv-198d6c3f0eda", "rsv-a461f8854adb"


def call(name, args, ctx):
    return run(tools.dispatch(name, args, ctx))


def hoffmann_call(at) -> CallContext:
    at(S06_NOW)
    ctx = CallContext(channel="phone", caller_number=HOFFMANN_PHONE)
    run(tools.prepare_call(ctx))
    return ctx


DEMO_PHONE = "+49 151 1234 5678"  # DEMO_CALLER_OVERRIDE style: a real phone mapped to Okafor's booking


def okafor_call(at, phone: str = OKAFOR_PHONE) -> CallContext:
    at(S02_NOW)
    ctx = CallContext(channel="phone", caller_number=phone)
    run(tools.prepare_call(ctx))
    return ctx


@pytest.fixture
def demo_phone(monkeypatch):
    monkeypatch.setitem(config.settings.caller_overrides, config.normalize_phone(DEMO_PHONE), OKAFOR)
    return DEMO_PHONE


# ------------------------------------------------------------------------------------------------ contract

def test_schemas_are_well_formed():
    names = [t["name"] for t in tools.TOOL_SCHEMAS]
    assert len(names) == len(set(names))
    for t in tools.TOOL_SCHEMAS:
        assert set(t) == {"name", "description", "properties", "required"}
        assert set(t["required"]) <= set(t["properties"])
        assert t["name"] in tools._HANDLERS
    assert set(tools.FILLER) <= set(names)
    assert all({"de", "en"} <= set(v) for v in tools.FILLER.values())
    json.dumps(tools.TOOL_SCHEMAS)


def test_unknown_tool_and_no_booking_give_errors():
    ctx = CallContext(channel="text")
    assert "error" in call("nope", {}, ctx)
    assert "error" in call("get_stay_context", {}, ctx)
    assert "error" in call("send_access_instructions_sms", {"what": "door_code"}, ctx)


# ------------------------------------------------------------------------------------------------ identify

def test_identify_by_caller_id_sets_context_and_language(at):
    at(S06_NOW)
    switched = []

    async def on_lang(lang):
        switched.append(lang)

    ctx = CallContext(channel="phone", caller_number=HOFFMANN_PHONE, on_language_change=on_lang)
    res = call("identify_caller", {}, ctx)
    assert res["found"] and res["verified"] and res["language"] == "de"
    assert (ctx.reservation_id, ctx.unit_id, ctx.guest_name) == (HOFFMANN, "unt-7c8c5824772c", "Markus Hoffmann")
    assert ctx.verified and ctx.language == "de" and switched == ["de"]
    assert any("03:12" in m for m in res["messages_so_far"])
    assert not secrets_in(res)


def test_identify_by_name_requires_a_detail(at):
    at(S02_NOW)
    ctx = CallContext(channel="text")
    res = call("identify_caller", {"name": "Daniel Okafor"}, ctx)
    # the name alone finds his current stay, but only a detail verifies him (codes, booking details)
    assert res["found"] and ctx.reservation_id == OKAFOR and not ctx.verified
    res = call("identify_caller", {"name": "Daniel Okafor", "apartment": "Studio 11"}, ctx)
    assert res["found"] and ctx.verified and ctx.reservation_id == OKAFOR and ctx.language == "en"


def test_spoken_phone_number_is_not_verification(at):
    at(S06_NOW)
    ctx = CallContext(channel="text")
    res = call("identify_caller", {"phone": HOFFMANN_PHONE}, ctx)
    assert res["found"] and not res["verified"] and not ctx.verified


# ------------------------------------------------------------------------------------------------ codes / SMS

def test_lock_status_never_contains_codes(at):
    ctx = okafor_call(at)
    res = call("get_lock_status", {}, ctx)
    apt = next(d for d in res["doors"] if d["step"] == "Apartment door")
    assert apt["status"] == "offline" and apt["battery"] == 5
    assert "offline" in res["diagnosis"] and res["backup_key"]["code_on_file"]
    assert not secrets_in(res)


def test_sms_needs_verification(at, spy):
    at(S02_NOW)
    ctx = CallContext(channel="phone", caller_number="+49 30 0000000")
    call("identify_caller", {"name": "Daniel Okafor"}, ctx)  # name only: not verified
    ctx.reservation_id = OKAFOR  # even if someone forces the booking in
    res = call("send_access_instructions_sms", {"what": "door_code"}, ctx)
    assert "error" in res and spy.sms == []


def test_sms_only_to_caller_number_and_code_not_in_result(at, spy, demo_phone):
    ctx = okafor_call(at, demo_phone)
    assert ctx.reservation_id == OKAFOR and ctx.verified
    res = call("send_access_instructions_sms", {"what": "door_code"}, ctx)
    assert res["sent"] and res["to"].endswith("number ending 78")
    assert spy.sms[0]["to"] == demo_phone and spy.sms[0]["to_role"] == "guest"
    assert "833445" in spy.sms[0]["text"]
    assert not secrets_in(res)
    case = cases.get_case(res["case_id"])
    assert not secrets_in(case)  # the case log is redacted too


def test_sms_never_goes_to_a_data_pack_number(at, spy):
    ctx = okafor_call(at)  # phone call whose caller id is the (fake) number from the data pack
    res = call("send_access_instructions_sms", {"what": "door_code"}, ctx)
    assert res["sent"] and spy.sms[0]["to"] is None and spy.sms[0]["to_role"] == "guest"


def test_sms_on_phone_without_caller_id_is_refused(at, spy):
    at(S02_NOW)
    ctx = CallContext(channel="phone")
    call("identify_caller", {"name": "Okafor", "booking_reference": store.reservation(OKAFOR)["externalId"]}, ctx)
    assert ctx.verified
    res = call("send_access_instructions_sms", {"what": "door_code"}, ctx)
    assert "error" in res and spy.sms == []


def test_browser_demo_mode(at, spy):
    """Team A: browser mode passes the demo guest's data-pack phone and sets ctx.demo_reservation_id."""
    at(S06_NOW)
    ctx = CallContext(channel="browser", caller_number="+49 171 39200 65")  # shared by Berger and Lukas Wolf
    ctx.demo_reservation_id = "rsv-20bd6262100b"  # Lukas Wolf picked in the UI
    res = call("identify_caller", {"phone": ctx.caller_number}, ctx)
    assert res["verified"] and ctx.reservation_id == "rsv-20bd6262100b"
    ctx = CallContext(channel="browser", caller_number=HOFFMANN_PHONE)
    res = call("identify_caller", {"phone": HOFFMANN_PHONE}, ctx)  # pipeline passes caller id as phone
    assert res["verified"] and ctx.reservation_id == HOFFMANN
    res = call("send_access_instructions_sms", {"what": "wifi"}, ctx)
    assert res["sent"] and spy.sms[0]["to"] is None  # routed by notify, never to the data-pack number


def test_s02_backup_key_flow(at, spy):
    ctx = okafor_call(at)
    assert call("remote_unlock", {}, ctx)["ok"] is False  # lock offline
    res = call("send_access_instructions_sms", {"what": "backup_key"}, ctx)
    assert res["sent"] and "job_created" in res and "note" in res  # codes disagree in the data
    text = spy.sms[0]["text"]
    assert "1937" in text and "2580" in text and "bike room" in text
    assert not secrets_in(res)
    job = call("create_job", {"kind": "battery", "title": "Change lock batteries Studio 11", "priority": "high"}, ctx)
    assert job["assigned_to"] == "Sophie Wendt"
    open_jobs = [j["name"] for j in store.jobs(unit_id=ctx.unit_id, open_only=True)]
    assert any("key box" in n for n in open_jobs) and "Change lock batteries Studio 11" in open_jobs
    actions = [a["kind"] for a in cases.get_case(ctx.case_ids[0])["actions"]]
    assert actions.count("job") == 2 and "sms" in actions


def test_remote_unlock_when_online(at, spy):
    ctx = hoffmann_call(at)
    res = call("remote_unlock", {}, ctx)
    assert res["ok"] and store.device_state("sml-26725a3d7df4")["lockState"] == "unlocked"


def test_every_tool_result_is_code_free(at, spy):
    for ctx in (okafor_call(at), hoffmann_call(at)):
        for name, args in [("get_stay_context", {}), ("get_stay_context", {"topic": "key"}),
                           ("search_knowledge", {"query": "key box code"}), ("get_lock_status", {}),
                           ("check_cleaning_plan", {}), ("send_access_instructions_sms", {"what": "wifi"}),
                           ("send_access_instructions_sms", {"what": "backup_key"})]:
            res = call(name, args, ctx)
            assert not secrets_in(res), (name, res)
        assert not secrets_in(prompt.build_system_prompt(ctx))
        assert not secrets_in([line.text for line in ctx.transcript])


# ------------------------------------------------------------------------------------------------ S06 flow

def test_check_cleaning_plan_hides_other_guest(at):
    ctx = hoffmann_call(at)
    plan = call("check_cleaning_plan", {}, ctx)
    assert plan["latest_check_out"] == "12:00" and plan["arriving"]["who"] == "another guest"
    assert "Berger" not in json.dumps(plan)


def test_move_cleaning_updates_overlay_calls_partner_and_logs(at, spy):
    ctx = hoffmann_call(at)
    res = call("move_cleaning", {"new_time": "12:00", "reason": "late check-out"}, ctx)
    assert res["ok"] and res["cleaning"]["start"] == "12:00" and res["cleaning"]["ready_by"] == "15:00"
    assert store.departure_cleaning(HOFFMANN)["scheduledTime"] == "12:00"
    assert spy.calls[0]["to_role"] == "cleaning" and spy.calls[0]["person_name"] == "Dario Lukić"
    assert "verschieben" in spy.calls[0]["script"] and spy.calls[0]["language"] == "de"  # Dario: hr/de
    assert spy.calls[0]["case_id"] == res["case_id"]  # notify logs the call on the case (no duplicate)
    actions = cases.get_case(res["case_id"])["actions"]
    assert [a["kind"] for a in actions].count("call") == 1 and actions[-1]["status"] == "confirmed"


def test_move_cleaning_refuses_clash_with_next_arrival(at, spy):
    ctx = hoffmann_call(at)
    res = call("move_cleaning", {"new_time": "13:00", "reason": "late check-out"}, ctx)
    assert res["ok"] is False and res["latest_start"] == "12:00" and spy.calls == []
    assert store.departure_cleaning(HOFFMANN)["scheduledTime"] == "11:00"


def test_goodwill_late_checkout_rules(at, spy):
    ctx = hoffmann_call(at)
    res = call("offer_goodwill", {"kind": "late_checkout", "time": "13:00", "reason": "smoke detector"}, ctx)
    assert res["granted"] is False and res["latest_possible"] == "12:00"
    assert store.reservation(HOFFMANN)["checkOutTime"] == "10:00"
    res = call("offer_goodwill", {"kind": "late_checkout", "time": "12:00", "reason": "smoke detector"}, ctx)
    assert res["granted"] and res["free"] and res["check_out"] == "12:00"
    assert store.reservation(HOFFMANN)["checkOutTime"] == "12:00"
    assert store.departure_cleaning(HOFFMANN)["scheduledTime"] == "12:00"  # cleaning moved with it
    assert all(c["validUntil"].startswith("2026-11-28T12:00") for c in store.access_codes(HOFFMANN))
    assert res["next_guests_informed"] == "yes, flat ready from 15:00"  # told automatically


def test_goodwill_money_is_decided_by_the_ai(at, spy):
    ctx = hoffmann_call(at)
    res = call("offer_goodwill", {"kind": "refund", "nights": 1, "reason": "no sleep"}, ctx)
    assert res["granted"] and res["amount_eur"] > 0
    res = call("offer_goodwill", {"kind": "compensation", "amount_eur": 99999, "reason": "no sleep"}, ctx)
    assert res["granted"] is False and res["max_eur"] > 0  # above the limit: offer the maximum, no human
    res = call("offer_goodwill", {"kind": "compensation", "amount_eur": res["max_eur"], "reason": "no sleep"}, ctx)
    assert res["granted"]
    res = call("offer_goodwill", {"kind": "move", "reason": "x"}, ctx)
    assert "relocate_guest" in res["next"]
    assert not any(a["kind"] == "approval_request" for c in cases.list_cases() for a in c["actions"])


def test_inform_next_guest_uses_role_not_number(at, spy):
    ctx = hoffmann_call(at)
    res = call("inform_next_guest", {"message": "Die Wohnung ist ab 15 Uhr bereit."}, ctx)
    assert res["sent"] and spy.sms[0]["to"] is None and spy.sms[0]["to_role"] == "next_guest"
    assert "Berger" not in json.dumps(res)
    assert "Emma Berger" in cases.get_case(res["case_id"])["actions"][-1]["target"]


def test_owner_is_never_contacted(at, spy):
    ctx = hoffmann_call(at)
    res = call("notify_person", {"role": "owner", "message": "Smoke detector replaced", "channel": "call"}, ctx)
    assert res["role"] == "property_management" and "never" in res["note"]
    assert all(c["to_role"] != "owner" for c in spy.calls) and all(s["to_role"] != "owner" for s in spy.sms)
    assert res["contacted"] == "Katharina Gruber"


def test_update_lexikon_marks_equipment(at):
    ctx = hoffmann_call(at)
    res = call("update_lexikon", {"note": "Kids room detector at end of life", "item": "Smoke detector",
                                  "status": "to_be_replaced"}, ctx)
    assert res["saved"]
    eq = next(e for e in store.equipment(ctx.unit_id) if e["name"] == "Smoke detector")
    assert eq["status"] == "to_be_replaced"
    assert any(k["body"].startswith("Kids room") for k in store.knowledge_for_unit(ctx.unit_id))


def test_emergency_is_handled_without_handover(at, spy):
    ctx = hoffmann_call(at)
    transferred = []

    async def on_transfer(target):
        transferred.append(target)

    ctx.on_transfer = on_transfer
    res = call("handle_emergency", {"what": "Water is dripping from the ceiling in the bathroom", "trade": "plumbing",
                                    "building_wide": True, "danger_to_life": True}, ctx)
    assert "112" in res["say_first"] and transferred == []  # nobody takes the call over
    roles = [c["to_role"] for c in spy.calls]
    assert "technician" in roles and "building_management" in roles
    assert "escalate_to_human" not in {t["name"] for t in tools.TOOL_SCHEMAS}


def test_relocate_guest_moves_the_booking(at, spy):
    # The weekend is fully booked; Mateusz Wojcik (Stadtbahn Studio, from 29.11.) has free alternatives.
    at("2026-11-29T11:00:00+01:00")
    ctx = CallContext(channel="text", demo_reservation_id="rsv-640448e63676")
    call("identify_caller", {}, ctx)
    old = ctx.unit_id
    free = call("check_availability", {}, ctx)
    assert free["options"] and all(o["relation"] != "same_unit" for o in free["options"]), free
    res = call("relocate_guest", {"apartment": free["options"][0]["name"], "reason": "bed bugs"}, ctx)
    assert res["moved"] and ctx.unit_id != old
    assert store.reservation("rsv-640448e63676")["unitResourceId"] == ctx.unit_id
    assert any(sms["to_role"] == "guest" for sms in spy.sms)


def test_move_when_nothing_is_free_offers_hotel(at, spy):
    ctx = okafor_call(at)
    free = call("check_availability", {}, ctx)
    assert free["options"] == [] and "hotel" in free["note"]
    res = call("relocate_guest", {"apartment": "Lindenhof Studio 11", "reason": "x"}, ctx)
    assert res["moved"] is False


def test_confirm_resolution_close_rules(at, spy):
    ctx = hoffmann_call(at)
    call("offer_goodwill", {"kind": "late_checkout", "time": "12:00", "reason": "smoke detector"}, ctx)
    res = call("confirm_resolution", {"fix_confirmed": False, "guest_confirmed": True, "summary": "new detector due"},
               ctx)
    assert res["cases"][0]["status"] != "closed"
    res = call("confirm_resolution", {"fix_confirmed": True, "guest_confirmed": True, "summary": "done"}, ctx)
    assert res["cases"][0]["status"] == "closed"


def test_switch_language(at):
    ctx = hoffmann_call(at)
    assert call("switch_language", {"language": "en"}, ctx)["language"] == "en"
    assert call("switch_language", {"language": "it"}, ctx)["language"] == "en"  # the agent speaks de/en/fr/es/pt only


def test_availability_tool(at):
    ctx = hoffmann_call(at)
    res = call("check_availability", {"start_date": "2026-11-28", "end_date": "2026-11-29"}, ctx)
    assert res["same_flat_free"] is False and "next" in res


# ------------------------------------------------------------------------------------------------ prompt

def test_prompt_contains_rules_time_and_stay(at):
    ctx = hoffmann_call(at)
    p = prompt.build_system_prompt(ctx)
    assert "digital assistant" in p and "Never claim to be human" in p
    assert "28.11.2026 10:12" in p and "Samstag" in p
    assert "Hofgarten Family 7" in p and "03:12" in p and "08:40" in p
    assert "latest possible check-out 12:00" in p
    assert "Ei Electronics" in p  # Lexikon entry for what the guest wrote, no tool round-trip needed
    assert "Berger" not in p


def test_prompt_s02_knows_lock_and_building(at):
    ctx = okafor_call(at)
    p = prompt.build_system_prompt(ctx)
    assert "offline, battery 5%" in p and "Vorderhaus" in p and "Studio 11: door and keypad" in p


def test_greetings(at):
    ctx = hoffmann_call(at)
    assert prompt.greeting(ctx).startswith("Guten Morgen Markus Hoffmann, hier ist Nam von Arbio")
    ctx2 = okafor_call(at)
    assert prompt.greeting(ctx2) == "Good evening Daniel, this is Nam from Arbio. How can I help?"
    anon = CallContext(channel="text", language="de")
    assert "Nam von Arbio" in prompt.greeting(anon) and "Herr" not in prompt.greeting(anon)
    assert "not identified" in prompt.build_system_prompt(anon)


def test_state_reset_between_tests():
    assert STATE.log == []


def test_end_call_uses_end_target(at):
    ctx = hoffmann_call(at)
    targets = []

    async def on_transfer(t):
        targets.append(t)

    ctx.on_transfer = on_transfer
    assert call("end_call", {}, ctx)["ending"] and targets == ["end"]
