"""Tests for Phase 14 Telephony Transfer Provider Abstraction and Human Escalation Integration.
Covers:
1. transfer request
2. transfer success
3. transfer failure
4. provider unavailable
5. no false transfer success
6. TwilioTransferProvider unconfigured safe failure
7. HumanEscalationAgent truthful spoken response on transfer failure
"""
import pytest

from app.services.agent_runtime.agents.human_escalation import HumanEscalationAgent
from app.services.agent_runtime.models import AgentRequest
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.human_escalation.models import (
    EscalationPriority,
    EscalationReason,
    HumanEscalationRequest,
)
from app.services.human_escalation.service import HumanEscalationService
from app.services.telephony.models import (
    TelephonyTransferRequest,
    TelephonyTransferResult,
    TransferStatus,
)
from app.services.telephony.provider import (
    MockTelephonyTransferProvider,
    TwilioTransferProvider,
)
from app.services.voice.state import ConversationState


@pytest.mark.asyncio
async def test_telephony_transfer_request():
    """Verify TelephonyTransferRequest structure and default routing."""
    req = TelephonyTransferRequest(
        session_id="sess_123",
        call_sid="CA12345",
        target_destination="sales_negotiation_desk",
        caller_phone="+919876543210",
        reason="negotiation_request",
    )
    assert req.target_destination == "sales_negotiation_desk"
    assert req.call_sid == "CA12345"


@pytest.mark.asyncio
async def test_telephony_transfer_success():
    """Verify successful transfer via MockTelephonyTransferProvider."""
    provider = MockTelephonyTransferProvider()
    req = TelephonyTransferRequest(
        call_sid="CA_SUCCESS",
        target_destination="property_specialist",
    )
    res = await provider.transfer(req)
    assert res.success is True
    assert res.status == TransferStatus.TRANSFERRED
    assert res.transfer_id is not None
    assert len(provider.transfers) == 1


@pytest.mark.asyncio
async def test_telephony_transfer_failure():
    """Verify controlled failure handling when transfer provider encounters error."""
    provider = MockTelephonyTransferProvider()
    provider.should_succeed = False
    provider.failure_reason = "Operator queue full"

    req = TelephonyTransferRequest(
        call_sid="CA_FAIL",
        target_destination="property_specialist",
    )
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "Operator queue full" in (res.error or "")


@pytest.mark.asyncio
async def test_telephony_provider_pending():
    """Verify transfer provider enqueuing into PENDING_OPERATOR status."""
    provider = MockTelephonyTransferProvider()
    provider.should_pend = True

    req = TelephonyTransferRequest(
        call_sid="CA_PEND",
        target_destination="property_specialist",
    )
    res = await provider.transfer(req)
    assert res.success is True
    assert res.status == TransferStatus.PENDING_OPERATOR
    assert res.transfer_id is not None


@pytest.mark.asyncio
async def test_twilio_transfer_provider_safe_failure_when_unconfigured():
    """Verify TwilioTransferProvider safely fails when real credentials are absent."""
    provider = TwilioTransferProvider()
    req = TelephonyTransferRequest(
        call_sid="CA_UNCONFIG",
        target_destination="property_specialist",
    )
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "not configured" in (res.error or "").lower() or "not provisioned" in (res.error or "").lower()


@pytest.mark.asyncio
async def test_human_escalation_service_with_telephony_integration():
    """Verify HumanEscalationService correctly coordinates with telephony provider."""
    tel_provider = MockTelephonyTransferProvider()
    service = HumanEscalationService(telephony_provider=tel_provider)

    req = HumanEscalationRequest(
        lead_id="lead_esc_1",
        reason=EscalationReason.NEGOTIATION_REQUEST,
        priority=EscalationPriority.NORMAL,
        call_id="CA_ESC_1",
        session_id="stream_esc_1",
    )
    result = await service.request_escalation(req)
    assert result.success is True
    assert result.status == TransferStatus.TRANSFERRED.value
    assert result.metadata.get("telephony_success") is True
    assert result.metadata.get("telephony_transfer_id") is not None


@pytest.mark.asyncio
async def test_no_false_transfer_success_when_provider_fails():
    """Verify agent and service do NOT claim transfer success when provider fails."""
    tel_provider = MockTelephonyTransferProvider()
    tel_provider.should_succeed = False
    tel_provider.failure_reason = "No operators available"

    service = HumanEscalationService(telephony_provider=tel_provider)
    agent = HumanEscalationAgent(escalation_service=service)

    state = ConversationState(lead_id="lead_esc_fail", budget_max=5_000_000)
    req = AgentRequest(
        session_id="sess_esc_fail",
        turn_id=1,
        user_utterance="I want to negotiate the price.",
        conversation_state=state,
        current_goal="human_escalation",
    )

    events = []
    async for evt in agent.run(req):
        events.append(evt)

    # Verify agent emits truthful spoken response admitting failure
    spoken_deltas = [e.text for e in events if e.event_type == AgentRuntimeEventType.TEXT_DELTA]
    full_speech = " ".join(filter(None, spoken_deltas))
    assert "couldn't connect you" in full_speech.lower()
    assert "recorded your request" in full_speech.lower()
    assert "connected" not in full_speech.lower() or "couldn't connect" in full_speech.lower()

    # Verify transfer request event status reflects failure
    transfer_evts = [e for e in events if e.event_type == AgentRuntimeEventType.TRANSFER_REQUEST]
    assert len(transfer_evts) == 1
    assert transfer_evts[0].payload.get("status") == TransferStatus.TRANSFER_FAILED.value
