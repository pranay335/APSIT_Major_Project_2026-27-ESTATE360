"""Deleting a lead removes the lead and everything attached to it — nothing is left behind to resurface."""
import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm

from tests.test_manual_booking import _qualified_lead, _unit


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _owned(db, lead_id):
    oid = ObjectId(lead_id)
    left = {}
    for name in ("deals", "site_visits", "visit_invitations", "quotations", "bookings", "booking_requests", "follow_ups",
                 "pre_leads", "outbox", "call_attempts", "escalations", "portal_links", "lead_stage_events", "payment_installments"):
        key = "booking_id" if name == "payment_installments" else "lead_id"
        n = await db[name].count_documents({key: {"$in": [oid, str(oid)]}}) if key == "lead_id" else 0
        if n:
            left[name] = n
    return left


async def test_deleting_a_lead_removes_it_and_everything_attached(client):
    db = app.state.test_db
    lead_id, deal_id = await _qualified_lead(client)
    unit = await _unit(client)
    await client.post("/api/v1/bookings/manual", json={"deal_id": deal_id, "lead_id": lead_id, "unit_id": unit, "payment_plan_type": "DownPayment", "booking_amount_paid": 500000,
                                                         "installments": [{"due_date": "2026-12-01", "amount_due": 7000000, "trigger_event": "Possession"}]})
    await client.post("/api/v1/site-visits/invitations", json={"lead_id": lead_id})
    assert await _owned(db, lead_id)  # there is something to delete
    assert await db.payment_installments.count_documents({}) == 1

    r = await client.delete(f"/api/v1/leads/{lead_id}")

    assert r.status_code == 204
    assert (await client.get(f"/api/v1/leads/{lead_id}")).status_code == 404
    assert await _owned(db, lead_id) == {}
    assert await db.payment_installments.count_documents({}) == 0
    assert lead_id not in [l["id"] for l in (await client.get("/api/v1/leads")).json()]


async def test_deleting_one_lead_leaves_another_alone(client):
    db = app.state.test_db
    keep, _ = await _qualified_lead(client)
    gone, _ = await _qualified_lead(client)
    await client.delete(f"/api/v1/leads/{gone}")
    assert (await client.get(f"/api/v1/leads/{keep}")).status_code == 200
    assert await db.pre_leads.count_documents({"lead_id": ObjectId(keep)}) == 1


async def test_an_erased_lead_is_hidden_from_the_lists_but_still_reachable_by_id(client):
    keep, _ = await _qualified_lead(client)
    erased, _ = await _qualified_lead(client)
    assert (await client.post(f"/api/v1/leads/{erased}/erase")).status_code in (200, 201)

    listed = [l["id"] for l in (await client.get("/api/v1/leads")).json()]
    assert keep in listed and erased not in listed
    assert (await client.get(f"/api/v1/leads/{erased}")).status_code == 200  # the record itself is kept, anonymised


async def test_deleting_a_missing_or_malformed_lead_is_a_404_with_a_message(client):
    for bad in (str(ObjectId()), "not-an-id"):
        r = await client.delete(f"/api/v1/leads/{bad}")
        assert r.status_code == 404 and r.json()["detail"]["error"]["message"] == "Lead not found"
