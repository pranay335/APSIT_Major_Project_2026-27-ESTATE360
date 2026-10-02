"""End-to-end smoke test through the actual FastAPI routes for Bookings —
catches response_model / route-wiring mistakes. Same pattern as
test_quotation_api_smoke.py.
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


async def _make_deal_and_unit_at_negotiation(client) -> tuple[str, str, str]:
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
    await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "QuotationSent"})
    await client.patch(f"/api/v1/deals/{deal_id}/stage", json={"stage": "QuotationApproved"})

    project_resp = await client.post("/api/v1/property-projects", json={
        "name": "Estate360 Heights", "location": "Thane West", "rera_registration_number": "P51700012345",
    })
    unit_resp = await client.post("/api/v1/property-units", json={
        "project_id": project_resp.json()["id"], "unit_number": "A-101", "carpet_area": 650,
        "configuration": "2BHK", "base_price": 7500000,
    })
    return lead_id, deal_id, unit_resp.json()["id"]


async def test_booking_and_payment_lifecycle_via_api(client):
    lead_id, deal_id, unit_id = await _make_deal_and_unit_at_negotiation(client)

    create_resp = await client.post("/api/v1/bookings", json={
        "deal_id": deal_id, "lead_id": lead_id, "unit_id": unit_id,
        "payment_plan_type": "DownPayment", "booking_amount_paid": 500000,
        "installments": [{"due_date": "2026-10-01", "amount_due": 7000000}],
    })
    assert create_resp.status_code == 201
    booking = create_resp.json()
    assert booking["dispatch_confirmed_by"] is None

    deal_after = await client.get(f"/api/v1/deals/{deal_id}")
    assert deal_after.json()["stage"] == "Booked"

    schedule_resp = await client.get(f"/api/v1/bookings/{booking['id']}/payment-schedule")
    assert schedule_resp.status_code == 200
    installment_id = schedule_resp.json()[0]["id"]

    payment_resp = await client.patch(
        f"/api/v1/bookings/{booking['id']}/payments/{installment_id}",
        json={"paid_amount": 7000000, "receipt_ref": "RCPT-001"},
    )
    assert payment_resp.status_code == 200
    assert payment_resp.json()["status"] == "Paid"

    confirm_resp = await client.post(f"/api/v1/bookings/{booking['id']}/confirm-dispatch", json={"confirmed_by": "Manager"})
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["dispatch_confirmed_by"] == "Manager"

    repeat_resp = await client.post(f"/api/v1/bookings/{booking['id']}/confirm-dispatch", json={"confirmed_by": "Manager"})
    assert repeat_resp.status_code == 400
