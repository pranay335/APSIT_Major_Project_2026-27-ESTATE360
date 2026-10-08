"""FR-INV-001: projects and units can be edited, and a unit nothing refers to can be deleted."""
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


async def _project(client, **extra) -> dict:
    body = {"name": "Sky Residency", "location": "Thane", "rera_registration_number": "P51700012345", **extra}
    return (await client.post("/api/v1/property-projects", json=body)).json()


async def _unit(client, project_id) -> dict:
    return (await client.post("/api/v1/property-units", json={
        "project_id": project_id, "tower": "A", "floor": 3, "unit_number": "301", "configuration": "2BHK",
        "carpet_area": 700, "base_price": 7_500_000, "amenities": ["Gym"],
    })).json()


# --- editing a project ---------------------------------------------------------------------------------

async def test_a_project_can_be_edited_including_its_rera_disclosure_text(client):
    p = await _project(client)
    r = await client.patch(f"/api/v1/property-projects/{p['id']}", json={
        "location": "Thane West", "rera_disclosure": "  Sky Residency is RERA registered.  ", "possession_date": "2027-12-31",
    })
    body = r.json()
    assert r.status_code == 200 and body["location"] == "Thane West" and body["name"] == "Sky Residency"
    assert body["rera_disclosure"] == "Sky Residency is RERA registered." and body["possession_date"] == "2027-12-31"
    assert body["rera_registration_number"] == "P51700012345"  # untouched


async def test_an_empty_string_clears_the_custom_disclosure(client):
    p = await _project(client, rera_disclosure="Custom wording")
    r = await client.patch(f"/api/v1/property-projects/{p['id']}", json={"rera_disclosure": ""})
    assert r.json()["rera_disclosure"] is None


async def test_the_rera_number_cannot_be_blanked_and_an_empty_edit_is_refused(client):
    p = await _project(client)
    assert (await client.patch(f"/api/v1/property-projects/{p['id']}", json={"rera_registration_number": ""})).status_code == 422
    empty = await client.patch(f"/api/v1/property-projects/{p['id']}", json={})
    assert empty.status_code == 400 and empty.json()["detail"]["error"]["code"] == "nothing_to_change"


async def test_editing_a_missing_project_is_a_404(client):
    for bad in (str(ObjectId()), "not-an-id"):
        r = await client.patch(f"/api/v1/property-projects/{bad}", json={"name": "X"})
        assert r.status_code == 404 and r.json()["detail"]["error"]["code"] == "not_found"


# --- editing a unit ------------------------------------------------------------------------------------

async def test_a_units_details_can_be_edited_without_touching_price_or_availability(client):
    unit = await _unit(client, (await _project(client))["id"])
    r = await client.patch(f"/api/v1/property-units/{unit['id']}/details", json={
        "tower": "B", "floor": 9, "configuration": "3BHK", "carpet_area": 950.5, "amenities": ["Gym", "Pool"], "facing": "East",
    })
    body = r.json()
    assert r.status_code == 200
    assert (body["tower"], body["floor"], body["configuration"], body["carpet_area"], body["facing"]) == ("B", 9, "3BHK", 950.5, "East")
    assert body["amenities"] == ["Gym", "Pool"] and body["unit_number"] == "301"
    assert body["base_price"] == 7_500_000 and len(body["price_history"]) == 1 and body["availability_status"] == "Available"


async def test_bad_unit_edits_are_refused(client):
    unit = await _unit(client, (await _project(client))["id"])
    url = f"/api/v1/property-units/{unit['id']}/details"
    assert (await client.patch(url, json={"carpet_area": 0})).status_code == 422
    assert (await client.patch(url, json={"configuration": "5BHK"})).status_code == 422
    assert (await client.patch(url, json={})).json()["detail"]["error"]["code"] == "nothing_to_change"
    assert (await client.patch(f"/api/v1/property-units/{ObjectId()}/details", json={"tower": "C"})).status_code == 404


# --- deleting a unit -----------------------------------------------------------------------------------

async def test_an_unused_unit_can_be_deleted(client):
    unit = await _unit(client, (await _project(client))["id"])
    assert (await client.delete(f"/api/v1/property-units/{unit['id']}")).status_code == 204
    assert (await client.get("/api/v1/property-units")).json() == []
    assert (await client.delete(f"/api/v1/property-units/{unit['id']}")).status_code == 404  # already gone


@pytest.mark.parametrize("collection, document", [
    ("deals", lambda uid: {"lead_id": ObjectId(), "stage": "Qualified", "units_of_interest": [str(uid)]}),
    ("quotations", lambda uid: {"lead_id": ObjectId(), "unit_id": uid}),
    ("bookings", lambda uid: {"lead_id": ObjectId(), "unit_id": uid}),
    ("site_visits", lambda uid: {"lead_id": ObjectId(), "unit_id": uid}),
])
async def test_a_unit_that_something_refers_to_is_not_deleted(client, db, collection, document):
    unit = await _unit(client, (await _project(client))["id"])
    await db[collection].insert_one(document(ObjectId(unit["id"])))

    r = await client.delete(f"/api/v1/property-units/{unit['id']}")

    assert r.status_code == 409 and r.json()["detail"]["error"]["code"] == "unit_in_use"
    assert "cannot be deleted" in r.json()["detail"]["error"]["message"]
    assert len((await client.get("/api/v1/property-units")).json()) == 1
