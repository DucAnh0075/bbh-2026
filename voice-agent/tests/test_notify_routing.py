import asyncio
import dataclasses
from types import SimpleNamespace

import pytest

from app.cases import notify, store
from app.context import CallContext

DEMO_CLEANING = "+15550001111"
DEMO_FIELD = "+15550002222"
VERIFIED_CALLER = "+15550009999"
DATA_PACK_PHONE = "+49 171 39200 81"  # Markus Hoffmann in reservations.json


class FakeTwilio:
    def __init__(self):
        self.sms, self.calls = [], []
        self.messages = SimpleNamespace(create=self._sms)
        self.calls_api = SimpleNamespace(create=self._call)

    def _sms(self, **kw):
        self.sms.append(kw)
        return SimpleNamespace(sid="SM123")

    def _call(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(sid="CA123")


@pytest.fixture
def fake(monkeypatch):
    f = FakeTwilio()
    client = SimpleNamespace(messages=f.messages, calls=f.calls_api)
    monkeypatch.setattr(notify, "_twilio_client", lambda: client)
    return f


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    store.set_runtime_dir(tmp_path)
    notify.OUTBOUND_JOBS.clear()
    for role in ("CLEANING", "FIELD_OPS", "TECHNICIAN", "HUMAN", "NEXT_GUEST"):
        monkeypatch.setenv(f"DEMO_CONTACT_{role}", "")
    # ignore whatever a developer has in .env
    clean = dataclasses.replace(notify.settings, demo_contacts={}, outbound_mode="simulated", public_url="",
                                twilio_account_sid="", twilio_auth_token="", twilio_phone_number="")
    monkeypatch.setattr(notify, "settings", clean)
    monkeypatch.setenv("OUTBOUND_MODE", "simulated")
    yield


def _live(monkeypatch):
    monkeypatch.setenv("OUTBOUND_MODE", "live")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACtest")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "token")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+15550000000")
    monkeypatch.setenv("PUBLIC_URL", "https://demo.example")


def _case():
    ctx = CallContext(channel="text")
    return store.create_case(ctx, "smoke", "high", "s", "field_ops")["id"]


def test_shape_and_simulated_reply(fake):
    case_id = _case()
    res = asyncio.run(notify.place_call("cleaning", "Move cleaning",
                                        "Please start Top 7 at 12:00 instead of 11:00.", "Sauber & Co",
                                        case_id=case_id))
    assert set(res) == {"ok", "mode", "channel", "to_role", "to", "sid", "reply", "error"}
    assert res["mode"] == "simulated" and res["ok"]
    assert res["reply"] == "Sauber & Co: OK, we start at 12:00 instead of 11:00."
    action = store.get_case(case_id)["actions"][-1]
    assert action["kind"] == "call" and action["status"] == "confirmed" and action["result"] == res["reply"]
    assert not fake.calls and not fake.sms


def test_technician_never_promises_a_time():
    res = asyncio.run(notify.place_call("technician", "Boiler", "Boiler F.28 at 14:00?"))
    assert "cannot promise" in res["reply"]


def test_old_signatures_still_work():
    sms = asyncio.run(notify.send_sms("+15550009999", "Hi"))
    call = asyncio.run(notify.place_call("field_ops", "Battery", "Replace battery", "Jonas"))
    assert sms["channel"] == "sms" and sms["to_role"] == "guest"
    assert call["channel"] == "call" and call["reply"].startswith("Jonas:")


def test_live_role_without_demo_contact_falls_back(monkeypatch, fake):
    _live(monkeypatch)
    res = asyncio.run(notify.place_call("cleaning", "Move", "12:00 instead of 11:00", "Sauber & Co"))
    assert res["mode"] == "simulated" and res["to"] is None
    assert not fake.calls


def test_live_role_ignores_passed_number(monkeypatch, fake):
    _live(monkeypatch)
    monkeypatch.setenv("DEMO_CONTACT_FIELD_OPS", DEMO_FIELD)
    res = asyncio.run(notify.send_sms(DATA_PACK_PHONE, "Battery Lindenhof 11", to_role="field_ops"))
    assert res["mode"] == "live" and res["to"] == DEMO_FIELD
    assert fake.sms[0]["to"] == DEMO_FIELD


def test_live_guest_only_verified_caller(monkeypatch, fake):
    _live(monkeypatch)
    res = asyncio.run(notify.send_sms(VERIFIED_CALLER, "Key box instructions"))
    assert res["mode"] == "live" and res["sid"] == "SM123"
    assert fake.sms == [{"to": VERIFIED_CALLER, "from_": "+15550000000", "body": "Key box instructions"}]


def test_live_never_texts_data_pack_number(monkeypatch, fake):
    _live(monkeypatch)
    res = asyncio.run(notify.send_sms(DATA_PACK_PHONE, "Key box instructions", to_role="guest"))
    assert res["mode"] == "simulated"
    assert not fake.sms


