"""Manual qualification: a person confirms a lead is qualified after speaking to them. No call is
placed; the lead walks the normal lifecycle, inventory is matched and the Deal is created."""
import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.voice import outbound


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


async def _lead(client, db, *, stage="New") -> str:
    _n[0] += 1
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    lead_id = (await client.post("/api/v1/leads", json={"name": "Asha Rao", "phone": f"98730{_n[0]:05d}", "campaign_id": c.json()["id"], "channel": "webform"})).json()["id"]
    if stage != "New":
        await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": stage}})
    return lead_id


def _qualify(client, lead_id):
    return client.post(f"/api/v1/agent-runtime/leads/{lead_id}/qualify-manually")


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def test_a_new_lead_is_qualified_through_contacted_with_a_deal_and_no_call(client, db, monkeypatch):
    async def no_call(data):
        raise AssertionError("manual qualification must not place a call")

    monkeypatch.setattr(outbound, "_twilio_create_call", no_call)
    lead_id = await _lead(client, db)

    r = await _qualify(client, lead_id)

    assert r.status_code == 200
    body = r.json()
    assert body["stage"] == "Qualified" and body["matched_units"] == 0 and body["deal_id"]
    assert await _stage(client, lead_id) == "Qualified"
    moves = [(e["from_stage"], e["to_stage"]) for e in await db.lead_stage_events.find({"lead_id": ObjectId(lead_id)}).to_list(length=None)]
    assert ("New", "Contacted") in moves and ("Contacted", "Qualified") in moves
    deals = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()
    assert len(deals) == 1 and deals[0]["stage"] == "Qualified"


@pytest.mark.parametrize("stage", ["ContactAttempted", "Contacted", "Nurturing"])
async def test_each_qualifiable_stage_ends_at_qualified(client, db, stage):
    lead_id = await _lead(client, db, stage=stage)
    assert (await _qualify(client, lead_id)).status_code == 200
    assert await _stage(client, lead_id) == "Qualified"


async def test_matching_inventory_is_attached_to_the_new_deal(client, db):
    lead_id = await _lead(client, db)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    p = await client.post("/api/v1/property-projects", json={"name": "Sky", "location": "Thane", "rera_registration_number": "E123456"})
    unit = (await client.post("/api/v1/property-units", json={
        "project_id": p.json()["id"], "unit_number": "301", "configuration": "2BHK", "carpet_area": 700, "base_price": 7_500_000,
    })).json()["id"]

    body = (await _qualify(client, lead_id)).json()

    assert body["matched_units"] == 1
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    assert deal["units_of_interest"] == [unit]


async def test_a_second_click_is_refused_not_duplicated(client, db):
    lead_id = await _lead(client, db)
    assert (await _qualify(client, lead_id)).status_code == 200
    again = await _qualify(client, lead_id)
    assert again.status_code == 409 and again.json()["detail"]["error"]["code"] == "not_qualifiable"
    assert len((await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()) == 1


@pytest.mark.parametrize("stage", ["Qualified", "SiteVisitScheduled", "Booked", "Lost"])
async def test_leads_already_past_qualification_cannot_be_qualified_again(client, db, stage):
    lead_id = await _lead(client, db, stage=stage)
    r = await _qualify(client, lead_id)
    assert r.status_code == 409 and "can't be qualified manually" in r.json()["detail"]["error"]["message"]
    assert await _stage(client, lead_id) == stage


async def test_a_missing_or_malformed_lead_id_is_a_404(client):
    assert (await _qualify(client, str(ObjectId()))).status_code == 404
    assert (await _qualify(client, "not-an-id")).status_code == 404
