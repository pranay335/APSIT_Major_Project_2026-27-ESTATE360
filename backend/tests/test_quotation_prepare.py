"""A person prepares and sends the quotation themselves after a site visit — even when the visit was
marked attended by hand (no review, so the agent would not have drafted one on its own)."""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm

UTC = timezone.utc
_n = [0]


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _attended_by_hand(client, *, consent=("call", "whatsapp"), email=None, units=1):
    """Visit marked 'attended' with one click — stage Site Visit Completed, no review, no outcome."""
    _n[0] += 1
    p = await client.post("/api/v1/property-projects", json={"name": "Sky Gardens", "location": "Thane", "rera_registration_number": f"R{_n[0]}"})
    unit_ids = []
    for i in range(units):
        u = await client.post("/api/v1/property-units", json={
            "project_id": p.json()["id"], "tower": "A", "floor": 3 + i, "unit_number": f"30{i + 1}",
            "configuration": "2BHK", "carpet_area": 700, "base_price": 7_500_000 + i * 100_000,
        })
        unit_ids.append(u.json()["id"])
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": f"98770{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    for _ in range(3):
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    when = (datetime.now(UTC) + timedelta(days=1)).replace(hour=5, minute=30, second=0, microsecond=0)
    visit = (await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "scheduled_at": when.isoformat()})).json()
    await client.patch(f"/api/v1/site-visits/{visit['id']}/attendance", json={"attended": True})
    return lead_id, unit_ids


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def _quotes(client, lead_id):
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    return (await client.get("/api/v1/quotations", params={"deal_id": deal["id"]})).json()


async def _outbox(client, lead_id):
    return (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()


async def test_the_agent_alone_does_nothing_after_a_visit_marked_attended_by_hand(client):
    """The gap this closes: no review → no 'positive' outcome → nothing is drafted on its own."""
    lead_id, _ = await _attended_by_hand(client)
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    from app.services.quotation_agent.service import run_autonomous

    assert await run_autonomous(app.state.test_db, None, lead_id) == "skipped:visit_not_positive"


async def test_a_person_can_prepare_and_send_the_quotation_in_one_click(client):
    lead_id, units = await _attended_by_hand(client)

    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "discount_pct": 2})

    assert r.status_code == 201 and r.json()["result"] == "delivered", r.text
    assert await _stage(client, lead_id) == "QuotationSent"
    [q] = await _quotes(client, lead_id)
    assert q["status"] == "Sent" and q["has_pdf"] and q["discount_pct"] == 2 and q["unit_id"] == units[0] and q["delivered_at"]
    assert any("quotation" in m["body"].lower() for m in await _outbox(client, lead_id))
    open_items = [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "quotation_confirm"]
    assert open_items == []  # the Inbox item was closed by the same click


async def test_a_draft_can_be_left_for_review_instead(client):
    lead_id, _ = await _attended_by_hand(client)

    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "send_now": False})

    assert r.status_code == 201 and r.json()["result"] == "drafted"
    assert await _stage(client, lead_id) == "SiteVisitCompleted"  # nothing sent, stage unchanged
    [q] = await _quotes(client, lead_id)
    assert q["awaiting_confirmation"] is True
    assert [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "quotation_confirm"]


async def test_a_chosen_unit_is_the_one_quoted(client):
    lead_id, units = await _attended_by_hand(client, units=2)
    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "unit_id": units[1], "send_now": False})
    assert r.status_code == 201
    assert (await _quotes(client, lead_id))[0]["unit_id"] == units[1]


async def test_a_second_prepare_is_refused_while_one_waits_for_confirmation(client):
    lead_id, _ = await _attended_by_hand(client)
    await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "send_now": False})
    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id})
    assert r.status_code == 409 and "already waiting" in r.json()["detail"]["error"]["message"]


async def test_sending_is_refused_when_the_lead_cannot_be_reached_but_a_draft_is_fine(client):
    lead_id, _ = await _attended_by_hand(client, consent=("call",))
    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id})
    assert r.status_code == 409 and "WhatsApp or email" in r.json()["detail"]["error"]["message"]
    assert await _quotes(client, lead_id) == []  # nothing half-created
    assert (await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "send_now": False})).status_code == 201


async def test_it_is_refused_before_the_visit_is_completed_and_for_a_bad_discount(client):
    lead_id, _ = await _attended_by_hand(client)
    assert (await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "discount_pct": 150})).status_code == 409

    _n[0] += 1
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P2", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C2", "source_type": "digital", "start_date": "2026-01-01"})
    fresh = (await client.post("/api/v1/leads", json={"name": "Raj", "phone": f"98771{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"})).json()["id"]
    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": fresh})
    assert r.status_code == 409 and "site visit is completed" in r.json()["detail"]["error"]["message"]


async def test_a_discount_above_the_limit_is_approved_by_the_same_click_and_still_goes_out(client):
    lead_id, _ = await _attended_by_hand(client)
    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "discount_pct": 9})
    assert r.status_code == 201 and r.json()["result"] == "delivered"
    [q] = await _quotes(client, lead_id)
    assert q["human_approval_required"] is True and q["approved"] is True
