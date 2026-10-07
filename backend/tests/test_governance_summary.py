"""Tests for the Governance dashboard's summary aggregation
(get_summary()) — Testing_Strategy_V1.md §8. Stats must reflect the FULL
audit log, not just list_entries()'s 50-row page.
"""
from datetime import datetime, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.governance.audit_log import get_summary
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)
CONSENTED = {"call": {"granted": True}}


async def test_summary_is_all_zero_when_no_entries_exist(db):
    summary = await get_summary(db)

    assert summary.total_entries == 0
    assert summary.allowed_count == 0
    assert summary.blocked_count == 0
    assert summary.escalated_count == 0
    assert summary.pending_human_approval_count == 0
    assert summary.rule_failure_counts == []


async def test_summary_counts_decisions_and_rule_failures_correctly(db):
    allowed_req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-1",
        phone="+919876543210",
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )
    dnc_blocked_req = GovernanceCheckRequest(
        action_type=ActionType.OUTBOUND_CALL,
        proposed_by="QualificationAgent",
        lead_id="lead-2",
        phone="+919999900001",  # in MOCK_DNC_REGISTRY
        channel="call",
        scheduled_at=WITHIN_HOURS,
    )
    escalated_req = GovernanceCheckRequest(
        action_type=ActionType.DEAL_STAGE_CHANGE,
        proposed_by="AgentRuntime",
        deal_id="deal-1",
        deal_value=1_50_00_000,
    )

    await evaluate(db, allowed_req, consent=CONSENTED)
    await evaluate(db, dnc_blocked_req, consent=CONSENTED)
    await evaluate(db, escalated_req)

    summary = await get_summary(db)

    assert summary.total_entries == 3
    assert summary.allowed_count == 1
    assert summary.blocked_count == 1
    assert summary.escalated_count == 1
    assert summary.pending_human_approval_count == 1

    failure_by_rule = {f.rule: f.failure_count for f in summary.rule_failure_counts}
    assert failure_by_rule["dnc_check"] == 1
    assert failure_by_rule["high_value_deal_gate"] == 1
    # only failing checks are counted — consent/calling_hours passed on both calls
    assert "consent_check" not in failure_by_rule
