"""Follow-up / Nurture Agent: cadence, consent-gated channel choice, guarded
LLM drafting with a template fallback, human send + audited governance, and
the response outcomes. Real routes, scripted fake LLM, no network.

Timing: leads get real "now" timestamps, so tests move the Nurturing entry
back in time instead of faking the clock. Only WhatsApp/email consent is used
so nothing depends on the 09:00-21:00 calling window.
"""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.followup.policy import (
    MAX_FOLLOW_UPS,
    OPT_OUT_LINE,
    choose_channel,
    delay_days,
    finalize_message,
    message_is_acceptable,
    template_message,
)
from app.services.followup.schemas import FollowUpChannel
from app.services.llm.client import LLMError, get_llm


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    async def complete_json(self, messages):
        self.calls.append(messages)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _nurturing_lead(client, *, channels=("whatsapp",), days_ago=0, phone="9876543210") -> str:
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": p.json()["id"], "name": "Instagram Ads", "source_type": "digital", "start_date": "2026-01-01",
    })
    lead = await client.post("/api/v1/leads", json={"name": "Asha Rao", "phone": phone, "campaign_id": c.json()["id"], "channel": "webform"})
    lead_id = lead.json()["id"]
    for ch in channels:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Nurturing", "actor": "t"})
    if days_ago:
        await _age_nurturing(lead_id, days_ago)
    return lead_id


async def _age_nurturing(lead_id: str, days: int):
    """Pretend the lead entered Nurturing `days` ago."""
    from bson import ObjectId

    db = app.state.test_db
    then = datetime.now(timezone.utc) - timedelta(days=days)
    await db.lead_stage_events.update_many({"lead_id": ObjectId(lead_id), "to_stage": "Nurturing"}, {"$set": {"at": then}})


def _use_llm(llm):
    app.dependency_overrides[get_llm] = lambda: llm


GOOD = {"subject": "Still looking, Asha?", "message": "Hi Asha, just checking in from Vastu Realty. Reply with a good time to chat."}


# --- pure policy ------------------------------------------------------------

def test_cadence_lengthens_with_each_touch_and_adapts_to_intent():
    assert [delay_days(i, None) for i in range(3)] == [2, 5, 10]
    assert delay_days(0, "call_back") < delay_days(0, None) < delay_days(0, "not_interested")
    assert delay_days(9, None) == 10  # never runs off the end of the table


def test_channel_prefers_the_leads_choice_only_if_consented():
    consent = {"whatsapp": {"granted": False}, "email": {"granted": True}, "call": {"granted": True}}
    assert choose_channel(consent, "whatsapp") == FollowUpChannel.EMAIL  # preferred isn't consented → first consented
    assert choose_channel(consent, "call") == FollowUpChannel.CALL
    assert choose_channel({}, "email") is None


@pytest.mark.parametrize("bad", [
    "Great offer just for you", "Only 2 units left!", "Starting at ₹80 lakh", "Get 5% off", "Hi [Name]", "We guarantee returns", "", "x" * 601,
])
def test_messages_that_quote_money_or_promise_things_are_rejected(bad):
    assert message_is_acceptable(bad) is False


def test_a_plain_message_is_accepted_and_opt_out_is_appended_once():
    assert message_is_acceptable(GOOD["message"])
    once = finalize_message(FollowUpChannel.WHATSAPP, GOOD["message"])
    assert once.endswith(OPT_OUT_LINE) and finalize_message(FollowUpChannel.WHATSAPP, once) == once
    assert OPT_OUT_LINE not in finalize_message(FollowUpChannel.CALL, "Call script")


def test_template_fallback_is_itself_acceptable():
    for ch in FollowUpChannel:
        subject, text = template_message(ch, first_name="Asha", topic="Instagram Ads", sequence=2)
        assert message_is_acceptable(text)
    assert template_message(FollowUpChannel.EMAIL, first_name="A", topic="", sequence=1)[0]


# --- plan ---------------------------------------------------------------------

async def test_plan_for_a_non_nurturing_lead_is_ineligible(client):
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    lead = (await client.post("/api/v1/leads", json={"name": "A", "phone": "9876543210", "campaign_id": c.json()["id"], "channel": "webform"})).json()
    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead['id']}/plan")).json()
    assert plan["eligible"] is False
    assert (await client.post(f"/api/v1/follow-ups/leads/{lead['id']}/draft")).status_code == 409


