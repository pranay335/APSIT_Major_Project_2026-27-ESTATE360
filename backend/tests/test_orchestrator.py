"""Orchestrator: closed action set, one action per lead, governance dry run,
auto-execution only where safe, and an audit row per run."""
import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.followup.schemas import FollowUpChannel, FollowUpPlan
from app.services.lead.schemas import LeadStage
from app.services.orchestrator.schemas import Action
from app.services.orchestrator.service import choose_action

S = LeadStage


def _plan(**over):
    base = dict(
        eligible=True, stage="Nurturing", touches_sent=0, max_touches=3, exhausted=False,
        due=True, channel=FollowUpChannel.WHATSAPP, summary="Follow-up #1 is due now, by whatsapp.",
    )
    base.update(over)
    return FollowUpPlan(**base)


def _ctx(stage, **over):
    base = dict(
        stage=stage, has_deal=True, deal_has_units=True, has_preference=True, match_count=2,
        pending_manager_approval=False, followup=_plan(),
    )
    base.update(over)
    return base


# --- pure policy ----------------------------------------------------------

@pytest.mark.parametrize(
    "stage, expected",
    [
        (S.NEW, Action.QUALIFY),
        (S.CONTACT_ATTEMPTED, Action.QUALIFY),
        (S.CONTACTED, Action.QUALIFY),
        (S.QUALIFIED, Action.SCHEDULE_SITE_VISIT),
        (S.SITE_VISIT_SCHEDULED, Action.RECORD_VISIT_OUTCOME),
        (S.SITE_VISIT_COMPLETED, Action.SEND_QUOTATION),
        (S.QUOTATION_SENT, Action.SCHEDULE_SITE_VISIT),  # quotation-first: the visit is offered next
        (S.QUOTATION_APPROVED, Action.CREATE_BOOKING),
        (S.BOOKED, Action.COLLECT_PAYMENT),
        (S.NURTURING, Action.FOLLOW_UP),
        (S.WON, Action.NO_ACTION),
        (S.LOST, Action.NO_ACTION),
    ],
)
def test_every_stage_maps_to_one_action_with_a_reason(stage, expected):
    action, reason = choose_action(_ctx(stage))
    assert action == expected and reason


def test_every_lifecycle_stage_is_covered():
    for stage in LeadStage:
        action, _ = choose_action(_ctx(stage))
        assert isinstance(action, Action)


def test_a_chosen_home_is_quoted_before_any_visit_is_offered():
    action, reason = choose_action(_ctx(S.QUALIFIED, quotation={"home_chosen": True, "quoted": False}))
    assert action == Action.SEND_QUOTATION and "quote" in reason.lower()


def test_a_quotation_waiting_for_a_person_comes_before_the_visit():
    action, _ = choose_action(_ctx(S.QUALIFIED, quotation={"pending_confirmation": True, "home_chosen": True}))
    assert action == Action.CONFIRM_QUOTATION


def test_once_quoted_the_visit_is_offered_then_the_buyer_is_awaited():
    assert choose_action(_ctx(S.QUOTATION_SENT, visit={"started": False}))[0] == Action.SCHEDULE_SITE_VISIT
    assert choose_action(_ctx(S.QUOTATION_SENT, visit={"pending_invitation": True, "started": True}))[0] == Action.NO_ACTION
    assert choose_action(_ctx(S.QUOTATION_SENT, visit={"started": True}))[0] == Action.AWAIT_BUYER_APPROVAL


def test_after_the_visit_the_lead_holding_only_the_estimate_is_sent_a_final_quotation():
    action, reason = choose_action(_ctx(S.SITE_VISIT_COMPLETED, quotation={"quoted": True, "has_final": False}))
    assert action == Action.SEND_QUOTATION and "final quotation" in reason


def test_once_the_final_quotation_is_out_the_buyer_is_awaited_and_a_waiting_draft_comes_first():
    assert choose_action(_ctx(S.SITE_VISIT_COMPLETED, quotation={"quoted": True, "has_final": True}))[0] == Action.AWAIT_BUYER_APPROVAL
    action, reason = choose_action(_ctx(S.SITE_VISIT_COMPLETED, quotation={"quoted": True, "pending_confirmation": True}))
    assert action == Action.CONFIRM_QUOTATION and "final" in reason


def test_qualified_without_attached_units_matches_properties_first():
    action, reason = choose_action(_ctx(S.QUALIFIED, deal_has_units=False, match_count=3))
    assert action == Action.MATCH_PROPERTIES and "3 unit" in reason


