"""End-to-end smoke test through the actual FastAPI routes for
Quotations — catches response_model / route-wiring mistakes. Same
pattern as test_deal_api_smoke.py.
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


async def _make_deal_and_unit_at_site_visit_done(client) -> tuple[str, str, str]:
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
    for _ in range(3):
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    deal_id = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]["id"]

    await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "SiteVisitScheduled"})
    await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "SiteVisitCompleted"})

    project_resp = await client.post("/api/v1/property-projects", json={
        "name": "Estate360 Heights", "location": "Thane West", "rera_registration_number": "P51700012345",
    })
    unit_resp = await client.post("/api/v1/property-units", json={
        "project_id": project_resp.json()["id"], "unit_number": "A-101", "carpet_area": 650,
        "configuration": "2BHK", "base_price": 7500000,
    })
    return lead_id, deal_id, unit_resp.json()["id"]


async def test_quotation_lifecycle_via_api(client):
    lead_id, deal_id, unit_id = await _make_deal_and_unit_at_site_visit_done(client)

    create_resp = await client.post("/api/v1/quotations", json={
        "deal_id": deal_id, "lead_id": lead_id, "unit_id": unit_id, "base_price": 7500000,
    })
    assert create_resp.status_code == 201
    quotation = create_resp.json()
    assert quotation["status"] == "Sent"  # FR-QUO-004 — auto-dispatched, no discount
    assert quotation["human_approval_required"] is False

    deal_after = await client.get(f"/api/v1/deals/{deal_id}")
    assert deal_after.json()["stage"] == "QuotationSent"

    dispatch_resp = await client.post(f"/api/v1/quotations/{quotation['id']}/dispatch")
    assert dispatch_resp.status_code == 200
    assert dispatch_resp.json()["status"] == "Sent"

    list_resp = await client.get("/api/v1/quotations", params={"deal_id": deal_id})
    assert len(list_resp.json()) == 1

    # The buyer approving the sent quotation moves the deal to Quotation Approved.
    accept_resp = await client.post(f"/api/v1/quotations/{quotation['id']}/accept", json={})
    assert accept_resp.status_code == 200
    assert accept_resp.json()["status"] == "Accepted"
    assert (await client.get(f"/api/v1/deals/{deal_id}")).json()["stage"] == "QuotationApproved"


async def test_high_discount_quotation_blocks_dispatch_until_approved_via_api(client):
    lead_id, deal_id, unit_id = await _make_deal_and_unit_at_site_visit_done(client)

    create_resp = await client.post("/api/v1/quotations", json={
        "deal_id": deal_id, "lead_id": lead_id, "unit_id": unit_id, "base_price": 7500000, "discount_pct": 8,
    })
    quotation = create_resp.json()
    assert quotation["human_approval_required"] is True
    assert quotation["approval_ref"] is not None

    blocked = await client.post(f"/api/v1/quotations/{quotation['id']}/dispatch")
    assert blocked.status_code == 423
    assert blocked.json()["detail"]["error"]["code"] == "governance_blocked"

    # A quotation that hasn't been sent can't be approved by the buyer.
    not_sent = await client.post(f"/api/v1/quotations/{quotation['id']}/accept", json={})
    assert not_sent.status_code == 400
    assert not_sent.json()["detail"]["error"]["code"] == "not_sent"

    approve_resp = await client.post(f"/api/v1/quotations/{quotation['id']}/approve", json={"approver_id": "Manager"})
    assert approve_resp.status_code == 200
    assert approve_resp.json()["approved"] is True

    dispatched = await client.post(f"/api/v1/quotations/{quotation['id']}/dispatch")
    assert dispatched.status_code == 200
    assert dispatched.json()["status"] == "Sent"