def test_demo_contact_that_is_a_data_pack_number_is_blocked(monkeypatch, fake):
    _live(monkeypatch)
    monkeypatch.setenv("DEMO_CONTACT_CLEANING", DATA_PACK_PHONE)
    res = asyncio.run(notify.place_call("cleaning", "Move", "x"))
    assert res["mode"] == "simulated" and not fake.calls


def test_data_pack_numbers_found():
    numbers = notify.data_pack_numbers()
    assert "+491713920081" in numbers  # Markus Hoffmann
    assert "+2340007893990" in numbers  # Daniel Okafor


def test_owner_never_contacted(monkeypatch, fake):
    _live(monkeypatch)
    res = asyncio.run(notify.place_call("owner", "Repair", "x"))
    assert not res["ok"] and "never" in res["error"] and not fake.calls


def test_live_call_job_flow(monkeypatch, fake):
    _live(monkeypatch)
    monkeypatch.setenv("DEMO_CONTACT_CLEANING", DEMO_CLEANING)
    case_id = _case()
    res = asyncio.run(notify.place_call("cleaning", "Move cleaning", "12:00 instead of 11:00", "Sauber & Co",
                                        case_id=case_id, language="de"))
    assert res["mode"] == "live" and res["sid"] == "CA123" and res["to"] == DEMO_CLEANING
    sent = fake.calls[0]
    assert sent["to"] == DEMO_CLEANING and sent["from_"] == "+15550000000"
    token = sent["url"].split("token=")[1]
    assert sent["url"].startswith("https://demo.example/twilio/outbound-voice?token=")

    job = notify.get_outbound_job(token)
    assert job == {"token": token, "purpose": "Move cleaning", "script": "12:00 instead of 11:00",
                   "to_role": "cleaning", "person_name": "Sauber & Co", "language": "de", "case_id": case_id}
    assert store.get_case(case_id)["actions"][-1]["status"] == "planned"

    done = notify.complete_outbound_job(token, "agent: ... / person: Dario starts at 12:00.",
                                        "confirmed: Dario starts at 12:00")
    assert done["status"] == "confirmed" and done["transcript"].endswith("12:00.")
    actions = store.get_case(case_id)["actions"]
    assert len(actions) == 1 and actions[0]["status"] == "confirmed" and "12:00" in actions[0]["result"]
    assert notify.get_outbound_job("nope") is None
    assert notify.complete_outbound_job("nope", "", "failed") is None


def test_live_call_without_public_url_falls_back(monkeypatch, fake):
    _live(monkeypatch)
    monkeypatch.setenv("PUBLIC_URL", "")
    monkeypatch.setenv("DEMO_CONTACT_CLEANING", DEMO_CLEANING)
    res = asyncio.run(notify.place_call("cleaning", "Move", "x"))
    assert res["mode"] == "simulated" and not fake.calls


def test_twilio_error_is_returned_not_raised(monkeypatch):
    _live(monkeypatch)

    def boom(**kw):
        raise RuntimeError("unverified number")

    monkeypatch.setattr(notify, "_twilio_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=boom)))
    res = asyncio.run(notify.send_sms(VERIFIED_CALLER, "hi"))
    assert not res["ok"] and "unverified" in res["error"]


def test_parse_outcome():
    assert notify.parse_outcome("confirmed: moved to 12:00") == ("confirmed", "moved to 12:00")
    assert notify.parse_outcome("confirmed") == ("confirmed", "confirmed")
    assert notify.parse_outcome("declined: no staff") == ("failed", "declined: no staff")
    assert notify.parse_outcome("no_confirmation") == ("failed", "no confirmation")
    assert notify.parse_outcome("")[0] == "failed"  # no answer is not a yes


def test_live_call_declined_marks_action_failed(monkeypatch, fake):
    _live(monkeypatch)
    monkeypatch.setenv("DEMO_CONTACT_TECHNICIAN", "+15550003333")
    case_id = _case()
    asyncio.run(notify.place_call("technician", "Boiler", "F.28", case_id=case_id))
    token = fake.calls[0]["url"].split("token=")[1]
    notify.complete_outbound_job(token, "", "no_confirmation")
    action = store.get_case(case_id)["actions"][0]
    assert action["status"] == "failed" and action["result"] == "no confirmation"


def test_live_call_twilio_error_marks_planned_action_failed(monkeypatch):
    _live(monkeypatch)
    monkeypatch.setenv("DEMO_CONTACT_CLEANING", DEMO_CLEANING)

    def boom(**kw):
        raise RuntimeError("trial account")

    monkeypatch.setattr(notify, "_twilio_client", lambda: SimpleNamespace(calls=SimpleNamespace(create=boom)))
    case_id = _case()
    res = asyncio.run(notify.place_call("cleaning", "Move", "x", case_id=case_id))
    assert not res["ok"] and not notify.OUTBOUND_JOBS
    assert store.get_case(case_id)["actions"][0]["status"] == "failed"
