"""Property call: after matching, the scheduler rings a Qualified lead, presents up to three matched homes, the
lead picks one and a visit time, and it is booked by voice. Retries 3x (2 days apart), then the slot link.
No network: Twilio is a fake, and the conversation is driven turn by turn."""
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.property_call import plan
from app.services.deal.service import select_unit
from app.services.property_call import service as pcs
from app.services.scheduler import service as scheduler
from app.services.visit_agent.slots import IST
from app.services.voice import outbound
from app.services.voice.security import compute_twilio_signature

UTC = timezone.utc
NOON = datetime(2026, 10, 8, 6, 30, tzinfo=UTC)          # 12:00 IST, a Thursday
LATE = datetime(2026, 10, 8, 18, 0, tzinfo=UTC)          # 23:30 IST
TOKEN = "test-auth-token"


# ================================================================== pure: wording and understanding

@pytest.mark.parametrize("price, spoken", [
    (8500000, "85 lakh"), (8850000, "88.5 lakh"), (12000000, "1.2 crore"), (25000000, "2.5 crore"), (90000, "90,000 rupees"),
])
def test_prices_are_spoken_the_indian_way(price, spoken):
    assert plan.spoken_price(price) == spoken


OFFERS = [
    plan.Offer("u1", "Skyline Residency", "Thane", "2BHK", 8500000, "A-101", 650),
    plan.Offer("u2", "Palm Meadows", "Vashi", "3BHK", 12000000, "B-201", 950),
    plan.Offer("u3", "Sea Breeze", "Kharghar", "1BHK", 5500000, "C-301", 420),
]


def test_the_pitch_lists_every_option_with_a_spoken_price_and_asks_which():
    text = plan.options_text(OFFERS)
    assert "I have 3 options" in text and "Option one is a 2BHK at Skyline Residency in Thane" in text
    assert "85 lakh" in text and "1.2 crore" in text and text.endswith("Which one would you like to go ahead with?")
    assert "one home looks like a strong fit" in plan.options_text(OFFERS[:1]).lower()


@pytest.mark.parametrize("said, index", [
    ("the first one", 0), ("second", 1), ("I like the third", 2), ("option two", 1), ("number 3", 2), ("two", 1), ("the last one", 2),
    ("A-101 please", 0), ("b 201", 1), ("the Palm Meadows one", 1), ("the 1BHK", 2), ("sea breeze", 2),
])
def test_the_lead_can_pick_by_position_unit_project_or_size(said, index):
    assert plan.parse_choice(said, OFFERS) == index


@pytest.mark.parametrize("said", ["hmm", "I am not sure", "one crore budget is fine", "what about parking", ""])
def test_an_unclear_answer_picks_nothing(said):
    assert plan.parse_choice(said, OFFERS) is None


def test_two_homes_in_the_same_project_cannot_be_picked_by_project_alone():
    same = [plan.Offer("a", "Skyline", "Thane", "2BHK", 1, "A-1"), plan.Offer("b", "Skyline", "Thane", "2BHK", 2, "A-2")]
    assert plan.parse_choice("the Skyline one", same) is None and plan.parse_choice("A-2", same) == 1


def _slots():
    base = datetime(2026, 10, 12, tzinfo=IST)   # Monday
    return [base.replace(day=12, hour=11).astimezone(UTC), base.replace(day=14, hour=16).astimezone(UTC), base.replace(day=15, hour=10).astimezone(UTC)]


@pytest.mark.parametrize("said, index", [
    ("the first", 0), ("second one", 1), ("the last", 2), ("Wednesday", 1), ("Monday at 11", 0), ("4 pm", 1),
    ("Thursday morning", 2), ("whichever is earliest", 0), ("option three", 2),
])
def test_the_lead_can_pick_a_time_by_position_day_or_hour(said, index):
    assert plan.parse_slot_choice(said, _slots()) == index


@pytest.mark.parametrize("said", ["maybe", "Friday", "9 pm", "next month"])
def test_an_unclear_or_unoffered_time_picks_nothing(said):
    assert plan.parse_slot_choice(said, _slots()) is None


def test_yes_no_stop_human_and_friends():
    assert plan.is_yes("yes please") and plan.is_yes("sounds good") and not plan.is_yes("no") and not plan.is_yes("yes but change it")
    assert plan.is_no("no") and plan.is_no("not now") and not plan.is_no("yes")
    assert plan.wants_stop("please stop calling me") and plan.wants_stop("don't call again") and not plan.wants_stop("call me tomorrow")
    assert plan.wants_human("let me talk to a human") and plan.wants_human("I want a real person")
    assert plan.not_interested("I'm not interested") and plan.is_busy("I'm busy, call later") and plan.wants_repeat("can you repeat that")
    assert plan.none_fit("none of these work for me")


