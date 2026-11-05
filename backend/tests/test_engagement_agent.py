"""Phase E — stall handling: the early-stage details request, its automatic
Nurturing, Qualified-lead escalations, stalled-deal tracking, and the shared
cadence. Lean set."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services import cadence
from app.services.llm.client import get_llm
from app.services.scheduler import service as scheduler

UTC = timezone.utc


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


_n = [0]


async def _lead(client, *, consent=("whatsapp",), email=None):
    _n[0] += 1
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": f"98740{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    return lead_id


async def _tick(db, now=None):
    return await scheduler.run_tick(db, None, source="manual", ignore_switch=True, now=now)


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def _outbox(client, lead_id):
    return (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()


def _token(outbox):
    return re.search(r"/p/([\w-]+)", outbox[0]["body"]).group(1)


async def _unit(client, price=7_500_000, config="2BHK"):
    p = await client.post("/api/v1/property-projects", json={"name": "Sky", "location": "Thane", "rera_registration_number": f"E{_n[0]}{price}"})
    return (await client.post("/api/v1/property-units", json={
        "project_id": p.json()["id"], "unit_number": "301", "configuration": config, "carpet_area": 700, "base_price": price,
    })).json()["id"]


def test_the_cadence_is_shared_by_every_chase_loop():
    from app.services.booking_agent import service as booking
    from app.services.quotation_agent import service as quotation
    from app.services.visit_agent import service as visit

    assert (cadence.RESEND_AFTER_DAYS, cadence.MAX_ATTEMPTS) == (2, 3)
    assert visit.INVITE_RESEND_DAYS == quotation.CHASE_AFTER_DAYS == booking.FORM_RESEND_DAYS == cadence.RESEND_AFTER_DAYS
    assert visit.MAX_INVITATIONS == quotation.MAX_CHASES == booking.MAX_FORM_SENDS == cadence.MAX_ATTEMPTS


# --- the details request ----------------------------------------------------------------

async def test_a_fresh_lead_is_left_alone_until_it_is_stalled(client, db):
    lead_id = await _lead(client)
    assert (await _tick(db)).actions == {}
    assert await _outbox(client, lead_id) == []


async def test_a_quiet_new_lead_gets_one_details_request_with_a_link(client, db):
    lead_id = await _lead(client)
    later = datetime.now(UTC) + timedelta(days=2)
    assert (await _tick(db, now=later)).actions == {"engagement_nudged": 1}
    msg = (await _outbox(client, lead_id))[0]
    assert "what you're looking for" in msg["body"] and "/p/" in msg["body"] and msg["channel"] == "whatsapp"
    assert (await _tick(db, now=later)).actions == {}  # not again straight away
    form = (await client.get(f"/api/v1/portal/{_token(await _outbox(client, lead_id))}")).json()
    assert form["title"] == "What are you looking for?" and form["fields"][0]["name"] == "interest"


async def test_answering_fully_qualifies_the_lead_creates_the_deal_and_matches_units(client, db):
    unit = await _unit(client)
    lead_id = await _lead(client, consent=("whatsapp", "email"), email="asha.qualified@example.com")
    await _tick(db, now=datetime.now(UTC) + timedelta(days=2))
    token = _token(await _outbox(client, lead_id))
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {
        "interest": "looking", "configuration": "2BHK", "budget_min": 6_000_000, "budget_max": 9_000_000, "location": "Thane"}})
    assert resp.status_code == 200 and "in touch" in resp.json()["message"]
    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    assert lead["customer_state"]["stage"] == "Qualified" and lead["customer_state"]["configuration_preference"] == "2BHK"
    assert lead["customer_state"]["intent"] == "interested"
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    assert deal["units_of_interest"] == [unit]
    mail = await db.outbox.find_one({"lead_id": ObjectId(lead_id), "channel": "email", "subject": {"$regex": "Matched Properties"}})
    assert mail and mail["status"] == "simulated" and "Matched Properties" in mail["subject"]
    history = [e["to_stage"] for e in (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()]
    assert history[-2:] == ["Contacted", "Qualified"]
    assert (await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"interest": "looking"}})).status_code == 410  # single use


async def test_a_partial_answer_only_marks_the_lead_contacted(client, db):
    lead_id = await _lead(client)
    await _tick(db, now=datetime.now(UTC) + timedelta(days=2))
    token = _token(await _outbox(client, lead_id))
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"interest": "exploring", "location": "Pune"}})
    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    assert lead["customer_state"]["stage"] == "Contacted" and lead["customer_state"]["location_preference"] == "Pune"


async def test_not_interested_moves_the_lead_to_nurturing(client, db):
    lead_id = await _lead(client)
    await _tick(db, now=datetime.now(UTC) + timedelta(days=2))
    token = _token(await _outbox(client, lead_id))
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"interest": "not_interested"}})
    assert await _stage(client, lead_id) == "Nurturing"


async def test_an_unanswered_request_is_resent_then_the_lead_is_moved_to_nurturing(client, db):
    lead_id = await _lead(client)
    start = datetime.now(UTC)
    assert (await _tick(db, now=start + timedelta(days=2))).actions == {"engagement_nudged": 1}
    assert (await _tick(db, now=start + timedelta(days=4, hours=1))).actions == {"engagement_renudged": 1}
    assert (await _tick(db, now=start + timedelta(days=6, hours=2))).actions == {"engagement_renudged": 1}
    assert (await _tick(db, now=start + timedelta(days=8, hours=3))).actions == {"engagement_nurtured": 1}
    assert await _stage(client, lead_id) == "Nurturing"
    assert len(await _outbox(client, lead_id)) == 3
    history = (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()
    assert history[-1]["actor"] == "EngagementAgent"


async def test_leads_with_no_way_to_message_them_or_in_a_conversation_are_skipped(client, db):
    silent = await _lead(client, consent=())
    talking = await _lead(client)
    await client.patch(f"/api/v1/leads/{talking}/consent", json={"channel": "call", "granted": True})
    started = await client.post("/api/v1/conversations", json={"lead_id": talking})
    assert started.status_code == 201
    assert (await _tick(db, now=datetime.now(UTC) + timedelta(days=3))).actions == {}
    assert await _outbox(client, silent) == [] and await _outbox(client, talking) == []


# --- Qualified leads the system can't progress -----------------------------------------------

async def _qualified(client, db, *, prefs):
    lead_id = await _lead(client, consent=("call", "whatsapp"))
    if prefs:
        await client.patch(f"/api/v1/leads/{lead_id}/preferences", json=prefs)
    for _ in range(3):
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    assert await _stage(client, lead_id) == "Qualified"
    return lead_id


async def test_a_qualified_lead_with_no_preferences_is_asked_and_escalated_if_silent(client, db):
    lead_id = await _qualified(client, db, prefs=None)
    start = datetime.now(UTC) + timedelta(days=3)
    assert (await _tick(db, now=start)).actions == {"engagement_nudged": 1}
    assert (await _tick(db, now=start + timedelta(days=3))).actions == {"engagement_renudged": 1}
    assert (await _tick(db, now=start + timedelta(days=6))).actions == {"engagement_renudged": 1}
    assert (await _tick(db, now=start + timedelta(days=9))).actions == {"engagement_escalated": 1}
    item = [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "lead_unresponsive"][0]
    assert {o["key"] for o in item["options"]} == {"keep_trying", "handle", "nurture", "lost"}
    assert (await _tick(db, now=start + timedelta(days=12))).actions == {}     # waits for the decision
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "nurture"})
    assert await _stage(client, lead_id) == "Nurturing"


async def test_a_qualified_lead_whose_preferences_match_nothing_is_escalated_after_a_week(client, db):
    lead_id = await _qualified(client, db, prefs={"configuration_preference": "Villa", "location_preference": "Goa"})
    # the agent ran on a pinned test clock, so state the Qualified time explicitly
    await db.lead_stage_events.update_many({"lead_id": ObjectId(lead_id), "to_stage": "Qualified"}, {"$set": {"at": datetime.now(UTC)}})
    assert (await _tick(db, now=datetime.now(UTC) + timedelta(days=3))).actions == {}
    summary = await _tick(db, now=datetime.now(UTC) + timedelta(days=10))
    assert summary.actions == {"engagement_escalated": 1}
    item = [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "no_matching_inventory"][0]
    assert "fits" in item["title"] and {o["key"] for o in item["options"]} == {"keep_waiting", "handle", "nurture"}
    assert (await _tick(db, now=datetime.now(UTC) + timedelta(days=11))).actions == {}


# --- stalled deals ------------------------------------------------------------------------------

async def test_a_deal_is_marked_stalled_after_a_week_and_cleared_when_activity_resumes(client, db):
    lead_id = await _qualified(client, db, prefs={"configuration_preference": "2BHK"})
    await _unit(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"location_preference": "Thane"})  # attaches the unit
    now = datetime.now(UTC)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.last_interaction_at": now - timedelta(days=9)}})
    await _tick(db, now=now)
    assert (await db.deals.find_one({}))["stalled_since"] is not None
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    assert deal["stalled_since"] is not None

    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.last_interaction_at": now}})
    await _tick(db, now=now)
    assert (await db.deals.find_one({}))["stalled_since"] is None


async def test_a_stalled_deal_asks_a_person_once_and_mark_lost_closes_the_lead(client, db):
    lead_id = await _qualified(client, db, prefs={"configuration_preference": "2BHK"})
    await _unit(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"location_preference": "Thane"})
    now = datetime.now(UTC)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.last_interaction_at": now - timedelta(days=9)}})

    await _tick(db, now=now)
    await _tick(db, now=now)  # same stall — must not ask again
    items = [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "deal_stalled"]
    assert len(items) == 1
    assert items[0]["ref_type"] == "deal" and items[0]["lead_id"] == lead_id
    assert {o["key"] for o in items[0]["options"]} == {"i_will_follow_up", "nurture", "mark_lost"}

    done = await client.post(f"/api/v1/inbox/{items[0]['id']}/resolve", json={"decision": "mark_lost", "actor": "Manager"})
    assert done.status_code == 200
    assert await _stage(client, lead_id) == "Lost"


async def test_a_deal_that_resumes_and_stalls_again_asks_again(client, db):
    lead_id = await _qualified(client, db, prefs={"configuration_preference": "2BHK"})
    await _unit(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"location_preference": "Thane"})
    now = datetime.now(UTC)
    quiet = {"$set": {"customer_state.last_interaction_at": now - timedelta(days=9)}}
    await db.leads.update_one({"_id": ObjectId(lead_id)}, quiet)
    await _tick(db, now=now)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.last_interaction_at": now}})
    await _tick(db, now=now)  # activity resumed: stalled_since cleared
    later = now + timedelta(days=20)
    await _tick(db, now=later)  # quiet again, a new episode
    stalled = [i for i in (await client.get("/api/v1/inbox", params={"status": "all"})).json() if i["type"] == "deal_stalled"]
    assert len(stalled) == 2


async def test_the_orchestrator_waits_while_a_details_form_is_out(client, db, monkeypatch):
    from app.services.orchestrator import service as orchestrator_service

    monkeypatch.setattr(orchestrator_service, "datetime", datetime)
    lead_id = await _lead(client)
    before = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert before["action"] == "qualify"
    await _tick(db, now=datetime.now(UTC) + timedelta(days=2))
    after = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert after["action"] == "no_action" and "waiting" in after["reason"]
