"""End-to-end smoke test through the actual FastAPI routes for the
Property Inventory + Matching endpoints — catches response_model / route-
wiring mistakes. Same pattern as test_campaign_api_smoke.py.
"""
import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app


@pytest.fixture
async def client():
    test_client = AsyncMongoMockClient()
    test_db = test_client["estate360_test"]
    original_get_db = mongo.get_db
    app.dependency_overrides[original_get_db] = lambda: test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_property_inventory_and_matching_via_api(client):
    project_resp = await client.post("/api/v1/property-projects", json={
        "name": "Estate360 Heights", "location": "Thane West", "rera_registration_number": "P51700012345",
    })
    assert project_resp.status_code == 201
    project_id = project_resp.json()["id"]

    unit_resp = await client.post("/api/v1/property-units", json={
        "project_id": project_id, "unit_number": "A-101", "carpet_area": 650,
        "configuration": "2BHK", "base_price": 7500000,
    })
    assert unit_resp.status_code == 201
    assert unit_resp.json()["project_name"] == "Estate360 Heights"
    assert unit_resp.json()["availability_status"] == "Available"

    units_list = await client.get("/api/v1/property-units", params={"configuration": "2BHK"})
    assert units_list.status_code == 200
    assert len(units_list.json()) == 1
    unit_id = unit_resp.json()["id"]

    # A Lead with no preferences yet -> no matches (not a guess).
    parent_resp = await client.post("/api/v1/campaigns", json={
        "type": "parent", "name": "Digital Media", "source_type": "digital", "start_date": "2026-01-01",
    })
    child_resp = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": parent_resp.json()["id"], "name": "Instagram Ads",
        "source_type": "digital", "start_date": "2026-01-01",
    })
    lead_resp = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543211", "campaign_id": child_resp.json()["id"], "channel": "webform",
    })
    lead_id = lead_resp.json()["id"]

    no_prefs_matches = await client.get(f"/api/v1/agent-runtime/leads/{lead_id}/matches")
    assert no_prefs_matches.status_code == 200
    assert no_prefs_matches.json() == []

    prefs_resp = await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={
        "budget_max": 8500000, "configuration_preference": "2BHK",
    })
    assert prefs_resp.status_code == 200
    assert prefs_resp.json()["customer_state"]["configuration_preference"] == "2BHK"

    matches_resp = await client.get(f"/api/v1/agent-runtime/leads/{lead_id}/matches")
    assert matches_resp.status_code == 200
    matches = matches_resp.json()
    assert len(matches) == 1
    assert matches[0]["project_name"] == "Estate360 Heights"

    price_resp = await client.patch(f"/api/v1/property-units/{unit_id}", json={"new_price": 7800000})
    assert price_resp.status_code == 200
    assert price_resp.json()["base_price"] == 7800000
    assert len(price_resp.json()["price_history"]) == 2

    availability_resp = await client.patch(f"/api/v1/property-units/{unit_id}/availability", json={"availability_status": "OnHold"})
    assert availability_resp.status_code == 200
    assert availability_resp.json()["availability_status"] == "OnHold"