def test_the_disclosure_says_it_is_an_ai_and_that_the_call_is_recorded():
    text = plan.disclosure_text("Rohan")
    assert text.startswith("Hello Rohan!") and "AI assistant" in text and "recorded" in text


# ================================================================== the scheduler: when to ring

@pytest.fixture
async def client(monkeypatch):
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    monkeypatch.setattr(mongo, "get_db", lambda: test_db)
    for name, value in {
        "estate360_telephony_account_sid": "ACtest", "estate360_telephony_auth_token": TOKEN,
        "estate360_twilio_from_number": "+15550001111", "estate360_public_url": "https://voice.example.com/",
        "estate360_call_again_cooldown_seconds": 0, "estate360_property_call_enabled": True,
        "estate360_live_call_pilot": False, "estate360_app_env": "dev",
    }.items():
        monkeypatch.setattr(settings, name, value)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


@pytest.fixture
def twilio(monkeypatch):
    calls: list[dict] = []

    async def fake(data):
        calls.append(data)
        return {"sid": f"CAprop{len(calls)}"}

    monkeypatch.setattr(outbound, "_twilio_create_call", fake)
    return calls


_n = [0]


async def _qualified(client, *, units=3, consent=("call", "whatsapp")) -> tuple[str, list[str]]:
    """A Qualified lead whose open deal has `units` matched homes."""
    _n[0] += 1
    p = await client.post("/api/v1/property-projects", json={"name": f"Sky Gardens {_n[0]}", "location": "Thane", "rera_registration_number": f"R{_n[0]}"})
    unit_ids = []
    for i in range(units):
        u = await client.post("/api/v1/property-units", json={
            "project_id": p.json()["id"], "tower": "A", "floor": 3 + i, "unit_number": f"30{i + 1}",
            "configuration": "2BHK", "carpet_area": 700, "base_price": 7500000 + i * 100000,
        })
        unit_ids.append(u.json()["id"])
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": f"98765{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"}
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    # The old simulated qualification agent dials a real call whenever a public URL is set — keep it quiet here.
    public, settings.estate360_public_url = settings.estate360_public_url, ""
    try:
        for _ in range(3):
            await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    finally:
        settings.estate360_public_url = public
    return lead_id, unit_ids


async def _tick(db, now):
    return await scheduler.run_tick(db, None, source="manual", ignore_switch=True, now=now)


async def _req(db, lead_id):
    return await db.property_calls.find_one({"lead_id": ObjectId(lead_id)})


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def test_a_qualified_lead_with_matched_homes_is_rung_and_no_slot_link_is_sent(client, db, twilio):
    lead_id, _ = await _qualified(client)
    assert (await _stage(client, lead_id)) == "Qualified"
    summary = await _tick(db, NOON)
    assert summary.actions == {"property_call_placed": 1}
    (sent,) = twilio
    assert sent["Url"] == f"https://voice.example.com/api/v1/voice/twiml?lead_id={lead_id}&purpose=property_call"
    assert sent["StatusCallback"].endswith(f"/voice/status?lead_id={lead_id}&purpose=property_call")
    req = await _req(db, lead_id)
    assert req["status"] == "calling" and req["attempts"] == 1 and req["call_sid"] == "CAprop1"
    assert await db.visit_invitations.count_documents({}) == 0 and (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json() == []


async def test_it_does_not_ring_again_while_it_waits_then_retries_after_four_hours(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await _tick(db, NOON)
    again = await _tick(db, NOON + timedelta(hours=3))
    assert again.actions == {} and len(twilio) == 1                      # waiting: and no slot link either
    assert await db.visit_invitations.count_documents({}) == 0
    retry = await _tick(db, NOON + timedelta(hours=4, minutes=1))
    assert retry.actions == {"property_call_placed": 1} and len(twilio) == 2
    assert (await _req(db, lead_id))["attempts"] == 2


async def test_after_three_calls_without_a_booking_it_falls_back_to_the_slot_link(client, db, twilio):
    lead_id, _ = await _qualified(client)
    for k in range(3):
        await _tick(db, NOON + timedelta(days=2 * k, minutes=k))
    assert len(twilio) == 3 and (await _req(db, lead_id))["attempts"] == 3
    # The third call's outcome is not known yet: still waiting, not giving up
    assert (await _tick(db, NOON + timedelta(days=4, minutes=10))).actions == {}
    await pcs.record_call_status(db, lead_id, "CAprop3", "no-answer")
    gave_up = await _tick(db, NOON + timedelta(days=4, minutes=11))
    assert gave_up.actions == {"property_call_fallback": 1} and (await _req(db, lead_id))["status"] == "fallback"
    link = await _tick(db, NOON + timedelta(days=4, minutes=12))
    assert link.actions == {"visit_invited": 1} and len(twilio) == 3      # now the existing slot link goes out


async def test_property_calls_are_off_by_default(client, db, twilio, monkeypatch):
    monkeypatch.setattr(settings, "estate360_property_call_enabled", False)
    await _qualified(client)
    assert (await _tick(db, NOON)).actions == {"visit_invited": 1} and twilio == []


async def test_without_phone_setup_the_slot_link_goes_out_as_before(client, db, twilio, monkeypatch):
    monkeypatch.setattr(settings, "estate360_telephony_account_sid", "")
    lead_id, _ = await _qualified(client)
    assert (await _tick(db, NOON)).actions == {"visit_invited": 1}
    assert await _req(db, lead_id) is None


async def test_a_lead_who_did_not_agree_to_calls_gets_the_link_instead(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": False})
    assert (await _tick(db, NOON)).actions == {"visit_invited": 1} and twilio == []


async def test_a_number_on_the_dnc_list_is_never_dialled(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"phone": "+919999900001"}})
    assert (await _tick(db, NOON)).actions == {"visit_invited": 1} and twilio == []


async def test_with_a_live_pilot_only_allow_listed_numbers_are_dialled(client, db, twilio, monkeypatch):
    monkeypatch.setattr(settings, "estate360_live_call_pilot", True)
    monkeypatch.setattr(settings, "estate360_pilot_allowed_numbers", "+919000000000")
    lead_id, _ = await _qualified(client)
    assert (await _tick(db, NOON)).actions == {"visit_invited": 1} and twilio == []
    lead2, _ = await _qualified(client)
    phone = (await db.leads.find_one({"_id": ObjectId(lead2)}))["phone"]
    monkeypatch.setattr(settings, "estate360_pilot_allowed_numbers", phone)
    await db.visit_invitations.update_many({}, {"$set": {"status": "closed"}})
    assert (await _tick(db, NOON + timedelta(minutes=1))).actions.get("property_call_placed") == 1 and len(twilio) == 1


async def test_outside_calling_hours_it_waits_instead_of_sending_the_link(client, db, twilio):
    lead_id, _ = await _qualified(client)
    assert (await _tick(db, LATE)).actions == {} and twilio == []
    assert await db.visit_invitations.count_documents({}) == 0 and await _req(db, lead_id) is None
    assert (await _tick(db, NOON + timedelta(days=1))).actions == {"property_call_placed": 1}


async def test_it_waits_while_a_person_has_been_asked(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await _tick(db, NOON)
    await db.escalations.insert_one({"lead_id": ObjectId(lead_id), "status": "open", "type": "call_human_requested", "dedupe_key": "x"})
    assert (await _tick(db, NOON + timedelta(days=3))).actions == {} and len(twilio) == 1


async def test_a_call_that_could_not_be_placed_is_not_counted_when_it_was_only_blocked(client, db, twilio, monkeypatch):
    async def blocked(*a, **k):
        raise outbound.CallBlockedError("not now")
    monkeypatch.setattr(outbound, "place_ai_call", blocked)
    lead_id, _ = await _qualified(client)
    assert (await _tick(db, NOON)).actions == {}
    assert await _req(db, lead_id) is None


async def test_the_matching_still_comes_first(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await db.deals.update_many({}, {"$set": {"units_of_interest": []}})
    summary = await _tick(db, NOON)
    assert "property_call_placed" not in summary.actions and twilio == []


# ================================================================== while the call is on

async def _shortlist(db, lead_id) -> list[str]:
    """The deal's matched homes in the matcher's order (best fit first) — the order the call presents them."""
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    return [str(u) for u in deal["units_of_interest"]]


async def _session(client, db, *, units=3):
    lead_id, _ = await _qualified(client, units=units)
    await _tick(db, NOON)                                   # places the call, so the voice agent will accept it
    session = await pcs.build_session(db, lead_id)
    assert session is not None
    return lead_id, await _shortlist(db, lead_id), session


async def _say(session, text):
    """One turn: returns (spoken text, events)."""
    class Req:
        user_utterance = text
        session_id = "s1"

    events = [e async for e in session.run(Req())]
    spoken = "".join(e.text for e in events if e.event_type == AgentRuntimeEventType.TEXT_DELTA)
    return spoken, events


async def test_the_call_presents_the_matched_homes_with_prices_from_the_database(client, db, twilio):
    lead_id, unit_ids, session = await _session(client, db)
    assert [o.unit_id for o in session.offers] == unit_ids
    pitch = await session.opening()
    assert "I have 3 options" in pitch and "75 lakh" in pitch and "76 lakh" in pitch and "77 lakh" in pitch
    assert session.disclosure().startswith("Hello Asha!") and "AI assistant" in session.disclosure()


async def test_at_most_three_homes_are_presented_and_taken_ones_are_left_out(client, db, twilio):
    lead_id, unit_ids = await _qualified(client, units=5)
    await db.deals.update_one({"lead_id": ObjectId(lead_id)}, {"$set": {"units_of_interest": unit_ids}})   # a long shortlist
    ranked = await _shortlist(db, lead_id)
    assert len(ranked) == 5
    await db.property_units.update_one({"_id": ObjectId(ranked[0])}, {"$set": {"availability_status": "Booked"}})
    await _tick(db, NOON)
    session = await pcs.build_session(db, lead_id)
    assert [o.unit_id for o in session.offers] == ranked[1:4]


async def test_no_conversation_exists_for_a_call_we_did_not_place(client, db, twilio):
    lead_id, _ = await _qualified(client)
    assert await pcs.build_session(db, lead_id) is None


@pytest.fixture
def visit_slots(monkeypatch):
    """Control which visit times are free during a call. By default: the time 'Saturday at 11' means, and the hour after."""
    from app.services.voice.vocabulary import parse_visit_preference, resolve_visit_preference

    now = datetime.now(timezone.utc)
    wanted = resolve_visit_preference(parse_visit_preference("Saturday at 11", now), now)
    state = {"wanted": wanted, "free": [wanted, wanted + timedelta(hours=1)]}

    async def fake_free_slots(db, when, **kwargs):
        return list(state["free"])

    monkeypatch.setattr("app.services.property_call.session.free_slots", fake_free_slots)
    return state


async def _with_email(client, db, lead_id):
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "email", "granted": True})
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"email": "asha@example.com"}})