def test_qualified_with_no_preferences_goes_back_to_qualification():
    action, _ = choose_action(_ctx(S.QUALIFIED, deal_has_units=False, has_preference=False, match_count=0))
    assert action == Action.QUALIFY


def test_qualified_with_preferences_but_no_inventory_waits():
    action, _ = choose_action(_ctx(S.QUALIFIED, deal_has_units=False, match_count=0))
    assert action == Action.NO_ACTION


def test_nurturing_with_a_pending_draft_goes_to_a_person_to_review():
    action, _ = choose_action(_ctx(S.NURTURING, followup=_plan(pending_draft_id="abc")))
    assert action == Action.REVIEW_FOLLOW_UP_DRAFT


def test_nurturing_not_yet_due_waits():
    action, reason = choose_action(_ctx(S.NURTURING, followup=_plan(due=False, summary="Follow-up #1 is due 12 Oct 2026, by call.")))
    assert action == Action.NO_ACTION and "due 12 Oct" in reason


def test_nurturing_with_all_follow_ups_sent_stops():
    action, reason = choose_action(_ctx(S.NURTURING, followup=_plan(exhausted=True, touches_sent=3, summary="All 3 follow-ups sent")))
    assert action == Action.NO_ACTION and "All 3" in reason


def test_quotation_waiting_on_manager_is_escalated_not_awaited():
    action, _ = choose_action(_ctx(S.QUOTATION_SENT, pending_manager_approval=True))
    assert action == Action.ESCALATE_TO_MANAGER


# --- API ------------------------------------------------------------------

@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _lead(client, *, consent=True) -> str:
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01",
    })
    lead = await client.post("/api/v1/leads", json={"name": "Asha", "phone": "9876543210", "campaign_id": c.json()["id"], "channel": "webform"})
    lead_id = lead.json()["id"]
    if consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": True})
    return lead_id


async def test_new_lead_with_consent_is_routed_to_qualification_and_is_auto_executable(client):
    lead_id = await _lead(client)
    body = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert body["action"] == "qualify" and body["agent"] == "Qualification Agent"
    assert body["auto_executable"] is True and body["governance_ok"] is True
    assert {c["rule"] for c in body["governance"]} == {"dnc_check", "calling_hours", "consent_check"}


async def test_next_action_is_a_dry_run_that_writes_nothing(client):
    lead_id = await _lead(client)
    db = app.state.test_db
    before = await db.audit_log.count_documents({}) if "audit_log" in await db.list_collection_names() else 0
    await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")
    assert await db.conversations.count_documents({}) == 0
    assert await db.orchestrator_runs.count_documents({}) == 0
    after = await db.audit_log.count_documents({}) if "audit_log" in await db.list_collection_names() else 0
    assert after == before


async def test_missing_consent_makes_it_blocked_and_run_does_not_start_a_call(client):
    lead_id = await _lead(client, consent=False)
    body = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert body["action"] == "qualify" and body["governance_ok"] is False and body["auto_executable"] is False
    assert "consent_check" in body["blocked_reason"]

    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "blocked"
    assert await app.state.test_db.conversations.count_documents({}) == 0


async def test_run_opens_a_governed_conversation_then_refuses_a_second(client):
    lead_id = await _lead(client)
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "executed" and run["conversation_id"]

    conv = (await client.get(f"/api/v1/conversations/{run['conversation_id']}")).json()
    assert conv["status"] == "active" and conv["governance_decision"] == "Allowed"

    again = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert again["status"] == "nothing_to_do"


async def test_every_run_is_audited(client):
    lead_id = await _lead(client)
    await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")
    rows = [r async for r in app.state.test_db.orchestrator_runs.find({})]
    assert len(rows) == 1 and rows[0]["action"] == "qualify" and rows[0]["status"] == "executed"


async def test_freshly_nurtured_lead_is_not_followed_up_yet(client):
    lead_id = await _lead(client)
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Nurturing", "actor": "t"})
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["decision"]["action"] == "no_action" and run["status"] == "nothing_to_do"
    assert "due" in run["message"]
    assert await app.state.test_db.follow_ups.count_documents({}) == 0


async def test_lost_lead_has_nothing_to_do(client):
    lead_id = await _lead(client)
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Lost", "actor": "t"})
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "nothing_to_do"


async def test_unknown_lead_is_404(client):
    assert (await client.get("/api/v1/orchestrator/leads/64b000000000000000000000/next-action")).status_code == 404
    assert (await client.post("/api/v1/orchestrator/leads/64b000000000000000000000/run")).status_code == 404
