"""A person books a unit for a deal that was closed outside the system: the deal is walked to Booked
through the normal stages, the unit is taken off the market, and the audit log records who did it."""
import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


_n = [0]


async def _qualified_lead(client) -> tuple[str, str]:
    """(lead_id, deal_id) for a lead a person has qualified, so it has an open deal."""
    _n[0] += 1
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    lead_id = (await client.post("/api/v1/leads", json={"name": "Asha Rao", "phone": f"98710{_n[0]:05d}", "campaign_id": c.json()["id"], "channel": "webform"})).json()["id"]
    assert (await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/qualify-manually")).status_code == 200
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    return lead_id, deal["id"]


async def _unit(client, *, status="Available") -> str:
    _n[0] += 1
    p = await client.post("/api/v1/property-projects", json={"name": "Sky", "location": "Thane", "rera_registration_number": f"R{_n[0]}"})
    return (await client.post("/api/v1/property-units", json={
        "project_id": p.json()["id"], "unit_number": "301", "configuration": "2BHK", "carpet_area": 700, "base_price": 7_500_000,
        "availability_status": status,
    })).json()["id"]


def _book(client, lead_id, deal_id, unit_id, **extra):
    body = {"deal_id": deal_id, "lead_id": lead_id, "unit_id": unit_id, "payment_plan_type": "DownPayment", "booking_amount_paid": 500_000, **extra}
    return client.post("/api/v1/bookings/manual", json=body)


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def test_a_qualified_lead_can_be_booked_and_walks_the_normal_stages(client, db):
    lead_id, deal_id = await _qualified_lead(client)
    unit_id = await _unit(client)

    r = await _book(client, lead_id, deal_id, unit_id, installments=[{"due_date": "2026-12-01", "amount_due": 7_000_000, "trigger_event": "Possession"}])

    assert r.status_code == 201
    booking = r.json()
    assert booking["unit_id"] == unit_id and booking["booking_amount_paid"] == 500_000 and booking["dispatch_confirmed_by"] is None
    assert await _stage(client, lead_id) == "Booked"
    assert (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]["stage"] == "Booked"
    assert (await client.get("/api/v1/property-units")).json()[0]["availability_status"] == "Booked"
    schedule = (await client.get(f"/api/v1/bookings/{booking['id']}/payment-schedule")).json()
    assert [(s["amount_due"], s["trigger_event"]) for s in schedule] == [(7_000_000, "Possession")]
    moves = [e["to_stage"] for e in await db.lead_stage_events.find({"lead_id": ObjectId(lead_id)}).sort("at", 1).to_list(length=None)]
    assert moves[-5:] == ["SiteVisitScheduled", "SiteVisitCompleted", "QuotationSent", "QuotationApproved", "Booked"]


async def test_the_audit_log_records_who_booked(client, db):
    lead_id, deal_id = await _qualified_lead(client)
    await _book(client, lead_id, deal_id, await _unit(client))
    entry = await db.governance_audit_log.find_one({"action_type": "manual_booking"})
    assert entry["subject_lead_id"] == lead_id and entry["subject_deal_id"] == deal_id and entry["decision"] == "Allowed"
    assert entry["proposed_by"] == "Manual"


async def test_a_nurturing_lead_with_a_deal_can_be_booked_too(client):
    lead_id, deal_id = await _qualified_lead(client)
    assert (await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Nurturing", "actor": "t"})).status_code == 200
    assert (await _book(client, lead_id, deal_id, await _unit(client))).status_code == 201
    assert await _stage(client, lead_id) == "Booked"


async def test_a_high_value_deal_is_not_held_by_the_manager_gate_because_a_person_is_deciding(client, db):
    lead_id, deal_id = await _qualified_lead(client)
    await db.deals.update_one({"_id": ObjectId(deal_id)}, {"$set": {"deal_value": 25_000_000}})
    assert (await _book(client, lead_id, deal_id, await _unit(client))).status_code == 201
    assert await _stage(client, lead_id) == "Booked"


async def test_a_unit_that_is_already_booked_is_refused_and_nothing_changes(client):
    lead_id, deal_id = await _qualified_lead(client)
    taken = await _unit(client, status="Booked")
    r = await _book(client, lead_id, deal_id, taken)
    assert r.status_code == 409 and r.json()["detail"]["error"]["code"] == "cannot_book" and "Booked" in r.json()["detail"]["error"]["message"]
    assert await _stage(client, lead_id) == "Qualified"  # untouched


async def test_a_reserved_unit_is_only_allowed_if_it_is_on_this_deals_shortlist(client, db):
    lead_id, deal_id = await _qualified_lead(client)
    reserved = await _unit(client, status="Reserved")
    assert (await _book(client, lead_id, deal_id, reserved)).status_code == 409

    await db.deals.update_one({"_id": ObjectId(deal_id)}, {"$set": {"units_of_interest": [reserved]}})
    assert (await _book(client, lead_id, deal_id, reserved)).status_code == 201


async def test_a_deal_can_only_be_booked_once_and_not_after_it_is_lost(client):
    lead_id, deal_id = await _qualified_lead(client)
    assert (await _book(client, lead_id, deal_id, await _unit(client))).status_code == 201
    again = await _book(client, lead_id, deal_id, await _unit(client))
    assert again.status_code == 409 and "already Booked" in again.json()["detail"]["error"]["message"]

    lead2, deal2 = await _qualified_lead(client)
    await client.post(f"/api/v1/leads/{lead2}/stage", json={"stage": "Lost", "actor": "t"})
    lost = await _book(client, lead2, deal2, await _unit(client))
    assert lost.status_code == 409 and "already Lost" in lost.json()["detail"]["error"]["message"]


async def test_a_deal_belonging_to_another_lead_is_refused(client):
    lead_a, _ = await _qualified_lead(client)
    _, deal_b = await _qualified_lead(client)
    r = await _book(client, lead_a, deal_b, await _unit(client))
    assert r.status_code == 409 and "different lead" in r.json()["detail"]["error"]["message"]


async def test_missing_lead_deal_or_unit_is_a_404(client):
    lead_id, deal_id = await _qualified_lead(client)
    unit_id = await _unit(client)
    assert (await _book(client, str(ObjectId()), deal_id, unit_id)).status_code == 404
    assert (await _book(client, lead_id, str(ObjectId()), unit_id)).status_code == 404
    assert (await _book(client, lead_id, deal_id, str(ObjectId()))).status_code == 404
