"""End-to-end smoke test through the actual FastAPI routes for Site
Visits — catches response_model / route-wiring mistakes. Same pattern as
test_deal_api_smoke.py.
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


async def _make_qualified_lead_and_deal(client) -> tuple[str, str]:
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
    return lead_id, deal_id


async def test_site_visit_lifecycle_via_api(client):
    lead_id, deal_id = await _make_qualified_lead_and_deal(client)

    book_resp = await client.post("/api/v1/site-visits", json={
        "lead_id": lead_id, "deal_id": deal_id, "scheduled_at": "2026-09-03T14:00:00Z",
    })
    assert book_resp.status_code == 201
    visit_id = book_resp.json()["id"]
    assert book_resp.json()["attended"] is None

    deal_resp = await client.get(f"/api/v1/deals/{deal_id}")
    assert deal_resp.json()["stage"] == "SiteVisitScheduled"

    list_resp = await client.get("/api/v1/site-visits", params={"lead_id": lead_id})
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    attendance_resp = await client.patch(f"/api/v1/site-visits/{visit_id}/attendance", json={"attended": True})
    assert attendance_resp.status_code == 200
    assert attendance_resp.json()["attended"] is True

    deal_after = await client.get(f"/api/v1/deals/{deal_id}")
    assert deal_after.json()["stage"] == "SiteVisitCompleted"

    feedback_resp = await client.patch(f"/api/v1/site-visits/{visit_id}/feedback", json={
        "feedback": {"sentiment": "positive", "interest_level": "high", "objections_raised": []},
    })
    assert feedback_resp.status_code == 200
    assert feedback_resp.json()["feedback"]["sentiment"] == "positive"


async def test_booking_outside_office_hours_returns_423_via_api(client):
    lead_id, deal_id = await _make_qualified_lead_and_deal(client)

    resp = await client.post("/api/v1/site-visits", json={
        "lead_id": lead_id, "deal_id": deal_id, "scheduled_at": "2026-09-03T23:00:00Z",
    })
    assert resp.status_code == 423
    assert resp.json()["detail"]["error"]["code"] == "governance_blocked"