async def _selected_mail(db, lead_id):
    return await db.outbox.find_one({"lead_id": ObjectId(lead_id), "related.purpose": "property_selected"})


async def test_the_full_call_confirms_the_home_then_the_visit_time_and_only_then_sends_the_email(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await _with_email(client, db, lead_id)
    await session.opening()

    spoken, _ = await _say(session, "the second one")
    assert spoken.startswith("Just to confirm") and session.step == "confirm"
    assert not (await db.deals.find_one({"lead_id": ObjectId(lead_id)})).get("confirmed_unit_id")      # read back first

    spoken, _ = await _say(session, "yes please")
    assert "When would you like to visit it?" in spoken and session.step == "when"
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert str(deal["confirmed_unit_id"]) == unit_ids[1] and deal["confirmed_unit_source"] == "call"   # the home is saved at once
    assert await _selected_mail(db, lead_id) is None, "the email waits for the end of the conversation"

    spoken, _ = await _say(session, "Saturday at eleven")
    assert "Shall I note that for your visit?" in spoken and session.step == "when_confirm"

    spoken, events = await _say(session, "yes")
    assert "I've noted" in spoken and "visit on" in spoken and "quotation" in spoken and session.step == "done"
    final = [e for e in events if e.event_type == AgentRuntimeEventType.FINAL][0]
    assert final.payload["type"] == "PROPERTY_SELECTED" and final.payload["unit_id"] == unit_ids[1] and final.payload["preferred_visit"]

    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert deal["preferred_visit_at"].replace(tzinfo=timezone.utc) == visit_slots["wanted"] and deal["preferred_visit_source"] == "call"
    mail = await _selected_mail(db, lead_id)
    assert mail and "Visit you asked for" in mail["body"] and deal["preferred_visit_text"] in mail["body"]
    # The call settles the home and the wish. It never books the visit: that follows the estimate quotation.
    assert await db.visit_invitations.count_documents({}) == 0 and await db.site_visits.count_documents({}) == 0
    assert await _stage(client, lead_id) == "Qualified"
    summary = await session.close()
    assert summary["result"] == "selected" and summary["selected_unit_id"] == unit_ids[1] and summary["preferred_visit"]
    await pcs.record_call_end(db, lead_id, summary)
    assert (await _req(db, lead_id))["status"] == "done"


async def test_the_selected_home_email_is_sent_once_even_if_the_call_is_closed_afterwards(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await _with_email(client, db, lead_id)
    await session.opening()
    for said in ("first", "yes", "Saturday at 11", "yes"):
        await _say(session, said)
    await session.close()
    assert await db.outbox.count_documents({"lead_id": ObjectId(lead_id), "related.purpose": "property_selected"}) == 1


async def test_a_lead_who_already_chose_in_the_email_confirms_it_and_is_then_asked_for_a_time(client, db, twilio, visit_slots):
    lead_id, unit_ids = await _qualified(client)
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), unit_ids[2], actor="Buyer via property email")
    await db.property_calls.insert_one({"lead_id": ObjectId(lead_id), "deal_id": deal["_id"], "status": "calling", "attempts": 1,
                                        "last_call_at": NOON, "created_at": NOON, "updated_at": NOON})
    session = await pcs.build_session(db, lead_id)
    assert session.step == "confirm" and session.offers[session.pending_index].unit_id == unit_ids[2]
    assert (await session.opening()).startswith("I can see you chose")
    spoken, _ = await _say(session, "yes")
    assert "When would you like to visit it?" in spoken
    spoken, _ = await _say(session, "Saturday at 11"); spoken, _ = await _say(session, "yes")
    assert session.result == "selected" and session.step == "done"
    kept = await db.deals.find_one({"_id": deal["_id"]})
    assert kept["confirmed_unit_source"] == "email"          # the first record of how it was chosen is kept
    assert kept["preferred_visit_text"]


