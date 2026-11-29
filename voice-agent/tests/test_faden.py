"""The unknown caller: asked for the apartment, and phone + chat are one conversation."""

import pytest

from app import faden
from app.brain import prompt, tools
from app.context import CallContext


@pytest.fixture(autouse=True)
def _fresh():
    faden.neu()
    yield
    faden.neu()


def test_unknown_caller_is_asked_for_the_name():
    text = prompt.build_system_prompt(CallContext(channel="browser", language="en"))
    assert "not identified yet" in text and "full name" in text


@pytest.mark.asyncio
async def test_demo_caller_is_found_by_name_alone():
    from app import server

    ctx = server.browser_context(server.DEMO_ANRUFER)
    assert ctx.reservation_id is None and ctx.caller_number is None and ctx.language == "en"
    assert prompt.greeting(ctx) == "Good morning, this is Nam from Arbio. How can I help?"
    out = await tools.dispatch("identify_caller", {"name": "Jensen Huang"}, ctx)
    assert out["found"] and ctx.guest_name == "Jensen Huang" and not ctx.verified
    assert ctx.reservation_id == server.DEMO_ANRUFER
    text = prompt.build_system_prompt(ctx)
    assert "Spreeufer Apartment 4" in text


@pytest.mark.asyncio
async def test_identify_by_apartment_alone():
    ctx = CallContext(channel="browser", language="de")
    out = await tools.dispatch("identify_caller", {"apartment": "Kanalblick Loft"}, ctx)
    assert out["found"] and ctx.guest_name == "Tobias Keller" and not ctx.verified
    nothing = await tools.dispatch("identify_caller", {"apartment": "Schloss Neuschwanstein"},
                                   CallContext(channel="browser"))
    assert not nothing["found"]


def test_chat_after_call_continues_the_conversation():
    call = faden.aufnehmen(CallContext(channel="browser", language="de"))
    assert call.earlier == []
    call.reservation_id, call.unit_id, call.guest_name = "rsv-844fbcc19919", "unt-01c572fed84c", "Tobias Keller"
    call.add_line("guest", "Die Heizung ist kaputt.")
    call.add_line("tool", "create_job {...}")
    call.add_line("agent", "Ein Techniker kommt bis zwölf Uhr.")

    chat = faden.aufnehmen(CallContext(channel="text"))
    assert (chat.reservation_id, chat.guest_name, chat.language) == ("rsv-844fbcc19919", "Tobias Keller", "de")
    assert chat.earlier == ["Guest: Die Heizung ist kaputt.", "You: Ein Techniker kommt bis zwölf Uhr."]
    text = prompt.build_system_prompt(chat)
    assert "EARLIER IN THIS SAME CONVERSATION" in text and "Die Heizung ist kaputt." in text

    faden.neu()  # "Neuen Fall starten": the next caller is a stranger again
    fresh = faden.aufnehmen(CallContext(channel="browser"))
    assert fresh.reservation_id is None and fresh.earlier == []




@pytest.mark.asyncio
async def test_cancel_stay_switches_the_repair_to_storno(tmp_path):
    """Jensen reports no hot water, then leaves: the pipeline shortens the stay, refunds and drops the urgent job."""
    from app import bruecke, server
    from app.cases import store as cases_store

    old_runtime = cases_store._RUNTIME
    cases_store.set_runtime_dir(tmp_path)  # never touch the live server's runtime/events.jsonl
    try:
        await _cancel_stay_flow(bruecke, server)
    finally:
        cases_store.set_runtime_dir(old_runtime)


async def _cancel_stay_flow(bruecke, server):
    if bruecke.echt() is None:
        pytest.skip("pipeline backend not available")
    e = bruecke.echt()
    e.zuruecksetzen({"vorlauf": False})
    ctx = server.browser_context(server.DEMO_ANRUFER)
    await tools.dispatch("identify_caller", {"name": "Jensen Huang"}, ctx)
    await tools.dispatch("create_job", {"kind": "repair", "title": "No hot water", "priority": "urgent",
                                        "details": "No hot water in the apartment"}, ctx)
    out = await tools.dispatch("cancel_stay", {"reason": "no hot water"}, ctx)
    assert out["ok"] and out.get("cancelled")
    vids = e.vorgaenge_fuer_gast(ctx.reservation_id, ctx.unit_id)
    defekt = [e.vorgang(v) for v in vids if e.vorgang(v)["fallart"] == "defekt"]
    assert defekt and defekt[0]["weg"]["aktuell"] == "storno_angebot"
    assert out.get("refund_eur") and out.get("refunded_nights")


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {"name": "Jensen Wang"},             # speech recognition hears "Wang" for "Huang"
    {"name": "Jenson Huang"},
    {"name": "Jensen"},
    {"apartment": "Sperrufer 4"},        # misheard apartment
    {"name": "Jensen Wang", "apartment": "Sperrufer 4"},
])
async def test_similar_name_or_apartment_finds_jensen(args):
    from app import server

    ctx = server.browser_context(server.DEMO_ANRUFER)
    out = await tools.dispatch("identify_caller", args, ctx)
    assert out["found"] and ctx.guest_name == "Jensen Huang" and not ctx.verified
    if args.get("name") == "Jensen Wang":  # only a fuzzy hit asks Nam to confirm the real name
        assert "Jensen Huang" in out["confirm"]


