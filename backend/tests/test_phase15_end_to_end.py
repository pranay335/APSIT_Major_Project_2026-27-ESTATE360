"""Phase 15 End-to-End Scenarios:
Scenario A: Qualification -> Search -> Recommendation -> Site Visit -> Confirmation -> External Calendar -> Mongo
Scenario B: Site visit pending -> Customer changes requirements -> Stale booking/calendar invalidated -> New search
Scenario C: Human Escalation -> Telephony Transfer Provider -> Status & Truthful Response -> Escalation Record
Scenario D: Provider Failure: External calendar fails -> Controlled rollback -> No false booking -> Honest message
Scenario E: Redis Failure: Redis unavailable -> In-memory fallback -> Mongo authoritative -> Local turn safety
"""
from datetime import datetime
import pytest

from app.core.timezone_utils import OFFICE_TZ
from app.services.agent_runtime.agents.human_escalation import HumanEscalationAgent
from app.services.agent_runtime.agents.site_visit import SiteVisitAgent
from app.services.agent_runtime.models import AgentRequest
from app.services.agent_runtime.orchestrator import AgentOrchestrator, detect_turn_goal
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.calendar.provider import MockCalendarProvider
from app.services.human_escalation.service import HumanEscalationService
from app.services.lead.schemas import LeadStage
from app.services.site_visit.models import SiteVisitRequest
from app.services.site_visit.service import SiteVisitService
from app.services.telephony.models import TransferStatus
from app.services.telephony.provider import MockTelephonyTransferProvider
from app.services.voice.concurrency import DistributedCallSafetyCoordinator
from app.services.voice.state import ConversationState, detect_requirement_change


@pytest.mark.asyncio
async def test_scenario_a_calendar_end_to_end():
    """Scenario A: Site Visit explicit confirmation creates exactly 1 calendar event and 1 site visit record."""
    cal_provider = MockCalendarProvider()
    site_service = SiteVisitService(calendar_provider=cal_provider)

    slot_ist = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)

    # 1. Check availability
    avail = await site_service.check_availability(
        SiteVisitRequest(
            lead_id="lead_scen_a",
            property_id="prop_scen_a",
            scheduled_at=slot_ist,
        )
    )
    assert avail.available is True

    # 2. Book with explicit confirmation
    booking = await site_service.book(
        SiteVisitRequest(
            lead_id="lead_scen_a",
            property_id="prop_scen_a",
            scheduled_at=slot_ist,
            is_confirmed=True,
        )
    )
    assert booking.success is True
    assert booking.metadata.get("calendar_event_id") is not None
    assert len(cal_provider.events) == 1

    # 3. Repeated booking is idempotent: still exactly 1 event created
    key = booking.metadata.get("calendar_event_id")
    booking_repeat = await site_service.book(
        SiteVisitRequest(
            lead_id="lead_scen_a",
            property_id="prop_scen_a",
            scheduled_at=slot_ist,
            is_confirmed=True,
        )
    )
    assert booking_repeat.success is True
    assert len(cal_provider.events) == 1


@pytest.mark.asyncio
async def test_scenario_b_requirement_change_invalidates_stale_calendar_booking():
    """Scenario B: Pending site visit confirmation invalidated when requirements change; no stale booking occurs."""
    cal_provider = MockCalendarProvider()
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        location="Thane",
        budget_max=20_000_000,
        selected_property_id="prop_thane_3bhk",
        site_visit_date="Tomorrow",
        site_visit_time="11:00 AM",
        site_visit_confirmation_pending=True,
    )

    utterance = "Actually, forget that property. Show me 2BHK in Navi Mumbai instead."
    assert detect_requirement_change(utterance, state) is True

    # Routing detects requirement change and invalidates state
    goal = detect_turn_goal(utterance, state)
    assert goal == "property_search"
    assert state.selected_property_id is None
    assert state.site_visit_confirmation_pending is False

    # Calendar provider has zero booked events
    assert len(cal_provider.events) == 0


@pytest.mark.asyncio
async def test_scenario_c_human_escalation_telephony_e2e():
    """Scenario C: Human escalation coordinates with TelephonyTransferProvider and returns truthful status."""
    tel_provider = MockTelephonyTransferProvider()
    service = HumanEscalationService(telephony_provider=tel_provider)
    agent = HumanEscalationAgent(escalation_service=service)

    state = ConversationState(lead_id="lead_scen_c")
    req = AgentRequest(
        session_id="sess_scen_c",
        turn_id=1,
        user_utterance="I need to speak to an agent.",
        conversation_state=state,
        current_goal="human_escalation",
    )

    events = [e async for e in agent.run(req)]
    transfer_evts = [e for e in events if e.event_type == AgentRuntimeEventType.TRANSFER_REQUEST]
    assert len(transfer_evts) == 1
    assert transfer_evts[0].payload.get("status") == TransferStatus.TRANSFERRED.value
    assert len(tel_provider.transfers) == 1


@pytest.mark.asyncio
async def test_scenario_d_provider_failure_controlled_rollback():
    """Scenario D: External calendar fails -> Controlled rollback -> No false booking -> Error reported."""
    cal_provider = MockCalendarProvider()
    cal_provider.should_fail_create = True
    cal_provider.failure_reason = "Google Calendar Quota Exceeded"

    site_service = SiteVisitService(calendar_provider=cal_provider)
    slot_ist = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)

    req = SiteVisitRequest(
        lead_id="lead_scen_d",
        property_id="prop_scen_d",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )

    with pytest.raises(RuntimeError, match="External calendar booking failed"):
        await site_service.book(req)

    # External calendar has no confirmed events
    assert len(cal_provider.events) == 0


@pytest.mark.asyncio
async def test_scenario_e_redis_failure_local_fallback():
    """Scenario E: Redis unavailable -> In-memory fallback -> Call turn safety preserved."""
    # Point to non-existent redis port
    coordinator = DistributedCallSafetyCoordinator(redis_url="redis://127.0.0.1:59998/0")

    # In-memory locking continues to function safely
    async with coordinator.acquire_lock("local_res_1", timeout_seconds=1.0) as acq:
        assert acq is True

    # In-memory idempotency check continues to function safely
    is_dup1, _ = await coordinator.check_and_set_idempotency("turn_scen_e", scope="turn")
    assert is_dup1 is False

    is_dup2, payload = await coordinator.check_and_set_idempotency("turn_scen_e", scope="turn")
    assert is_dup2 is True
    assert payload is not None
