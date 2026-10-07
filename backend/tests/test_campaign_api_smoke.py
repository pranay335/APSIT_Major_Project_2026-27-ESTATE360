"""End-to-end smoke test through the actual FastAPI routes (not just the
service layer) — catches response_model / route-wiring mistakes that unit
tests calling service functions directly wouldn't catch."""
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


async def test_full_campaign_governed_lifecycle_via_api(client):
    parent_resp = await client.post("/api/v1/campaigns", json={
        "type": "parent", "name": "Launch", "source_type": "digital", "start_date": "2026-01-01",
    })
    assert parent_resp.status_code == 201
    parent_id = parent_resp.json()["id"]

    child_resp = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": parent_id, "name": "Instagram Ads",
        "source_type": "digital", "start_date": "2026-01-01", "budget": 1000,
        "expected_leads_target": 10,
    })
    assert child_resp.status_code == 201
    child_id = child_resp.json()["id"]
    assert child_resp.json()["status"] == "draft"

    # Cannot activate directly.
    bad = await client.post(f"/api/v1/campaigns/{child_id}/status", json={"status": "active"})
    assert bad.status_code == 400

    # A child can't enter approval until its parent has been approved.
    blocked = await client.post(f"/api/v1/campaigns/{child_id}/submit-for-approval", json={"actor": "Rahul"})
    assert blocked.status_code == 400
    assert blocked.json()["detail"]["error"]["code"] == "parent_not_approved"

    assert (await client.post(f"/api/v1/campaigns/{parent_id}/submit-for-approval", json={"actor": "Rahul"})).status_code == 200
    assert (await client.post(f"/api/v1/campaigns/{parent_id}/approve", json={"actor": "Manager", "comment": "go"})).status_code == 200

    submit = await client.post(f"/api/v1/campaigns/{child_id}/submit-for-approval", json={"actor": "Rahul"})
    assert submit.status_code == 200
    assert submit.json()["status"] == "pending_approval"

    approve = await client.post(f"/api/v1/campaigns/{child_id}/approve", json={"actor": "Manager", "comment": "go"})
    assert approve.status_code == 200
    assert approve.json()["status"] == "approved"

    activate = await client.post(f"/api/v1/campaigns/{child_id}/status", json={"status": "active"})
    assert activate.status_code == 200
    assert activate.json()["status"] == "active"

    # Create a lead attributed to the child campaign.
    lead_resp = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543210", "campaign_id": child_id, "channel": "webform",
    })
    assert lead_resp.status_code == 201

    for path in ("performance", "target-progress", "health", "funnel", "funnel-health", "acquisition", "leads", "attribution", "timeline", "intelligence"):
        resp = await client.get(f"/api/v1/campaigns/{child_id}/{path}")
        assert resp.status_code == 200, f"{path} failed: {resp.text}"

    channels = await client.get(f"/api/v1/campaigns/{parent_id}/channels")
    assert channels.status_code == 200
    assert len(channels.json()) == 1

    filtered_leads = await client.get("/api/v1/leads", params={"campaign_id": child_id})
    assert filtered_leads.status_code == 200
    assert len(filtered_leads.json()) == 1


async def test_parent_campaign_detail_endpoints_via_api(client):
    """Every endpoint the Parent Campaign Detail page calls must resolve
    successfully for a Parent id, exactly as they do for a Child."""
    parent_resp = await client.post("/api/v1/campaigns", json={
        "type": "parent", "name": "Digital Media", "source_type": "digital", "start_date": "2026-01-01",
    })
    parent_id = parent_resp.json()["id"]

    child_resp = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": parent_id, "name": "Instagram Ads",
        "source_type": "digital", "start_date": "2026-01-01", "budget": 1000,
    })
    child_id = child_resp.json()["id"]

    for path in (
        "performance", "target-progress", "health", "funnel", "funnel-health",
        "acquisition", "leads", "attribution", "timeline", "intelligence",
        "children", "channels",
    ):
        resp = await client.get(f"/api/v1/campaigns/{parent_id}/{path}")
        assert resp.status_code == 200, f"{path} failed: {resp.text}"

    children_json = await client.get(f"/api/v1/campaigns/{parent_id}/children")
    assert len(children_json.json()) == 1
    assert children_json.json()[0]["id"] == child_id
