"""Data layer facts for S06, S02, S04 and the overlay. Owner: Team B."""

from __future__ import annotations

import hashlib

from app import config
from app.arbio import store
from app.arbio.state import STATE
from tests.arbio_fixtures import *  # noqa: F401,F403
from tests.arbio_fixtures import HOFFMANN_PHONE, OKAFOR_PHONE, S02_NOW, S06_AFTER_PARTNER, S06_NOW, secrets_in

TOP7, STUDIO11, BALCONY21, LOFT31 = "unt-7c8c5824772c", "unt-04d1cfc2733a", "unt-6afae923ccc8", "unt-a80ad179fd0b"
HOFFMANN, BERGER, OKAFOR, WHITFIELD = "rsv-20f03ee86992", "rsv-a461f8854adb", "rsv-198d6c3f0eda", "rsv-03585cf0370c"


# ------------------------------------------------------------------------------------------------- inheritance

def test_inheritance_merges_check_in_steps_from_all_layers():
    steps = store.unit_view(STUDIO11)["check_in_steps"]
    assert [(s["order"], s["name"], s["layer"]) for s in steps] == [
        (1, "Courtyard gate", "property"), (2, "Front building door", "building"),
        (3, "Apartment door", "unit"), (4, "Backup key", "unit")]
    assert steps[2]["provider"] == "vendor_b" and steps[2]["smart_lock_id"] == "sml-a8eb8ee4c426"
    assert steps[3]["classification"] == "backup" and steps[3]["storage"] == "Burg-Wächter KeySafe 20"


def test_unit_view_inherits_house_rules_and_contacts():
    v = store.unit_view(STUDIO11)
    assert v["check_out_time"] == "11:00"  # from property Lindenhof
    assert v["address"] == "Lindenhofer Straße 38, 10437 Berlin"
    assert v["building"] == "Front building (Vorderhaus)"
    assert {c["type"] for c in v["contacts"]} >= {"owner", "property_manager_external", "property_manager_arbio"}
    t7 = store.unit_view(TOP7)
    assert t7["check_out_time"] == "10:00" and t7["max_pets"] == 1 and t7["city"] == "Wien"
    assert t7["wifi"]["ssid"] == "Hofgarten-Top7"
    assert [s["name"] for s in t7["check_in_steps"]] == ["Building door", "Apartment door", "Backup key"]


# ------------------------------------------------------------------------------------------------------- S06

def test_s06_reservations(at):
    at(S06_NOW)
    h, b = store.reservation(HOFFMANN), store.reservation(BERGER)
    assert h["unitResourceId"] == b["unitResourceId"] == TOP7
    assert h["departureDate"] == b["arrivalDate"] == "2026-11-28"
    assert store.stay_phase(h) == "departing_today" and store.stay_phase(b) == "arriving_today"
    assert h["guest"]["preferredLanguage"] == "de" and h["checkOutTime"] == "10:00"
    g = store.guest_summary(b)
    assert g["pets"] == 1 and g["eta"] == "09:00" and "Dog" in g["notes"]
    assert g["payment"] == "partially_paid" and g["unpaid_extras"] == ["Pet fee"] and g["open_amount"] == 40


def test_s06_cleaning_job_and_turnover(at):
    at(S06_NOW)
    job = store.departure_cleaning(HOFFMANN)
    assert job["jobId"] == 31961140 and job["scheduledTime"] == "11:00" and job["assignees"] == ["Dario Lukić"]
    assert store.cleaning_hours(TOP7) == 3.0
    t = store.turnover(TOP7, "2026-11-28")
    assert t["cleaning"]["partner"] == "Sauber & Co Wien"
    assert t["arriving"]["reservation_id"] == BERGER and t["arriving"]["check_in"] == "15:00"
    assert t["latest_check_out"] == "12:00"  # 15:00 check-in minus 3 h cleaning
    assert t["earliest_check_in"] == "14:00"


def test_s06_partner_update_moves_cleaning_after_10_20(at):
    at(S06_AFTER_PARTNER)
    t = store.turnover(TOP7, "2026-11-28")
    assert t["cleaning"]["start"] == "12:00" and t["cleaning"]["ready_by"] == "15:00"
    assert "Sauber" in t["cleaning"]["changed_by"]