async def test_fresh_nurturing_lead_is_not_due_and_names_the_date(client):
    lead_id = await _nurturing_lead(client)
    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()
    assert plan["eligible"] and plan["due"] is False and plan["channel"] == "whatsapp"
    assert plan["touches_sent"] == 0 and "due" in plan["summary"]
    blocked = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft")
    assert blocked.status_code == 409 and blocked.json()["detail"]["error"]["code"] == "not_due_yet"


async def test_lead_becomes_due_after_the_delay(client):
    lead_id = await _nurturing_lead(client, days_ago=3)
    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()
    assert plan["due"] is True


async def test_no_consent_anywhere_blocks_followup(client):
    lead_id = await _nurturing_lead(client, channels=(), days_ago=5)
    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()
    assert plan["channel"] is None and "No consent" in plan["blocked_reason"]
    resp = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force=true")
    assert resp.status_code == 423 and resp.json()["detail"]["error"]["code"] == "governance_blocked"


# --- drafting -----------------------------------------------------------------

async def test_due_lead_gets_an_llm_draft_with_opt_out_line(client):
    lead_id = await _nurturing_lead(client, days_ago=3)
    llm = FakeLLM(GOOD)
    _use_llm(llm)
    resp = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft")
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "draft" and body["source"] == "llm" and body["sequence"] == 1 and body["channel"] == "whatsapp"
    assert body["message"].startswith("Hi Asha") and body["message"].endswith(OPT_OUT_LINE)
    assert "Instagram Ads" in llm.calls[0][0]["content"]  # context reaches the model


async def test_rule_breaking_llm_output_is_replaced_by_the_template(client):
    lead_id = await _nurturing_lead(client, days_ago=3)
    _use_llm(FakeLLM({"message": "Amazing offer! 10% discount, only 2 units left!"}))
    body = (await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft")).json()
    assert body["source"] == "template" and "discount" not in body["message"].lower()


async def test_followup_still_drafts_with_no_llm_or_a_failing_one(client):
    lead_id = await _nurturing_lead(client, days_ago=3)
    _use_llm(None)
    assert (await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft")).json()["source"] == "template"
    lead2 = await _nurturing_lead(client, days_ago=3, phone="9876500002")
    _use_llm(FakeLLM(LLMError("groq: HTTP 429")))
    assert (await client.post(f"/api/v1/follow-ups/leads/{lead2}/draft")).json()["source"] == "template"


async def test_force_skips_only_the_wait_and_only_one_draft_at_a_time(client):
    lead_id = await _nurturing_lead(client)  # not due
    _use_llm(None)
    forced = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force=true")
    assert forced.status_code == 201 and "early" in forced.json()["reason"]
    again = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force=true")
    assert again.status_code == 409 and again.json()["detail"]["error"]["code"] == "draft_pending"


async def test_call_channel_produces_a_script_without_opt_out_line(client):
    lead_id = await _nurturing_lead(client, channels=("call",), days_ago=3)
    _use_llm(None)
    body = (await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft")).json()
    assert body["channel"] == "call" and OPT_OUT_LINE not in body["message"]


# --- send / discard / response ---------------------------------------------------

async def _draft(client, lead_id, force=True):
    _use_llm(None)
    return (await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force={'true' if force else 'false'}")).json()


async def test_marking_sent_runs_audited_governance_and_advances_the_cadence(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    sent = await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    assert sent.status_code == 200 and sent.json()["status"] == "sent" and sent.json()["sent_at"]

    audit = (await client.get("/api/v1/governance/audit-log", params={"lead_id": lead_id})).json()
    assert any(e.get("action_type") == "whatsapp_send" for e in audit)

    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()
    assert plan["touches_sent"] == 1 and plan["pending_draft_id"] is None


async def test_consent_revoked_after_drafting_blocks_the_send(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "whatsapp", "granted": False})
    resp = await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    assert resp.status_code == 423
    assert (await client.get(f"/api/v1/follow-ups/leads/{lead_id}")).json()[0]["status"] == "draft"


async def test_a_sent_or_discarded_draft_cannot_be_sent_again(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    assert (await client.post(f"/api/v1/follow-ups/{d['id']}/discard")).json()["status"] == "discarded"
    assert (await client.post(f"/api/v1/follow-ups/{d['id']}/send")).status_code == 409
    assert (await client.post(f"/api/v1/follow-ups/{d['id']}/discard")).status_code == 409
    # discarding frees the lead for a new draft
    assert (await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force=true")).status_code == 201


async def test_response_requires_a_sent_followup_and_only_once(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    assert (await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "no_response"})).status_code == 409
    await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    assert (await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "no_response"})).status_code == 200
    assert (await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "interested"})).status_code == 409


async def test_interested_reply_puts_the_lead_back_in_the_pipeline(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    resp = await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "interested"})
    assert resp.json()["response_outcome"] == "interested"
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"] == "Contacted"
    history = (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()
    assert history[-1]["actor"] == "FollowUpAgent"


async def test_opt_out_revokes_that_channel_and_closes_the_lead(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "opt_out"})
    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    assert lead["customer_state"]["stage"] == "Lost" and lead["consent"]["whatsapp"]["granted"] is False


