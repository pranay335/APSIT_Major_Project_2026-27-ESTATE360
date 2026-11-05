"""The property a deal is about: chosen (or changed) by a person, first on the shortlist, remembered as the
confirmed unit, and followed by the visit, the quotation and the booking."""
import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm

from tests.test_visit_agent import _qualified


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _deal(client, lead_id):
    return (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]


async def _select(client, deal_id, unit_id):
    return await client.put(f"/api/v1/deals/{deal_id}/selected-unit", json={"unit_id": unit_id})


async def test_choosing_a_unit_puts_it_first_and_confirms_it(client):
    lead_id, units = await _qualified(client, units=3)
    deal = await _deal(client, lead_id)
    assert deal["confirmed_unit_id"] is None

    r = await _select(client, deal["id"], units[2])

    assert r.status_code == 200
    out = r.json()["deal"]
    assert out["confirmed_unit_id"] == units[2] and out["units_of_interest"][0] == units[2]
    assert sorted(out["units_of_interest"]) == sorted(units)  # the rest stay as alternatives


async def test_a_unit_outside_the_shortlist_can_be_chosen_if_it_is_available(client):
    lead_id, units = await _qualified(client, units=1)
    other = (await client.post("/api/v1/property-units", json={
        "project_id": (await client.get("/api/v1/property-projects")).json()[0]["id"], "tower": "B", "floor": 9, "unit_number": "901",
        "configuration": "3BHK", "carpet_area": 900, "base_price": 9_000_000,
    })).json()["id"]
    deal = await _deal(client, lead_id)

    r = await _select(client, deal["id"], other)

    assert r.status_code == 200 and r.json()["deal"]["units_of_interest"][0] == other
    assert units[0] in r.json()["deal"]["units_of_interest"]


async def test_a_booked_unit_cannot_be_chosen(client):
    lead_id, units = await _qualified(client, units=2)
    deal = await _deal(client, lead_id)
    await client.patch(f"/api/v1/property-units/{units[1]}/availability", json={"availability_status": "Booked"})
    r = await _select(client, deal["id"], units[1])
    assert r.status_code == 409 and "Booked" in r.json()["detail"]["error"]["message"]


async def test_unknown_unit_and_unknown_deal(client):
    lead_id, units = await _qualified(client)
    deal = await _deal(client, lead_id)
    assert (await _select(client, deal["id"], str(ObjectId()))).status_code == 409
    assert (await _select(client, str(ObjectId()), units[0])).status_code == 404


async def test_the_visit_the_options_and_the_quotation_follow_the_new_unit(client):
    lead_id, units = await _qualified(client, units=2)
    deal = await _deal(client, lead_id)
    await client.post("/api/v1/site-visits/invitations", json={"lead_id": lead_id})
    visit = (await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "unit_id": units[0], "scheduled_at": "2030-01-15T05:30:00+00:00"})).json()

    r = await _select(client, deal["id"], units[1])

    assert r.status_code == 200
    assert (await client.get(f"/api/v1/site-visits/{visit['id']}")).json()["unit_id"] == units[1]
    # the next visit email names the new unit's project, and the agent quotes it
    from app.services.quotation_agent.service import confirmed_unit

    assert await confirmed_unit(app.state.test_db, await app.state.test_db.deals.find_one({"_id": ObjectId(deal["id"])})) == units[1]


async def test_a_visit_already_reviewed_keeps_its_unit_and_a_sent_quotation_is_flagged(client):
    lead_id, units = await _qualified(client, units=2)
    deal = await _deal(client, lead_id)
    visit = (await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "unit_id": units[0], "scheduled_at": "2030-01-15T05:30:00+00:00"})).json()
    await client.post(f"/api/v1/site-visits/{visit['id']}/site-head-review", json={"outcome": "loved"})
    await client.patch(f"/api/v1/site-visits/{visit['id']}/attendance", json={"attended": True})
    await client.post("/api/v1/quotations", json={"deal_id": deal["id"], "lead_id": lead_id, "unit_id": units[0], "base_price": 7_500_000})

    r = await _select(client, deal["id"], units[1])

    assert r.status_code == 200 and r.json()["quotation_stale"] is True
    assert (await client.get(f"/api/v1/site-visits/{visit['id']}")).json()["unit_id"] == units[0]  # that visit happened at the old unit


async def test_confirming_the_property_saves_it_like_the_email_choice_and_leaves_the_visit_for_after_the_quotation(client):
    lead_id, units = await _qualified(client, units=2)
    deal = await _deal(client, lead_id)

    r = await client.post(f"/api/v1/deals/{deal['id']}/confirm-unit", json={})

    assert r.status_code == 200 and r.json()["next"] == "quotation"
    assert r.json()["deal"]["confirmed_unit_id"] == deal["units_of_interest"][0]
    assert r.json()["deal"]["confirmed_unit_source"] == "manual"      # recorded: a person confirmed it
    invites = (await client.get("/api/v1/site-visits/invitations", params={"lead_id": lead_id})).json()
    assert invites == []                                              # no visit times yet: quotation comes first
    again = await client.post(f"/api/v1/deals/{deal['id']}/confirm-unit", json={})
    assert again.status_code == 200 and again.json()["selection_email"] in ("skipped:already_sent", "skipped:no_email")  # not mailed twice


async def test_confirming_after_a_visit_is_booked_does_not_start_another(client):
    lead_id, units = await _qualified(client)
    deal = await _deal(client, lead_id)
    await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "unit_id": units[0], "scheduled_at": "2030-01-15T05:30:00+00:00"})
    r = await client.post(f"/api/v1/deals/{deal['id']}/confirm-unit", json={"unit_id": units[0]})
    assert r.status_code == 200 and r.json()["next"] == "quotation"  # no second visit is started


async def test_confirming_still_confirms_when_the_lead_cannot_be_messaged(client):
    lead_id, units = await _qualified(client, consent=("call",))
    deal = await _deal(client, lead_id)
    r = await client.post(f"/api/v1/deals/{deal['id']}/confirm-unit", json={})
    assert r.status_code == 200 and r.json()["selection_email"].startswith("skipped") and r.json()["deal"]["confirmed_unit_id"]


async def test_there_is_nothing_to_confirm_without_a_property(client):
    lead_id, _ = await _qualified(client)
    deal = await _deal(client, lead_id)
    await app.state.test_db.deals.update_one({"_id": ObjectId(deal["id"])}, {"$set": {"units_of_interest": []}})
    assert (await client.post(f"/api/v1/deals/{deal['id']}/confirm-unit", json={})).status_code == 409