@pytest.mark.asyncio
async def test_unrelated_name_is_not_matched():
    out = await tools.dispatch("identify_caller", {"name": "Maximilian Oberhuber"}, CallContext(channel="browser"))
    assert not out["found"]


@pytest.mark.asyncio
async def test_demo_caller_is_found_whatever_was_heard():
    """The web phone calls as Jensen: even a badly misheard name ends with his stay (never with nothing)."""
    from app import server

    ctx = server.browser_context(server.DEMO_ANRUFER)
    out = await tools.dispatch("identify_caller", {"name": "Chen Sun Hwang"}, ctx)
    assert out["found"] and ctx.guest_name == "Jensen Huang" and not ctx.verified


@pytest.mark.asyncio
async def test_cancel_stay_says_only_what_really_happened(tmp_path):
    """TV (repair later) then leaving: no urgent visit existed, and the refund is requested, not paid yet."""
    from app import bruecke, server
    from app.cases import store as cases_store

    if bruecke.echt() is None:
        pytest.skip("pipeline backend not available")
    old_runtime = cases_store._RUNTIME
    cases_store.set_runtime_dir(tmp_path)
    try:
        bruecke.echt().zuruecksetzen({"vorlauf": False})
        ctx = server.browser_context(server.DEMO_ANRUFER)
        await tools.dispatch("identify_caller", {"name": "Jensen Huang"}, ctx)
        await tools.dispatch("create_job", {"kind": "repair", "title": "TV broken", "priority": "medium",
                                            "details": "The TV does not turn on"}, ctx)
        out = await tools.dispatch("cancel_stay", {"reason": "TV broken"}, ctx)
    finally:
        cases_store.set_runtime_dir(old_runtime)
    assert out["ok"] and out.get("refund_eur")
    assert "urgent_technician" not in out
    say = out["say_to_guest"]
    assert "requested" in say and "refunded" not in say and "urgent" not in say


async def _jensen_in_frischer_pipeline(tmp_path):
    from app import bruecke, server
    from app.cases import store as cases_store

    if bruecke.echt() is None:
        pytest.skip("pipeline backend not available")
    cases_store.set_runtime_dir(tmp_path)
    bruecke.echt().zuruecksetzen({"vorlauf": False})
    ctx = server.browser_context(server.DEMO_ANRUFER)
    await tools.dispatch("identify_caller", {"name": "Jensen Huang"}, ctx)
    return bruecke.echt(), ctx


@pytest.mark.asyncio
async def test_broken_tv_comes_from_stock_without_buying(tmp_path):
    from app.cases import store as cases_store

    old = cases_store._RUNTIME
    try:
        e, ctx = await _jensen_in_frischer_pipeline(tmp_path)
        await tools.dispatch("create_job", {"kind": "repair", "title": "TV broken", "priority": "medium",
                                            "details": "The TV does not turn on, please fix it fast"}, ctx)
        v = [e.vorgang(x) for x in e.vorgaenge_fuer_gast(ctx.reservation_id, ctx.unit_id)][0]
    finally:
        cases_store.set_runtime_dir(old)
    ids = [t["id"] for t in v["tickets"]] + [k["id"] for t in v["tickets"] for k in (t.get("kinder") or [])]
    assert any("/lager/entnahme/Fernseher" in i for i in ids), ids
    assert not any("/finanzen/" in i or "/kauf" in i for i in ids), ids
    assert v["lager_widget"] and v["lager_widget"]["teil"] == "Fernseher"


@pytest.mark.asyncio
async def test_building_heating_asks_the_other_apartments(tmp_path):
    from app.cases import store as cases_store

    old = cases_store._RUNTIME
    try:
        e, ctx = await _jensen_in_frischer_pipeline(tmp_path)
        await tools.dispatch("handle_emergency", {"trade": "heating", "building_wide": True,
                                                  "what": "Heating is off, also for the other apartments"}, ctx)
        alle = [e.vorgang(x["id"]) for x in e.liste()] if hasattr(e, "liste") else None
        haus = [e.vorgang(x) for x in range(1, 10) if _gibt(e, x) and e.vorgang(x)["fallart"] == "gebaeude"]
    finally:
        cases_store.set_runtime_dir(old)
    assert haus, alle
    ids = [t["id"] for t in haus[0]["tickets"]]
    nachbarn = [i for i in ids if "proaktiv" in i]
    assert len(nachbarn) >= 2, ids  # Felix Brandt (Apt 2) and Emily Carter (Apt 6) are asked


def _gibt(e, vid):
    try:
        e.vorgang(vid)
        return True
    except Exception:
        return False
