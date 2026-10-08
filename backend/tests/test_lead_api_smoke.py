"""End-to-end smoke test through the actual FastAPI routes for Lead
creation's auto-dispatch of the Qualification Agent (Agent_Architecture_V1.md
§2 — "Invoked By: Runtime, on lead.created"). Same pattern as
test_campaign_api_smoke.py.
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


async def _make_child_campaign(client) -> str:
    parent_resp = await client.post("/api/v1/campaigns", json={
        "type": "parent", "name": "Digital Media", "source_type": "digital", "start_date": "2026-01-01",
    })
    child_resp = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": parent_resp.json()["id"], "name": "Instagram Ads",
        "source_type": "digital", "start_date": "2026-01-01",
    })
    return child_resp.json()["id"]


async def test_creating_a_lead_auto_dispatches_a_blocked_qualification_call(client):
    """A brand-new Lead has no consent yet, so the auto-dispatched
    Qualification Agent run must come back BLOCKED — the API response
    itself is unaffected (still 201, still the created Lead)."""
    child_id = await _make_child_campaign(client)

    lead_resp = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543210", "campaign_id": child_id, "channel": "webform",
    })
    assert lead_resp.status_code == 201
    lead_id = lead_resp.json()["id"]

    records_resp = await client.get(f"/api/v1/agent-runtime/leads/{lead_id}/call-records")
    assert records_resp.status_code == 200
    records = records_resp.json()
    assert len(records) == 1
    assert records[0]["outcome"] == "blocked_by_governance"
    assert records[0]["governance_decision"] == "Blocked"


async def test_a_repeat_touchpoint_does_not_re_dispatch_the_qualification_agent(client):
    """A second inquiry from the same phone number is deduplicated into a
    Pre-Lead on the existing Lead (FR-LEAD-002) — it must not trigger a
    second auto-dispatch."""
    child_id = await _make_child_campaign(client)

    first = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543210", "campaign_id": child_id, "channel": "webform",
    })
    lead_id = first.json()["id"]

    second = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543210", "campaign_id": child_id, "channel": "call",
    })
    assert second.status_code == 201
    assert second.json()["id"] == lead_id  # deduplicated onto the same Lead

    records_resp = await client.get(f"/api/v1/agent-runtime/leads/{lead_id}/call-records")
    assert len(records_resp.json()) == 1  # only from the first creation, not the repeat touchpoint


async def test_a_single_lead_reports_its_touchpoint_count(client):
    """The lead page's Attribution card reads pre_lead_count from GET /leads/{id}; it must match the contact history."""
    child_id = await _make_child_campaign(client)
    lead = (await client.post("/api/v1/leads", json={"name": "Asha Rao", "phone": "9876500123", "campaign_id": child_id, "channel": "webform"})).json()
    assert (await client.get(f"/api/v1/leads/{lead['id']}")).json()["pre_lead_count"] == 1
