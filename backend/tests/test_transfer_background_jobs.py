"""Tests for Human Escalation Transfer Background Jobs.
Phase 16 — Verifies that live telephony transfers remain responsive,
follow-up processing is asynchronous, and duplicate follow-ups are prevented.
"""
import pytest

from app.services.human_escalation.models import (
    EscalationReason,
    HumanEscalationRequest,
)
from app.services.human_escalation.service import HumanEscalationService
from app.services.jobs.dispatcher import JobDispatcher
from app.services.jobs.handlers import setup_default_job_handlers
from app.services.jobs.models import JobRequest, JobType
from app.services.telephony.provider import MockTelephonyTransferProvider


from app.services.jobs.dispatcher import set_job_dispatcher


@pytest.mark.asyncio
async def test_live_transfer_remains_responsive_with_async_followup():
    """Verify that requesting escalation executes the live transfer synchronously
    while enqueuing follow-up tasks without adding blocking delays.
    """
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    setup_default_job_handlers(dispatcher=dispatcher)
    set_job_dispatcher(dispatcher)

    try:
        tel_provider = MockTelephonyTransferProvider()
        esc_service = HumanEscalationService(telephony_provider=tel_provider)

        req = HumanEscalationRequest(
            reason=EscalationReason.COMPLEX_QUERY,
            session_id="session_live_transfer",
            call_id="call_sid_123",
            lead_id="lead_esc_1",
        )

        result = await esc_service.request_escalation(req)
        assert result.success is True
        assert result.status == "TRANSFERRED"
        assert len(tel_provider.transfers) == 1
        # Check that a background transfer follow-up job was dispatched
        assert dispatcher.telemetry.jobs_submitted >= 1
    finally:
        set_job_dispatcher(None)


@pytest.mark.asyncio
async def test_transfer_followup_idempotency():
    """Verify that duplicate transfer follow-up jobs are safely deduplicated."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    setup_default_job_handlers(dispatcher=dispatcher)

    idemp_key = "transfer_followup:session_esc_dup:complex_query"
    req1 = JobRequest(
        job_type=JobType.TRANSFER_FOLLOWUP,
        payload={"session_id": "session_esc_dup", "call_sid": "call_1"},
        idempotency_key=idemp_key,
    )
    res1 = await dispatcher.execute_job(req1)
    assert res1.success is True

    # Duplicate call
    req2 = JobRequest(
        job_type=JobType.TRANSFER_FOLLOWUP,
        payload={"session_id": "session_esc_dup", "call_sid": "call_1"},
        idempotency_key=idemp_key,
    )
    res2 = await dispatcher.execute_job(req2)
    assert res2.success is True
    # Should hit idempotency cache
    assert dispatcher.telemetry.jobs_succeeded == 1  # Not double incremented
