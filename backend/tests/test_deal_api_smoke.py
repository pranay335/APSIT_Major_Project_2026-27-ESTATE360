"""End-to-end smoke test through the actual FastAPI routes for Deals —
catches response_model / route-wiring mistakes. Same pattern as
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


async def _make_qualified_lead(client) -> str:
    parent_resp = await client.post("/api/v1/campaigns", json={
        "type": "parent", "name": "Digital Media", "source_type": "digital", "start_date": "2026-01-01",
    })
    child_resp = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": parent_resp.json()["id"], "name": "Instagram Ads",
        "source_type": "digital", "start_date": "2026-01-01",
    })
    lead_resp = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543210", "campaign_id": child_resp.json()["id"], "channel": "webform",
    })
    lead_id = lead_resp.json()["id"]

    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": True})
    for _ in range(3):  # New -> ContactAttempted -> Contacted -> Qualified
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    return lead_id


async def test_deal_lifecycle_via_api(client):
    lead_id = await _make_qualified_lead(client)

    deals_resp = await client.get("/api/v1/deals", params={"stage": "Qualified"})
    assert deals_resp.status_code == 200
    deals = deals_resp.json()
    assert len(deals) == 1
    deal_id = deals[0]["id"]
    assert deals[0]["lead_id"] == lead_id

    # An invalid jump (Qualified -> QuotationApproved) is rejected.
    bad = await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "QuotationApproved"})
    assert bad.status_code == 400

    ok = await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "SiteVisitScheduled"})
    assert ok.status_code == 200
    assert ok.json()["stage"] == "SiteVisitScheduled"

    value_resp = await client.patch(f"/api/v1/deals/{deal_id}/value", json={"deal_value": 15000000})
    assert value_resp.status_code == 200
    assert value_resp.json()["deal_value"] == 15000000

    stalled = await client.get("/api/v1/deals/stalled")
    assert stalled.status_code == 200
    assert stalled.json() == []

    detail = await client.get(f"/api/v1/deals/{deal_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == deal_id


async def test_high_value_deal_quotation_sent_is_governance_blocked_via_api(client):
    lead_id = await _make_qualified_lead(client)
    deal_id = (await client.get("/api/v1/deals", params={"stage": "Qualified"})).json()[0]["id"]

    await client.patch(f"/api/v1/deals/{deal_id}/value", json={"deal_value": 150000000})
    await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "SiteVisitScheduled"})
    await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "SiteVisitCompleted"})

    blocked = await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "QuotationSent"})
    assert blocked.status_code == 423
    assert blocked.json()["detail"]["error"]["code"] == "governance_blocked"