async def test_a_day_without_a_time_is_followed_up_with_what_time(client, db, twilio, visit_slots):
    lead_id, _, session = await _session(client, db)
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    spoken, _ = await _say(session, "Saturday")
    assert "What time suits you" in spoken and session.step == "when_time"
    spoken, _ = await _say(session, "in the morning")
    assert "Shall I note that" in spoken and session.step == "when_confirm"
    await _say(session, "yes")
    assert (await db.deals.find_one({"lead_id": ObjectId(lead_id)}))["preferred_visit_text"]


async def test_a_time_that_is_taken_gets_the_nearest_free_one_offered(client, db, twilio, visit_slots):
    lead_id, _, session = await _session(client, db)
    visit_slots["free"] = [visit_slots["wanted"] + timedelta(hours=6)]          # only the late afternoon is free
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    spoken, _ = await _say(session, "Saturday at 11")
    assert "That time isn't free" in spoken and "nearest I have" in spoken and session.step == "when_confirm"
    await _say(session, "yes")
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert deal["preferred_visit_at"].replace(tzinfo=timezone.utc) == visit_slots["wanted"] + timedelta(hours=6)


async def test_three_noes_to_proposed_times_end_it_politely_with_the_home_still_saved(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    for _ in range(2):
        await _say(session, "Saturday at 11")
        spoken, _ = await _say(session, "no")
        assert "Which day and time would suit you instead?" in spoken
    await _say(session, "Saturday at 11")
    spoken, _ = await _say(session, "no")
    assert "send you visit times to choose from" in spoken and session.step == "done"
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert str(deal["confirmed_unit_id"]) == unit_ids[0] and not deal.get("preferred_visit_at")


async def test_a_visit_time_nobody_can_understand_is_given_up_on_after_five_tries(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    spoken, _ = await _say(session, "hmm")
    assert "Which day and time suits you?" in spoken and session.step == "when"
    for said in ("umm", "what", "huh"):
        await _say(session, said)
    spoken, _ = await _say(session, "eh")
    assert "send you visit times to choose from" in spoken and session.step == "done"
    assert session.result == "selected" and not (await db.deals.find_one({"lead_id": ObjectId(lead_id)})).get("preferred_visit_at")


async def test_no_preference_means_they_are_sent_times_to_choose_from(client, db, twilio, visit_slots):
    lead_id, _, session = await _session(client, db)
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    spoken, _ = await _say(session, "any time works, you decide")
    assert "send you visit times to choose from" in spoken and session.step == "done" and session.result == "selected"
    assert not (await db.deals.find_one({"lead_id": ObjectId(lead_id)})).get("preferred_visit_at")


async def test_hanging_up_after_choosing_the_home_keeps_it_and_still_sends_its_email(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await _with_email(client, db, lead_id)
    await session.opening(); await _say(session, "the first one"); await _say(session, "yes")    # then they hang up
    summary = await session.close()
    assert summary["result"] == "selected" and summary["selected_unit_id"] == unit_ids[0] and summary["preferred_visit"] is None
    mail = await _selected_mail(db, lead_id)
    assert mail and "Visit you asked for" not in mail["body"]
    await pcs.record_call_end(db, lead_id, summary)
    assert (await _req(db, lead_id))["status"] == "done"


async def test_being_busy_after_choosing_keeps_the_home(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    spoken, _ = await _say(session, "I'm busy right now")
    assert "noted your home" in spoken and session.result == "selected"


async def test_hanging_up_before_choosing_sends_no_email_and_saves_nothing(client, db, twilio, visit_slots):
    lead_id, _, session = await _session(client, db)
    await _with_email(client, db, lead_id)
    await session.opening()
    summary = await session.close()
    assert summary["result"] == "hung_up" and summary["selected_unit_id"] is None
    assert await _selected_mail(db, lead_id) is None


async def test_the_estimate_waits_while_the_call_is_still_going_then_is_drafted(client, db, twilio):
    """The selected-home email goes out when the call ends, and the estimate must never get there first."""
    lead_id, unit_ids = await _qualified(client)
    await _tick(db, NOON)                                                      # places the call: a record is 'calling'
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), unit_ids[0], actor="VoiceAgent")  # chosen BY the call, which is still live
    during = await _tick(db, NOON + timedelta(minutes=5))
    assert "quotation_drafted" not in during.actions and await db.quotations.count_documents({}) == 0
    await pcs.record_call_end(db, lead_id, {"result": "selected", "selected_unit_id": unit_ids[0]})
    after = await _tick(db, NOON + timedelta(minutes=6))
    assert after.actions == {"quotation_drafted": 1}
    assert (await db.quotations.find_one({}))["kind"] == "estimate"


async def test_a_lead_who_chose_in_the_email_is_not_rung_at_all(client, db, twilio):
    lead_id, unit_ids = await _qualified(client)
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), unit_ids[0], actor="Buyer via property email")
    summary = await _tick(db, NOON)
    assert "property_call_placed" not in summary.actions and twilio == []
    assert summary.actions == {"quotation_drafted": 1}       # straight on to the quotation