def test_s06_smoke_detector_knowledge(at):
    at(S06_NOW)
    kn = store.knowledge_for_unit(TOP7, "Rauchmelder")  # German query finds the English entry
    assert kn and kn[0]["id"] == "kne-43feb2ed2cf0"
    body = kn[0]["body"]
    assert "Ei Electronics" in body and "10 year" in body and "twist" in body and "2016" in body
    assert kn[0]["author"] == "Katharina Gruber" and kn[0]["revised_at"] == "2026-01-15"
    eq = next(e for e in store.equipment(TOP7) if e["name"] == "Smoke detector")
    assert eq["status"] == "operational" and "both bedrooms" in eq["location"]


def test_s06_past_messages_are_known(at):
    at(S06_NOW)
    msgs = store.messages(HOFFMANN)
    times = [m["at"][11:16] for m in msgs if m["from"] == "guest"]
    assert "03:12" in times and "08:40" in times
    assert any("13 Uhr" in m["text"] for m in msgs)
    assert not secrets_in(msgs)  # the automatic check-in guide holds the door code


def test_s06_people(at):
    at(S06_NOW)  # Saturday
    c = store.responsible(TOP7, "cleaning")
    assert c["name"] == "Sauber & Co Wien" and c["cleaner"] == "Dario Lukić" and "de" in c["cleaner_languages"]
    f = store.responsible(TOP7, "field_ops")  # Stefan Huber is not reachable on weekends
    assert f["name"] == "Katharina Gruber"


# ------------------------------------------------------------------------------------------------------- S02

def test_s02_booking_and_codes(at):
    at("2026-11-28T10:00:00+01:00")
    r = store.reservation(OKAFOR)
    assert r["unitResourceId"] == STUDIO11 and r["guest"]["trip"]["estimatedArrivalTime"] == "23:30"
    assert r["guest"]["preferredLanguage"] == "en"
    codes = store.access_codes(OKAFOR)
    assert len(codes) == 3 and len({c["code"] for c in codes}) == 1 and {c["status"] for c in codes} == {"scheduled"}
    at(S02_NOW)
    assert {c["status"] for c in store.access_codes(OKAFOR)} == {"active"}


def test_s02_lock_goes_offline_over_the_day(at):
    at("2026-11-28T10:00:00+01:00")
    door = next(d for d in store.devices_for_unit(STUDIO11) if d["step"] == "Apartment door")
    assert door["provider"] == "vendor_b" and door["online"] and door["battery"] == 9 and door["battery_low"]
    at(S02_NOW)
    door = next(d for d in store.devices_for_unit(STUDIO11) if d["step"] == "Apartment door")
    assert door["status"] == "offline" and door["battery"] == 5 and not door["remote_unlock_possible"]
    gate = next(d for d in store.devices_for_unit(STUDIO11) if d["step"] == "Courtyard gate")
    assert gate["online"] and gate["last_seen"].startswith("2026-11-28T23:41")


def test_s02_backup_key_box_and_conflicting_codes(at):
    at(S02_NOW)
    b = store.backup_access(STUDIO11)
    assert b["available"] and "bike room" in b["location"] and b["storage"] == "Burg-Wächter KeySafe 20"
    # knowledge entry (Sophie, 02.10.2026) says 1937, the unit note says 2580 "(changed 10/2026?)"
    assert b["code_candidates"] == ["1937", "2580"] and b["sources_disagree"]
    assert b["sources"][0]["author"] == "Sophie Wendt" and b["sources"][1]["uncertain"]
    assert not secrets_in({k: v for k, v in b.items() if k != "code_candidates"})


def test_s02_people_at_night(at):
    at(S02_NOW)
    assert store.responsible(STUDIO11, "human")["name"] == "Marek Nowak"
    assert store.responsible(STUDIO11, "field_ops")["name"] == "Sophie Wendt"


# ------------------------------------------------------------------------------------------------------- S04

def test_s04_front_building_heating(at):
    at(S02_NOW)
    alerts = store.building_alerts(STUDIO11)
    assert any("Vorderhaus" in a and "08:00" in a and "Warmwasser" in a for a in alerts)
    assert any("Balcony 21" in a and "hot water" in a for a in alerts)  # neighbour flat complained today
    assert any("Vorderhaus" in a for a in store.building_alerts(BALCONY21))
    # the back building has its own boilers: the front building notice is not about Loft 31
    assert not any("Vorderhaus" in a for a in store.building_alerts(LOFT31))
    assert "HV Brandl" in store.unit_view(BALCONY21)["technical"]["heating"]
    assert store.responsible(STUDIO11, "building_management")["name"] == "Petra Brandl"


