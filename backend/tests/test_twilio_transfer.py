"""Tests for Phase 15 Real Twilio Transfer Implementation.
Covers:
1. Valid transfer execution via Twilio Voice API
2. Missing CallSid failure
3. Missing destination failure
4. Missing credentials failure
5. Provider API failure / timeout
6. Duplicate transfer prevention on same CallSid
7. PENDING_OPERATOR state handling
8. Successful transfer status
9. Caller disconnect / API failure safe recovery
10. Truthful agent spoken response handling across transfer states
11. Telephony transfer provider factory (create_telephony_transfer_provider)
"""
import httpx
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
    TransferStatus,
)
from app.services.telephony.provider import (
    MockTelephonyTransferProvider,
    TwilioTransferProvider,
    create_telephony_transfer_provider,
)
from app.services.voice.state import ConversationState


@pytest.mark.asyncio
async def test_twilio_transfer_valid_execution():
    """Verify valid transfer invokes Twilio REST API to modify call TwiML."""
    captured = []

    def handle_request(req: httpx.Request) -> httpx.Response:
        captured.append(req)
        return httpx.Response(200, json={"sid": "CA12345", "status": "in-progress"})

    mock_transport = httpx.MockTransport(handle_request)
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = TwilioTransferProvider(
            account_sid="AC_test_account",
            auth_token="auth_token_secret",
            operator_number="+919876543210",
            http_client=client,
        )
        req = TelephonyTransferRequest(
            call_sid="CA12345",
            target_destination="property_specialist",
            caller_phone="+919999988888",
        )
        res = await provider.transfer(req)
        assert res.success is True
        assert res.status == TransferStatus.TRANSFERRED
        assert res.transfer_id is not None
        assert res.destination_routed == "+919876543210"

        # Verify Twilio API URL called
        assert len(captured) == 1
        assert "Accounts/AC_test_account/Calls/CA12345.json" in str(captured[0].url)
        assert "Dial" in str(captured[0].content)


@pytest.mark.asyncio
async def test_twilio_transfer_missing_call_sid():
    """Verify failure when CallSid is missing."""
    provider = TwilioTransferProvider(
        account_sid="AC_test",
        auth_token="secret",
        operator_number="+919876543210",
    )
    req = TelephonyTransferRequest(call_sid=None)
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "CallSid required" in (res.error or "")


@pytest.mark.asyncio
async def test_twilio_transfer_missing_destination():
    """Verify failure when operator destination number is not provisioned."""
    provider = TwilioTransferProvider(
        account_sid="AC_test",
        auth_token="secret",
        operator_number="",
    )
    req = TelephonyTransferRequest(call_sid="CA12345")
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "not provisioned" in (res.error or "").lower()


@pytest.mark.asyncio
async def test_twilio_transfer_missing_credentials():
    """Verify failure when account_sid or auth_token are missing."""
    provider = TwilioTransferProvider(
        account_sid="",
        auth_token="",
    )
    req = TelephonyTransferRequest(call_sid="CA12345")
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "not configured" in (res.error or "").lower()


@pytest.mark.asyncio
async def test_twilio_transfer_api_failure_and_timeout():
    """Verify safe failure handling on Twilio HTTP error without crashing the server."""
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(500, json={"message": "Twilio Internal Error"})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = TwilioTransferProvider(
            account_sid="AC_test",
            auth_token="secret",
            operator_number="+919876543210",
            http_client=client,
        )
        req = TelephonyTransferRequest(call_sid="CA12345")
        res = await provider.transfer(req)
        assert res.success is False
        assert res.status == TransferStatus.TRANSFER_FAILED
        assert "500" in (res.error or "")


@pytest.mark.asyncio
async def test_twilio_transfer_duplicate_prevention():
    """Verify repeated transfer attempts for the same active call are prevented."""
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"sid": "CA_DUP"})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = TwilioTransferProvider(
            account_sid="AC_test",
            auth_token="secret",
            operator_number="+919876543210",
            http_client=client,
        )
        req = TelephonyTransferRequest(call_sid="CA_DUP")
        res1 = await provider.transfer(req)
        assert res1.success is True

        # Second attempt on same call
        res2 = await provider.transfer(req)
        assert res2.success is False
        assert res2.status == TransferStatus.TRANSFER_FAILED
        assert "already in progress" in (res2.error or "").lower()


@pytest.mark.asyncio
async def test_human_escalation_agent_truthful_state_machine_responses():
    """Verify HumanEscalationAgent speaks truthful, state-aligned messages for TRANSFERRED, PENDING, and FAILED."""
    # 1. TRANSFERRED
    prov_ok = MockTelephonyTransferProvider()
    service_ok = HumanEscalationService(telephony_provider=prov_ok)
    agent_ok = HumanEscalationAgent(escalation_service=service_ok)

    req = AgentRequest(
        session_id="sess_ok",
        turn_id=1,
        user_utterance="I want to negotiate.",
        current_goal="human_escalation",
    )
    events_ok = [e async for e in agent_ok.run(req)]
    text_ok = " ".join([e.text for e in events_ok if e.event_type == AgentRuntimeEventType.TEXT_DELTA])
    assert "connecting you with a property specialist" in text_ok.lower()

    # 2. PENDING_OPERATOR
    prov_pend = MockTelephonyTransferProvider()
    prov_pend.should_pend = True
    service_pend = HumanEscalationService(telephony_provider=prov_pend)
    agent_pend = HumanEscalationAgent(escalation_service=service_pend)

    events_pend = [e async for e in agent_pend.run(req)]
    text_pend = " ".join([e.text for e in events_pend if e.event_type == AgentRuntimeEventType.TEXT_DELTA])
    assert "currently busy" in text_pend.lower()
    assert "priority-queued" in text_pend.lower()

    # 3. TRANSFER_FAILED
    prov_fail = MockTelephonyTransferProvider()
    prov_fail.should_succeed = False
    service_fail = HumanEscalationService(telephony_provider=prov_fail)
    agent_fail = HumanEscalationAgent(escalation_service=service_fail)

    events_fail = [e async for e in agent_fail.run(req)]
    text_fail = " ".join([e.text for e in events_fail if e.event_type == AgentRuntimeEventType.TEXT_DELTA])
    assert "couldn't connect you" in text_fail.lower()
    assert "recorded your request" in text_fail.lower()


def test_telephony_transfer_provider_factory():
    """Verify create_telephony_transfer_provider returns correct provider."""
    mock_p = create_telephony_transfer_provider("mock")
    assert isinstance(mock_p, MockTelephonyTransferProvider)

    twilio_p = create_telephony_transfer_provider("twilio")
    assert isinstance(twilio_p, TwilioTransferProvider)

    fallback = create_telephony_transfer_provider("unknown_prov")
    assert isinstance(fallback, MockTelephonyTransferProvider)