async def test_choosing_in_the_email_while_a_call_is_pending_stops_the_calls(client, db, twilio):
    lead_id, unit_ids = await _qualified(client)
    await _tick(db, NOON)                                    # the first call goes out
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), unit_ids[1], actor="Buyer via property email")
    later = await _tick(db, NOON + timedelta(hours=5))
    assert "property_call_placed" not in later.actions and len(twilio) == 1
    req = await _req(db, lead_id)
    assert req["status"] == "done" and req["outcome"] == "selected_by_email"


async def test_the_scheduler_leaves_a_lead_who_chose_alone(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    await _say(session, "first"); await _say(session, "yes")
    await pcs.record_call_end(db, lead_id, await session.close())
    later = await _tick(db, NOON + timedelta(days=3))
    assert "property_call_placed" not in later.actions and len(twilio) == 1


async def test_an_unclear_answer_is_asked_again_and_three_in_a_row_ends_politely(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    spoken, _ = await _say(session, "hmm let me think")
    assert "which one would you like to go ahead with" in spoken.lower() and session.result is None
    await _say(session, "umm"); spoken, _ = await _say(session, "what")
    assert "send you the details by message" in spoken and session.result == "unclear"
    await pcs.record_call_end(db, lead_id, await session.close())
    req = await _req(db, lead_id)
    assert req["status"] == "calling" and req["outcome"] == "unclear"      # counts as an attempt; the scheduler will retry


async def test_saying_no_at_the_read_back_goes_back_to_the_options(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening(); await _say(session, "first one")
    spoken, _ = await _say(session, "no")
    assert session.step == "choose" and "I have 3 options" in spoken and session.pending_index is None


async def test_an_unclear_answer_at_the_read_back_is_asked_again(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening(); await _say(session, "third")
    spoken, _ = await _say(session, "hmm")
    assert "please say yes or no" in spoken.lower() and session.step == "confirm" and session.result is None


async def test_hanging_up_before_confirming_saves_nothing_and_the_next_call_starts_over(client, db, twilio):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening(); await _say(session, "the first one")       # picked, but never said yes
    summary = await session.close()
    assert summary["result"] == "hung_up" and summary["selected_unit_id"] is None
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert not deal.get("confirmed_unit_id")
    await pcs.record_call_end(db, lead_id, summary)
    again = await pcs.build_session(db, lead_id)
    assert again.step == "choose" and "I have 3 options" in await again.opening()


async def test_a_lead_who_asks_not_to_be_called_is_respected_at_once(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    spoken, _ = await _say(session, "please stop calling me")
    assert "won't call you again" in spoken
    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    assert lead["consent"]["call"]["granted"] is False and lead["customer_state"]["stage"] == "Lost"


async def test_not_interested_moves_the_lead_to_nurturing(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    await _say(session, "no thanks, I'm not interested")
    assert await _stage(client, lead_id) == "Nurturing" and session.result == "not_interested"


async def test_asking_for_a_person_raises_a_transfer_request(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    spoken, events = await _say(session, "can I talk to a human please")
    assert "colleague" in spoken
    (transfer,) = [e for e in events if e.event_type == AgentRuntimeEventType.TRANSFER_REQUEST]
    assert transfer.payload["reason"] == "caller_requested_human"


async def test_busy_ends_the_call_politely_and_the_scheduler_rings_again_later(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    spoken, _ = await _say(session, "I'm busy right now, call me later")
    assert "try you again" in spoken and session.result == "busy"
    await pcs.record_call_end(db, lead_id, await session.close())
    assert (await _tick(db, NOON + timedelta(hours=4, minutes=1))).actions == {"property_call_placed": 1}


async def test_a_home_taken_during_the_call_is_dropped_and_the_rest_re_offered(client, db, twilio):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening()
    await _say(session, "the first one")
    await db.property_units.update_one({"_id": ObjectId(unit_ids[0])}, {"$set": {"availability_status": "Booked"}})
    spoken, _ = await _say(session, "yes")
    assert "just been taken" in spoken and len(session.offers) == 2 and session.step == "choose"
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert not deal.get("confirmed_unit_id")


async def test_the_lead_can_ask_to_hear_it_again(client, db, twilio):
    _, _, session = await _session(client, db)
    await session.opening()
    spoken, _ = await _say(session, "sorry can you repeat that")
    assert "I have 3 options" in spoken


# ================================================================== Twilio's status for these calls

async def _status(client, lead_id, form):
    url = f"http://test/api/v1/voice/status?lead_id={lead_id}&purpose=property_call"
    return await client.post(url, data=form, headers={"X-Twilio-Signature": compute_twilio_signature(url, form, TOKEN)})


async def test_an_unanswered_property_call_makes_no_inbox_item_because_the_scheduler_retries(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await _tick(db, NOON)
    resp = await _status(client, lead_id, {"CallSid": "CAprop1", "CallStatus": "no-answer", "To": "+919876500001"})
    assert resp.status_code == 204
    assert [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "call_failed"] == []
    assert (await _req(db, lead_id))["last_status"] == "no-answer"


async def test_the_lead_page_can_show_how_the_property_call_is_going(client, db, twilio):
    lead_id, _ = await _qualified(client)
    assert await pcs.get_state(db, lead_id) is None
    await _tick(db, NOON)
    state = await pcs.get_state(db, lead_id)
    assert state["status"] == "calling" and state["attempts"] == 1 and state["max_attempts"] == 3


# ================================================================== the call webhook

async def _twiml(client, lead_id, phone, purpose):
    qs = f"lead_id={lead_id}" + (f"&purpose={purpose}" if purpose else "")
    url = f"http://test/api/v1/voice/twiml?{qs}"
    form = {"From": phone, "CallSid": "CAprop1", "Direction": "inbound"}
    return await client.post(url, data=form, headers={"X-Twilio-Signature": compute_twilio_signature(url, form, TOKEN)})


async def test_the_webhook_hands_the_purpose_to_the_media_stream(client, db, twilio):
    lead_id, _ = await _qualified(client)
    phone = (await db.leads.find_one({"_id": ObjectId(lead_id)}))["phone"]
    ok = await _twiml(client, lead_id, phone, "property_call")
    assert ok.status_code == 200
    assert 'name="purpose" value="property_call"' in ok.text and f'name="lead_id" value="{lead_id}"' in ok.text


async def test_an_unknown_purpose_is_not_passed_on_and_a_plain_call_has_none(client, db, twilio):
    lead_id, _ = await _qualified(client)
    phone = (await db.leads.find_one({"_id": ObjectId(lead_id)}))["phone"]
    for purpose in ("make_me_admin", None):
        resp = await _twiml(client, lead_id, phone, purpose)
        assert resp.status_code == 200 and 'name="purpose"' not in resp.text


# ================================================================== what the lead page says

async def test_the_next_action_card_says_a_call_is_being_arranged(client, db, twilio):
    lead_id, _ = await _qualified(client)
    before = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert before["action"] == "schedule_site_visit"
    await _tick(db, NOON)
    after = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert after["action"] == "no_action" and "ringing the lead about their matched properties (call 1 of 3)" in after["reason"]


async def test_the_status_endpoint_for_the_lead_page(client, db, twilio):
    lead_id, _ = await _qualified(client)
    assert (await client.get(f"/api/v1/voice/leads/{lead_id}/property-call")).json() is None
    await _tick(db, NOON)
    body = (await client.get(f"/api/v1/voice/leads/{lead_id}/property-call")).json()
    assert body["status"] == "calling" and body["attempts"] == 1 and body["max_attempts"] == 3


# ================================================================== a person rings now (the lead page's button)

@pytest.fixture
def anytime(monkeypatch):
    """A person's button uses the real clock; the calling-hours rule (TRAI) is tested elsewhere, so open the window."""
    monkeypatch.setattr(settings, "estate360_governance_calling_hour_start", 0)
    monkeypatch.setattr(settings, "estate360_governance_calling_hour_end", 24)


async def test_ringing_now_places_the_call_with_a_record_so_the_confirm_conversation_starts(client, db, twilio, anytime):
    lead_id, unit_ids = await _qualified(client)
    resp = await client.post(f"/api/v1/voice/leads/{lead_id}/confirmation-call")
    assert resp.status_code == 200, resp.text
    (sent,) = twilio
    assert sent["Url"].endswith(f"/voice/twiml?lead_id={lead_id}&purpose=property_call")
    req = await _req(db, lead_id)
    assert req["status"] == "calling" and req["attempts"] == 1 and req["call_sid"] == "CAprop1"
    session = await pcs.build_session(db, lead_id)             # the call will reach the confirm conversation
    assert session is not None and [o.unit_id for o in session.offers] == await _shortlist(db, lead_id)


async def test_the_old_site_visit_call_route_does_the_same_thing(client, db, twilio, anytime):
    lead_id, _ = await _qualified(client)
    assert (await client.post(f"/api/v1/voice/leads/{lead_id}/site-visit-call")).status_code == 200
    assert (await _req(db, lead_id))["status"] == "calling"


async def test_ringing_again_by_hand_does_not_wait_for_the_retry_gap(client, db, twilio, anytime):
    lead_id, _ = await _qualified(client)
    await client.post(f"/api/v1/voice/leads/{lead_id}/confirmation-call")
    assert (await client.post(f"/api/v1/voice/leads/{lead_id}/confirmation-call")).status_code == 200
    assert (await _req(db, lead_id))["attempts"] == 2 and len(twilio) == 2


async def test_ringing_now_is_refused_with_the_reason_when_there_is_nothing_to_ask(client, db, twilio, anytime):
    lead_id, unit_ids = await _qualified(client)
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), unit_ids[0], actor="Buyer via property email")
    resp = await client.post(f"/api/v1/voice/leads/{lead_id}/confirmation-call")
    assert resp.status_code == 409 and "already chosen a home" in resp.json()["detail"]["error"]["message"] and twilio == []


async def test_ringing_now_still_obeys_consent_and_the_stage(client, db, twilio, anytime):
    no_consent, _ = await _qualified(client)
    await client.patch(f"/api/v1/leads/{no_consent}/consent", json={"channel": "call", "granted": False})
    refused = await client.post(f"/api/v1/voice/leads/{no_consent}/confirmation-call")
    assert refused.status_code == 409 and "no call consent" in refused.json()["detail"]["error"]["message"]
    fresh, _ = await _qualified(client)
    await db.leads.update_one({"_id": ObjectId(fresh)}, {"$set": {"customer_state.stage": "Contacted"}})
    assert (await client.post(f"/api/v1/voice/leads/{fresh}/confirmation-call")).status_code == 409
    assert twilio == [] and await db.property_calls.count_documents({}) == 0     # nothing recorded for a refused call


async def test_a_call_blocked_by_twilio_rolls_the_record_back(client, db, twilio, anytime, monkeypatch):
    lead_id, _ = await _qualified(client)

    async def rejected(data):
        raise outbound.TwilioRejectedError("nope")

    monkeypatch.setattr(outbound, "_twilio_create_call", rejected)
    assert (await client.post(f"/api/v1/voice/leads/{lead_id}/confirmation-call")).status_code == 502
    assert await db.property_calls.count_documents({}) == 0


async def test_a_visit_time_said_after_the_agent_gave_up_is_still_kept(client, db, twilio, visit_slots):
    lead_id, unit_ids, session = await _session(client, db)
    await _with_email(client, db, lead_id)
    await session.opening(); await _say(session, "first"); await _say(session, "yes")
    for said in ("hmm", "umm", "what", "huh", "eh"):
        await _say(session, said)
    assert session.step == "done" and not (await db.deals.find_one({"lead_id": ObjectId(lead_id)})).get("preferred_visit_at")
    spoken, _ = await _say(session, "Saturday at 11")
    assert "I've noted" in spoken
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert deal["preferred_visit_at"].replace(tzinfo=timezone.utc) == visit_slots["wanted"]