def test_emails_do_not_leak_to_the_wrong_flat(at):
    at(S06_NOW)
    assert store.emails_for_unit(TOP7) == []  # the noise email is about Top 12
    assert [e["subject"][:12] for e in store.emails_for_unit("unt-f7264edf7620")] == ["Lärmbeschwer"]


# --------------------------------------------------------------------------------------------- lookups

def test_find_by_phone_normalises_and_ranks(at):
    at(S06_NOW)
    r, _ = store.find_by_phone("+4917139200 81")
    assert r["resourceId"] == HOFFMANN
    # shared number: Berger arrives today, Lukas Wolf stayed earlier, Sophie Lange is cancelled
    r, cands = store.find_by_phone("+49 171 39200 65")
    assert r["resourceId"] == BERGER and "rsv-312894b86713" not in [c["resourceId"] for c in cands]
    r, _ = store.find_by_phone("+44 7700 900 032")  # Arjun Mehta (in house) beats Amelia Taylor (past)
    assert r["resourceId"] == "rsv-42e3c5922f83"
    assert store.find_by_phone("+1 555 0000")[0] is None


def test_caller_override_wins(at, monkeypatch):
    at(S02_NOW)
    monkeypatch.setitem(config.settings.caller_overrides, "+4915112345678", OKAFOR)
    assert store.find_by_phone("+49 151 1234 5678")[0]["resourceId"] == OKAFOR


def test_find_by_name_needs_a_detail(at):
    at(S06_NOW)
    hits = store.find_by_name("markus hoffmann", booking_ref="hm4kecx4wc")
    assert hits[0][0]["resourceId"] == HOFFMANN and hits[0][1] == "booking_ref"
    hits = store.find_by_name("Anna Zielinska", arrival_date="2026-11-26")  # accent folded
    assert hits[0][0]["resourceId"] == "rsv-3eeb36b503f1" and hits[0][1] == "arrival_date"
    hits = store.find_by_name("Okafor", apartment="studio 11")
    assert hits[0][1] == "apartment"
    assert store.find_by_name("Hoffmann")[0][1] is None


def test_knowledge_filters_internal_entries():
    ids = {k["id"] for u in store.data().units for k in store.knowledge_for_unit(u)}
    assert "kne-8cce5f74aeba" not in ids  # aiEligible false


def test_no_codes_in_llm_facing_text(at):
    at(S02_NOW)
    for uid in store.data().units:
        assert not secrets_in(store.knowledge_for_unit(uid)), uid
        assert not secrets_in(store.emails_for_unit(uid, since_days=365)), uid
        assert not secrets_in(store.building_alerts(uid)), uid
    for rid in store.data().conv_by_rsv:
        assert not secrets_in(store.messages(rid)), rid


def test_availability(at):
    at(S06_NOW)
    free = store.available_units("2026-11-28", "2026-12-01", 2, TOP7)
    assert TOP7 not in [f["unit_id"] for f in free]
    nights = store.free_nights("unt-a3bd2dc97b50", "2026-11-30", "2026-12-07")  # S07: Classic 3
    # S07: Arjun leaves 30.11, Laura Bianchi stays 02.12 to 06.12, so a full week is not possible
    assert nights == ["2026-11-30", "2026-12-01", "2026-12-06"]


# --------------------------------------------------------------------------------------------- overlay

def test_overlay_reads_through_and_never_writes_json(at):
    at(S06_NOW)
    path = config.DATA_DIR / "cleaning_and_repairs.json"
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    STATE.move_job(31961140, scheduledTime="12:00")
    STATE.change_reservation(HOFFMANN, checkOutTime="12:00")
    STATE.change_device("sml-26725a3d7df4", lockState="unlocked")
    assert store.departure_cleaning(HOFFMANN)["scheduledTime"] == "12:00"
    assert store.reservation(HOFFMANN)["checkOutTime"] == "12:00"
    assert store.device_state("sml-26725a3d7df4")["lockState"] == "unlocked"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert len(STATE.log) == 3
    from app.arbio import state
    state.reset()
    assert store.departure_cleaning(HOFFMANN)["scheduledTime"] == "11:00" and STATE.log == []


def test_phone_numbers_constant():
    assert store.find_by_phone(HOFFMANN_PHONE)[0] and store.find_by_phone(OKAFOR_PHONE)[0]
