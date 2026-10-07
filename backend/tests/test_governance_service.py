"""Integration-style tests for the Governance Service orchestration
(evaluate()) — Testing_Strategy_V1.md §8, against an in-memory Mongo double.

These are the highest-priority tests in the project per Security_Compliance_V1.md
§7.2 and Risk_Register_V1.md R-C1: a governance bypass here is the single
highest-consequence failure category in the system.
"""
from datetime import datetime, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)
OUTSIDE_HOURS = datetime(2026, 9, 3, 23, 0, tzinfo=timezone.utc)
CONSENTED = {"call": {"granted": True}}
NOT_CONSENTED = {"call": {"granted": False}}


async def test_call_allowed_when_all_hard_rules_pass(db):
    req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-1",
        phone="+919876543210",
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )
    decision = await evaluate(db, req, consent=CONSENTED)

    assert decision.decision == Decision.ALLOWED
    assert all(c.result for c in decision.rules_checked)


async def test_call_blocked_for_dnc_listed_number_no_override(db):
    """FR-GOV-001 — a DNC-listed number is blocked with no override path,
    even from a high-priority agent."""
    req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-2",
        phone="+919999900001",  # in MOCK_DNC_REGISTRY
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )
    decision = await evaluate(db, req, consent=CONSENTED)

    assert decision.decision == Decision.BLOCKED
    dnc_check = next(c for c in decision.rules_checked if c.rule == "dnc_check")
    assert dnc_check.result is False


async def test_call_blocked_outside_calling_hours_regardless_of_consent(db):
    """FR-GOV-002 — no configuration override; a fully-consented lead is
    still blocked if the call would be placed outside 09:00-21:00 IST."""
    req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-3",
        phone="+919876543210",
        channel="call",
        scheduled_at=OUTSIDE_HOURS,
    )
    decision = await evaluate(db, req, consent=CONSENTED)

    assert decision.decision == Decision.BLOCKED


async def test_call_blocked_without_consent(db):
    """FR-GOV-005 — absent consent blocks the action."""
    req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-4",
        phone="+919876543210",
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )
    decision = await evaluate(db, req, consent=NOT_CONSENTED)

    assert decision.decision == Decision.BLOCKED


async def test_high_value_deal_is_escalated_not_blocked(db):
    """FR-GOV-008 — a >₹1Cr deal requires manager review (Escalated), which
    is a different outcome than a hard block (e.g. DNC) — the action can
    still proceed once a human approves it."""
    req = GovernanceCheckRequest(
        action_type=ActionType.DEAL_STAGE_CHANGE,
        proposed_by="AgentRuntime",
        deal_id="deal-1",
        deal_value=1_50_00_000,
    )
    decision = await evaluate(db, req)

    assert decision.decision == Decision.ESCALATED
    assert decision.human_approval_required is True


async def test_every_evaluation_writes_an_audit_log_entry_regardless_of_outcome(db):
    """FR-GOV-009 — allowed, blocked, AND escalated actions are all logged."""
    allowed_req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-5",
        phone="+919876543210",
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )
    blocked_req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-6",
        phone="+919999900001",
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )

    await evaluate(db, allowed_req, consent=CONSENTED)
    await evaluate(db, blocked_req, consent=CONSENTED)

    count = await db.governance_audit_log.count_documents({})
    assert count == 2


async def test_whatsapp_send_blocked_for_unregistered_dlt_template(db):
    """FR-GOV-012 — a template not on the DLT registry is blocked."""
    req = GovernanceCheckRequest(
        action_type=ActionType.WHATSAPP_SEND,
        proposed_by="FollowUpAgent",
        lead_id="lead-7",
        channel="whatsapp",
        template_id="not_a_real_template",
    )
    decision = await evaluate(db, req, consent={"whatsapp": {"granted": True}})

    assert decision.decision == Decision.BLOCKED


async def test_site_visit_booking_blocked_outside_office_hours(db):
    """Tool Registry (Agent_Architecture_V1.md §4) — calendar.book_slot is
    Governance-gated on office hours, reusing check_calling_hours."""
    req = GovernanceCheckRequest(
        action_type=ActionType.SITE_VISIT_BOOKING,
        proposed_by="SiteVisitAgent",
        lead_id="lead-8",
        deal_id="deal-1",
        scheduled_at=OUTSIDE_HOURS,
    )
    decision = await evaluate(db, req)

    assert decision.decision == Decision.BLOCKED
    hours_check = next(c for c in decision.rules_checked if c.rule == "calling_hours")
    assert hours_check.result is False


async def test_site_visit_booking_allowed_within_office_hours(db):
    req = GovernanceCheckRequest(
        action_type=ActionType.SITE_VISIT_BOOKING,
        proposed_by="SiteVisitAgent",
        lead_id="lead-9",
        deal_id="deal-2",
        scheduled_at=WITHIN_HOURS,
    )
    decision = await evaluate(db, req)

    assert decision.decision == Decision.ALLOWED