async def test_not_interested_or_silence_keeps_nurturing_and_counts_as_a_touch(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "not_interested"})
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"] == "Nurturing"
    assert (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()["touches_sent"] == 1


async def test_cap_is_enforced_after_the_maximum_follow_ups(client):
    lead_id = await _nurturing_lead(client)
    for _ in range(MAX_FOLLOW_UPS):
        d = await _draft(client, lead_id)
        await client.post(f"/api/v1/follow-ups/{d['id']}/send")
        await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "no_response"})
    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()
    assert plan["exhausted"] is True and "Lost" in plan["summary"]
    resp = await client.post(f"/api/v1/follow-ups/leads/{lead_id}/draft?force=true")
    assert resp.status_code == 409 and resp.json()["detail"]["error"]["code"] == "follow_ups_exhausted"


async def test_follow_ups_from_an_earlier_nurturing_spell_do_not_count(client):
    lead_id = await _nurturing_lead(client)
    d = await _draft(client, lead_id)
    await client.post(f"/api/v1/follow-ups/{d['id']}/send")
    await client.post(f"/api/v1/follow-ups/{d['id']}/response", json={"outcome": "interested"})  # → Contacted
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Nurturing", "actor": "t"})  # second spell
    plan = (await client.get(f"/api/v1/follow-ups/leads/{lead_id}/plan")).json()
    assert plan["touches_sent"] == 0 and plan["exhausted"] is False


async def test_unknown_ids_are_404(client):
    assert (await client.get("/api/v1/follow-ups/leads/64b000000000000000000000/plan")).status_code == 404
    assert (await client.post("/api/v1/follow-ups/64b000000000000000000000/send")).status_code == 404
    assert (await client.post("/api/v1/follow-ups/not-an-id/discard")).status_code == 404


# --- orchestrator integration ------------------------------------------------------

@pytest.fixture
def real_clock(monkeypatch):
    """The suite pins the orchestrator to noon IST so calling-hours checks pass;
    follow-up cadence is measured from real timestamps, so use the real clock."""
    from app.services.orchestrator import service as orchestrator_service

    monkeypatch.setattr(orchestrator_service, "datetime", datetime)


async def test_orchestrator_drafts_a_due_followup_and_then_hands_the_review_to_a_person(client, real_clock):
    lead_id = await _nurturing_lead(client, days_ago=3)
    _use_llm(FakeLLM(GOOD))
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "executed" and run["decision"]["action"] == "follow_up"
    assert run["decision"]["agent"] == "Follow-up Agent" and "drafted" in run["message"]

    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "review_follow_up_draft" and nxt["auto_executable"] is False


async def test_orchestrator_will_not_draft_when_the_lead_has_no_consent(client, real_clock):
    lead_id = await _nurturing_lead(client, channels=(), days_ago=5)
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "blocked" and run["decision"]["governance_ok"] is False
    assert await app.state.test_db.follow_ups.count_documents({}) == 0
