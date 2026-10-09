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
    assert "85 lakh" in text and "1.2 crore" in text and text.endswith("Which one would you like to visit?")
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


async def test_it_does_not_ring_again_while_it_waits_then_retries_after_two_days(client, db, twilio):
    lead_id, _ = await _qualified(client)
    await _tick(db, NOON)
    again = await _tick(db, NOON + timedelta(hours=3))
    assert again.actions == {} and len(twilio) == 1                      # waiting: and no slot link either
    assert await db.visit_invitations.count_documents({}) == 0
    retry = await _tick(db, NOON + timedelta(days=2, minutes=1))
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


async def test_the_full_call_pick_a_home_pick_a_time_confirm_and_it_is_booked(client, db, twilio):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening()

    spoken, _ = await _say(session, "the second one")
    assert "Great choice" in spoken and "Which one suits you?" in spoken
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert str(deal["confirmed_unit_id"]) == unit_ids[1]                   # the pick is saved on the deal
    assert len(session.slots) == 3 and await db.visit_invitations.count_documents({"status": "pending"}) == 1

    spoken, _ = await _say(session, "the first one")
    assert "Shall I confirm" in spoken and session.step == "confirm"

    spoken, events = await _say(session, "yes please")
    assert "Your site visit is booked" in spoken
    final = [e for e in events if e.event_type == AgentRuntimeEventType.FINAL][0]
    assert final.payload["type"] == "SITE_VISIT_BOOKED" and final.payload["visit_id"]

    assert await _stage(client, lead_id) == "SiteVisitScheduled"
    (visit,) = (await client.get("/api/v1/site-visits", params={"lead_id": lead_id})).json()
    assert visit["unit_id"] == unit_ids[1]
    assert (await db.visit_invitations.find_one({}))["status"] == "booked"
    summary = await session.close()
    assert summary["result"] == "booked" and summary["selected_unit_id"] == unit_ids[1]
    await pcs.record_call_end(db, lead_id, summary)
    assert (await _req(db, lead_id))["status"] == "done"


async def test_the_scheduler_leaves_a_booked_lead_alone(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    await _say(session, "first"); await _say(session, "first"); await _say(session, "yes")
    await pcs.record_call_end(db, lead_id, await session.close())
    later = await _tick(db, NOON + timedelta(days=3))
    assert "property_call_placed" not in later.actions and len(twilio) == 1


async def test_an_unclear_answer_is_asked_again_and_three_in_a_row_ends_politely(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening()
    spoken, _ = await _say(session, "hmm let me think")
    assert "which one would you like to visit" in spoken.lower() and session.result is None
    await _say(session, "umm"); spoken, _ = await _say(session, "what")
    assert "send you the details by message" in spoken and session.result == "unclear"
    await pcs.record_call_end(db, lead_id, await session.close())
    req = await _req(db, lead_id)
    assert req["status"] == "calling" and req["outcome"] == "unclear"      # counts as an attempt; the scheduler will retry


async def test_a_time_that_is_not_offered_is_asked_again_and_going_back_to_the_times_works(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening(); await _say(session, "first one")
    spoken, _ = await _say(session, "something at midnight")
    assert "which time suits you" in spoken.lower() and session.step == "slot"
    await _say(session, "the second"); spoken, _ = await _say(session, "no")
    assert session.step == "slot" and "I can offer" in spoken


async def test_none_of_the_times_suit_asks_a_person_and_leaves_nothing_open(client, db, twilio):
    lead_id, _, session = await _session(client, db)
    await session.opening(); await _say(session, "third")
    spoken, _ = await _say(session, "none of these work for me")
    assert "my colleague" in spoken and session.result == "none_fit"
    assert await db.visit_invitations.count_documents({"status": "pending"}) == 0
    assert (await client.get("/api/v1/inbox")).json()[0]["type"] == "visit_not_scheduling"
    await pcs.record_call_end(db, lead_id, await session.close())
    assert (await _req(db, lead_id))["status"] == "done"


async def test_hanging_up_mid_call_closes_the_open_times_and_keeps_the_pick(client, db, twilio):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening(); await _say(session, "the first one")       # picked a home, never picked a time
    summary = await session.close()
    assert summary["result"] == "hung_up" and summary["selected_unit_id"] == unit_ids[0]
    assert await db.visit_invitations.count_documents({"status": "pending"}) == 0
    await pcs.record_call_end(db, lead_id, summary)
    # Next attempt goes straight to choosing a time for the home they liked
    again = await pcs.build_session(db, lead_id)
    assert again.selected_index == 0 and again.offers[0].unit_id == unit_ids[0]
    assert "You liked" in await again.opening() and again.step == "slot"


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
    assert (await _tick(db, NOON + timedelta(days=2, minutes=1))).actions == {"property_call_placed": 1}


async def test_a_home_taken_during_the_call_is_dropped_and_the_rest_re_offered(client, db, twilio):
    lead_id, unit_ids, session = await _session(client, db)
    await session.opening()
    await db.property_units.update_one({"_id": ObjectId(unit_ids[0])}, {"$set": {"availability_status": "Booked"}})
    spoken, _ = await _say(session, "the first one")
    assert "just been taken" in spoken and len(session.offers) == 2 and session.step == "choose"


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
