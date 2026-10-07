"""Autonomy scheduler: kill switch, caps, isolation, and the autonomous
follow-up loop (due → sent via the outbox with a reply link → lead responds
through the portal; exhausted → escalation)."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm
from app.services.scheduler import service as scheduler


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None  # templates only — no network
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _lead(client, *, name="Asha Rao", phone="9876543210", email="asha@example.com", consent=("whatsapp",)) -> str:
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": p.json()["id"], "name": "Instagram Ads", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": name, "phone": phone, "campaign_id": c.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    return lead_id


async def _nurture(client, lead_id, days=3):
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Nurturing", "actor": "t"})
    then = datetime.now(timezone.utc) - timedelta(days=days)
    await app.state.test_db.lead_stage_events.update_many({"lead_id": ObjectId(lead_id), "to_stage": "Nurturing"}, {"$set": {"at": then}})


async def _tick(client):
    return (await client.post("/api/v1/autonomy/tick")).json()


# --- kill switch ---------------------------------------------------------------------

async def test_status_starts_off_and_the_switch_toggles(client):
    st = (await client.get("/api/v1/autonomy/status")).json()
    assert st["enabled"] is False and st["interval_seconds"] == settings.estate360_scheduler_interval_seconds
    assert (await client.post("/api/v1/autonomy/toggle", json={"enabled": True})).json()["enabled"] is True
    assert (await client.post("/api/v1/autonomy/toggle", json={"enabled": False})).json()["enabled"] is False


async def test_a_scheduled_tick_does_nothing_while_switched_off(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    summary = await scheduler.run_tick(app.state.test_db, None)  # source=scheduler, switch off
    assert summary.ran is False and "switched off" in summary.skipped_reason
    assert await app.state.test_db.outbox.count_documents({}) == 0


async def test_a_manual_tick_runs_even_when_switched_off(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    summary = await _tick(client)
    assert summary["ran"] is True and summary["actions"] == {"follow_up_sent": 1}


async def test_switched_on_the_scheduled_tick_acts(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await client.post("/api/v1/autonomy/toggle", json={"enabled": True})
    summary = await scheduler.run_tick(app.state.test_db, None)
    assert summary.ran and summary.actions == {"follow_up_sent": 1}


# --- autonomous follow-up ----------------------------------------------------------------

async def test_a_due_follow_up_is_sent_through_the_outbox_with_a_reply_link(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _tick(client)

    out = (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()
    assert len(out) == 1 and out[0]["channel"] == "whatsapp" and out[0]["status"] == "simulated"
    assert "/p/" in out[0]["body"] and "Reply STOP to opt out." in out[0]["body"]
    fu = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}")).json()
    assert fu[0]["status"] == "sent" and fu[0]["sequence"] == 1


async def test_the_lead_answers_through_the_link_and_goes_back_into_the_pipeline(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _tick(client)
    body = (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()[0]["body"]
    token = re.search(r"/p/([\w-]+)", body).group(1)

    form = (await client.get(f"/api/v1/portal/{token}")).json()
    assert form["lead_first_name"] == "Asha" and form["fields"][0]["name"] == "choice"
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "interested"}})
    assert resp.status_code == 200
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"] == "Contacted"
    assert (await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "interested"}})).status_code == 410


async def test_stop_through_the_link_revokes_consent_and_closes_the_lead(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _tick(client)
    token = re.search(r"/p/([\w-]+)", (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()[0]["body"]).group(1)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "stop"}})
    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    assert lead["customer_state"]["stage"] == "Lost" and lead["consent"]["whatsapp"]["granted"] is False


async def test_nothing_is_sent_before_the_follow_up_is_due_or_twice(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id, days=0)
    assert (await _tick(client))["actions"] == {}
    await app.state.test_db.lead_stage_events.update_many({"lead_id": ObjectId(lead_id)}, {"$set": {"at": datetime.now(timezone.utc) - timedelta(days=3)}})
    assert (await _tick(client))["actions"] == {"follow_up_sent": 1}
    assert (await _tick(client))["actions"] == {}  # the next one isn't due for days
    assert await app.state.test_db.outbox.count_documents({}) == 1


async def test_a_lead_without_consent_is_left_alone(client):
    lead_id = await _lead(client, consent=())
    await _nurture(client, lead_id)
    assert (await _tick(client))["actions"] == {}
    assert await app.state.test_db.outbox.count_documents({}) == 0


async def test_email_is_used_only_when_there_is_an_address(client):
    lead_id = await _lead(client, email=None, consent=("email",))
    await _nurture(client, lead_id)
    assert (await _tick(client))["actions"] == {}  # email consent but no address → can't contact
    lead2 = await _lead(client, phone="9876500002", email="b@example.com", consent=("email",))
    await _nurture(client, lead2)
    assert (await _tick(client))["actions"] == {"follow_up_sent": 1}
    assert (await client.get("/api/v1/outbox", params={"lead_id": lead2})).json()[0]["channel"] == "email"


async def test_a_call_only_lead_is_left_for_a_person(client):
    lead_id = await _lead(client, consent=("call",))
    await _nurture(client, lead_id)
    assert (await _tick(client))["actions"] == {}


async def test_blocked_by_governance_leaves_no_stale_draft(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    # Revoke consent between the plan check and the send: simulate by revoking the channel
    # after the plan would pass — easiest is to make the DLT template unknown.
    from app.services.governance import mock_registries

    mock_registries.MOCK_DLT_TEMPLATE_REGISTRY.discard("nurture_followup_v1")
    try:
        assert (await _tick(client))["actions"] == {}
    finally:
        mock_registries.MOCK_DLT_TEMPLATE_REGISTRY.add("nurture_followup_v1")
    fu = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}")).json()
    assert [f["status"] for f in fu] == ["discarded"]
    assert (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()[0]["status"] == "blocked"


# --- exhaustion → escalation ---------------------------------------------------------------

async def _exhaust(client, lead_id):
    for _ in range(3):
        d = (await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force=true")).json()
        await client.post(f"/api/v1/follow-ups/{d['id']}/send")
        await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "no_response"})


async def test_after_the_cap_the_lead_is_escalated_once(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _exhaust(client, lead_id)

    assert (await _tick(client))["actions"] == {"follow_up_escalated": 1}
    assert (await _tick(client))["actions"] == {}  # not raised again
    items = (await client.get("/api/v1/inbox")).json()
    assert len(items) == 1 and items[0]["type"] == "followups_exhausted" and items[0]["lead_name"] == "Asha Rao"
    assert {o["key"] for o in items[0]["options"]} == {"mark_lost", "keep_nurturing"}


async def test_the_escalation_decision_acts_on_the_lead(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _exhaust(client, lead_id)
    await _tick(client)
    item = (await client.get("/api/v1/inbox")).json()[0]
    out = (await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "mark_lost"})).json()
    assert out["status"] == "resolved" and "Lost" in out["resolution"]
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"] == "Lost"


async def test_keep_nurturing_leaves_the_stage_and_does_not_re_escalate(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _exhaust(client, lead_id)
    await _tick(client)
    item = (await client.get("/api/v1/inbox")).json()[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "keep_nurturing"})
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"] == "Nurturing"
    assert (await _tick(client))["actions"] == {}
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 0}


# --- limits and isolation ---------------------------------------------------------------------

async def test_the_per_tick_cap_limits_actions(client, monkeypatch):
    monkeypatch.setattr(settings, "estate360_scheduler_max_actions_per_tick", 2)
    for i in range(4):
        lead_id = await _lead(client, name=f"Lead {i}", phone=f"98765000{i:02d}", email=f"l{i}@example.com")
        await _nurture(client, lead_id)
    assert (await _tick(client))["actions"] == {"follow_up_sent": 2}
    assert (await _tick(client))["actions"] == {"follow_up_sent": 2}  # the rest go next tick
    assert await app.state.test_db.outbox.count_documents({}) == 4


async def test_one_failing_lead_does_not_stop_the_tick(client, monkeypatch):
    first = await _lead(client, name="Bad Lead", phone="9876500011", email="bad@example.com")
    second = await _lead(client, name="Good Lead", phone="9876500012", email="good@example.com")
    for lid in (first, second):
        await _nurture(client, lid)

    real = scheduler.run_follow_up

    async def flaky(db, llm, lead_id, **kw):
        if lead_id == first:
            raise RuntimeError("boom")
        return await real(db, llm, lead_id, **kw)

    monkeypatch.setattr(scheduler, "run_follow_up", flaky)
    summary = await _tick(client)
    assert summary["actions"] == {"follow_up_sent": 1} and len(summary["errors"]) == 1 and "Bad Lead" in summary["errors"][0]


async def test_a_second_tick_cannot_overlap_a_running_one(client):
    async with scheduler._tick_lock:
        summary = await scheduler.run_tick(app.state.test_db, None, source="manual", ignore_switch=True)
    assert summary.ran is False and "already running" in summary.skipped_reason


async def test_closed_leads_are_never_touched(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Lost", "actor": "t"})
    summary = await _tick(client)
    assert summary["examined"] == 0 and summary["actions"] == {}


async def test_runs_are_audited_and_visible_in_status(client):
    lead_id = await _lead(client)
    await _nurture(client, lead_id)
    await _tick(client)
    runs = (await client.get("/api/v1/autonomy/runs")).json()
    assert runs[0]["actions"] == {"follow_up_sent": 1} and runs[0]["source"] == "manual"
    st = (await client.get("/api/v1/autonomy/status")).json()
    assert st["last_run"]["actions"] == {"follow_up_sent": 1} and st["last_tick_at"]


async def test_properties_are_matched_for_qualified_leads_without_units(client):
    """The other autonomous action: attach matching inventory to an open deal."""
    p = await client.post("/api/v1/property-projects", json={"name": "Sky", "location": "Thane", "rera_registration_number": "R1"})
    await client.post("/api/v1/property-units", json={
        "project_id": p.json()["id"], "tower": "A", "floor": 3, "unit_number": "301",
        "configuration": "2BHK", "carpet_area": 700, "base_price": 7500000,
    })
    lead_id = await _lead(client, consent=("call",))
    for _ in range(3):
        await client.post("/api/v1/agent-runtime/leads/%s/run-qualification-agent" % lead_id)
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()
    assert deal and not deal[0].get("units_of_interest")
    await app.state.test_db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.configuration_preference": "2BHK"}})
    summary = await _tick(client)
    assert summary["actions"] == {"match_properties": 1}
    assert (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]["units_of_interest"]
