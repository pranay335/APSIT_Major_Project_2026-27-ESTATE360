"""The manual twins of the autonomous steps: a person can edit and send a follow-up draft from the
lead page, offer a lead time options on demand, and send (or re-send) the booking form — through the
same channel layer, governance and outbox as the scheduler."""
import re

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm

from tests.test_booking_agent import _approved_lead  # noqa: E402
from tests.test_followup_agent import _nurturing_lead  # noqa: E402
from tests.test_visit_agent import _qualified  # noqa: E402


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _outbox(client, lead_id):
    return (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()


# ---------------------------------------------------------------- follow-ups

async def _draft(client, days_ago=30, **kw):
    lead_id = await _nurturing_lead(client, days_ago=days_ago, **kw)
    r = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft")
    assert r.status_code == 201, r.text
    return lead_id, r.json()


async def test_a_draft_can_be_edited_before_it_is_sent(client):
    _, draft = await _draft(client)
    r = await client.patch(f"/api/v1/follow-ups/{draft['id']}", json={"message": "Hi Asha, a new 2BHK just opened up in Thane."})
    assert r.status_code == 200
    assert "new 2BHK just opened up" in r.json()["message"] and r.json()["source"] == "edited"
    assert r.json()["status"] == "draft"


async def test_send_now_delivers_through_the_channel_layer_and_records_the_follow_up(client):
    lead_id, draft = await _draft(client)
    await client.patch(f"/api/v1/follow-ups/{draft['id']}", json={"message": "Hi Asha, a new 2BHK just opened up in Thane."})

    r = await client.post(f"/api/v1/follow-ups/{draft['id']}/send-now")

    assert r.status_code == 200 and r.json()["status"] == "sent" and r.json()["sent_at"]
    sent = [m for m in await _outbox(client, lead_id) if "new 2BHK just opened up" in m["body"]]
    assert len(sent) == 1 and re.search(r"/p/[\w-]+", sent[0]["body"])  # with the one-tap reply link
    assert (await client.post(f"/api/v1/follow-ups/{draft['id']}/send-now")).status_code == 409  # not twice


async def test_send_now_is_refused_when_consent_has_been_withdrawn_since_drafting(client):
    lead_id, draft = await _draft(client)
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "whatsapp", "granted": False})

    r = await client.post(f"/api/v1/follow-ups/{draft['id']}/send-now")

    assert r.status_code == 423 and r.json()["detail"]["error"]["code"] == "governance_blocked"
    assert (await client.get(f"/api/v1/follow-ups/leads/{lead_id}")).json()[0]["status"] == "draft"  # still there


async def test_a_sent_follow_up_can_no_longer_be_edited(client):
    _, draft = await _draft(client)
    await client.post(f"/api/v1/follow-ups/{draft['id']}/send-now")
    r = await client.patch(f"/api/v1/follow-ups/{draft['id']}", json={"message": "too late"})
    assert r.status_code == 409


# ---------------------------------------------------------------- site visit

async def test_a_person_can_send_the_lead_time_options_and_a_second_send_replaces_the_first(client):
    lead_id, _ = await _qualified(client)

    first = await client.post("/api/v1/site-visits/invitations", json={"lead_id": lead_id})
    assert first.status_code == 201 and len(first.json()["slots"]) == 3
    second = await client.post("/api/v1/site-visits/invitations", json={"lead_id": lead_id})
    assert second.status_code == 201

    invites = (await client.get("/api/v1/site-visits/invitations", params={"lead_id": lead_id})).json()
    assert sorted(i["status"] for i in invites) == ["closed", "pending"]
    assert any("Choose your time" in m["body"] for m in await _outbox(client, lead_id))


async def test_time_options_are_refused_when_the_lead_has_agreed_to_no_message_channel(client):
    lead_id, _ = await _qualified(client, consent=("call",))
    r = await client.post("/api/v1/site-visits/invitations", json={"lead_id": lead_id})
    assert r.status_code == 409 and r.json()["detail"]["error"]["code"] == "cannot_offer"


async def test_new_times_can_be_offered_for_an_existing_visit(client):
    lead_id, _ = await _qualified(client)
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    visit = (await client.post("/api/v1/site-visits", json={
        "lead_id": lead_id, "deal_id": deal["id"], "scheduled_at": "2030-01-15T05:30:00+00:00",
    })).json()

    r = await client.post(f"/api/v1/site-visits/{visit['id']}/offer-new-times")

    assert r.status_code == 201
    invites = (await client.get("/api/v1/site-visits/invitations", params={"lead_id": lead_id})).json()
    assert invites[0]["is_reschedule"] is True and invites[0]["status"] == "pending"


async def test_picking_a_time_yourself_closes_the_options_already_sent(client):
    lead_id, _ = await _qualified(client)
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    await client.post("/api/v1/site-visits/invitations", json={"lead_id": lead_id})

    r = await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "scheduled_at": "2030-01-15T05:30:00+00:00"})

    assert r.status_code == 201
    invites = (await client.get("/api/v1/site-visits/invitations", params={"lead_id": lead_id})).json()
    assert [i["status"] for i in invites] == ["closed"]


async def test_offering_new_times_for_a_missing_visit_is_a_404(client):
    r = await client.post("/api/v1/site-visits/64b64b64b64b64b64b64b64b/offer-new-times")
    assert r.status_code == 404


# ---------------------------------------------------------------- booking

async def test_a_person_can_send_the_booking_form_and_resend_it_without_waiting(client):
    lead_id, _, _ = await _approved_lead(client)

    first = await client.post("/api/v1/bookings/requests/send-form", json={"lead_id": lead_id})
    again = await client.post("/api/v1/bookings/requests/send-form", json={"lead_id": lead_id})

    assert first.status_code == 201 and first.json()["resent"] is False
    assert again.status_code == 201 and again.json()["resent"] is True
    assert first.json()["request_id"] == again.json()["request_id"]  # one request, sent twice
    forms = [m for m in await _outbox(client, lead_id) if "booking details" in m["body"] or "payment plan" in m["body"]]
    assert len(forms) >= 2
    listed = (await client.get("/api/v1/bookings/requests", params={"lead_id": lead_id})).json()
    assert len(listed) == 1 and listed[0]["status"] == "pending" and listed[0]["sends"] == 2


async def test_the_booking_form_is_refused_before_a_quotation_is_approved(client):
    lead_id, _ = await _qualified(client)
    r = await client.post("/api/v1/bookings/requests/send-form", json={"lead_id": lead_id})
    assert r.status_code == 409 and "approved a quotation" in r.json()["detail"]["error"]["message"]


async def test_sending_the_form_again_lifts_an_earlier_pause(client):
    lead_id, _, deal_id = await _approved_lead(client)
    from bson import ObjectId

    await app.state.test_db.deals.update_one({"_id": ObjectId(deal_id)}, {"$set": {"booking_paused": True}})
    assert (await client.post("/api/v1/bookings/requests/send-form", json={"lead_id": lead_id})).status_code == 201
    assert not (await app.state.test_db.deals.find_one({"_id": ObjectId(deal_id)})).get("booking_paused")
