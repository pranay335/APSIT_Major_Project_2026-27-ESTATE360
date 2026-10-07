"""Phase 16 End-to-End Scenarios (A through F).
Verifies complete integration:
- Scenario A: Site Visit Async Calendar Flow
- Scenario B: Calendar Provider Failure and Exhaustion
- Scenario C: External Calendar Rescheduling Webhook Reconciliation
- Scenario D: External Cancellation Reconciliation with Follow-up
- Scenario E: Duplicate Worker Job Idempotency
- Scenario F: Voice Latency Isolation
"""
import time
from datetime import datetime
import pytest

from app.core.timezone_utils import OFFICE_TZ
from app.services.agent_runtime.agents.site_visit import SiteVisitAgent
from app.services.agent_runtime.models import AgentCapability, AgentRequest
from app.services.calendar.provider import MockCalendarProvider
from app.services.calendar.sync import (
    CalendarSyncService,
    CalendarSyncStatus,
    GoogleCalendarWebhookHandler,
)
from app.services.jobs.dispatcher import JobDispatcher
from app.services.jobs.handlers import setup_default_job_handlers
from app.services.jobs.models import JobRequest, JobType
from app.services.site_visit.models import SiteVisitRequest
from app.services.site_visit.service import SiteVisitService
from app.services.voice.state import ConversationState


@pytest.mark.asyncio
async def test_scenario_a_site_visit_async_calendar():
    """Scenario A: Customer confirms -> Mongo reservation pending -> async calendar job -> calendar confirmed."""
    cal_provider = MockCalendarProvider()
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    site_service = SiteVisitService(
        calendar_provider=cal_provider,
        job_dispatcher=dispatcher,
        async_calendar=True,
    )
    setup_default_job_handlers(
        dispatcher=dispatcher,
        calendar_provider=cal_provider,
        in_memory_store=site_service._in_memory_bookings,
    )

    slot_ist = datetime(2026, 10, 22, 11, 0, tzinfo=OFFICE_TZ)
    req = SiteVisitRequest(
        lead_id="lead_e2e_a",
        property_id="grandeur_401",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )
    booking = await site_service.book(req)
    assert booking.success is True
    assert booking.calendar_status == CalendarSyncStatus.CALENDAR_PENDING.value

    # Background calendar creation executes
    cal_job = JobRequest(
        job_type=JobType.CALENDAR_CREATE,
        payload={
            "visit_id": booking.visit_id,
            "lead_id": req.lead_id,
            "property_id": req.property_id,
            "scheduled_at": slot_ist.isoformat(),
            "is_in_memory": True,
        },
        idempotency_key=f"cal_create_{booking.visit_id}",
    )
    job_res = await dispatcher.execute_job(cal_job)

    assert job_res.success is True
    assert job_res.result["status"] == CalendarSyncStatus.CALENDAR_CONFIRMED.value
    assert len(cal_provider.events) == 1
    # Authoritative reservation is now confirmed
    assert site_service._in_memory_bookings[booking.visit_id].calendar_status == CalendarSyncStatus.CALENDAR_CONFIRMED.value


@pytest.mark.asyncio
async def test_scenario_b_calendar_failure_and_exhaustion():
    """Scenario B: Calendar provider fails -> bounded retries exhaust -> CALENDAR_FAILED -> booking preserved."""
    cal_provider = MockCalendarProvider()
    cal_provider.should_fail_create = True
    cal_provider.failure_reason = "Outage on external calendar cluster"

    dispatcher = JobDispatcher(base_retry_delay=0.01)
    site_service = SiteVisitService(
        calendar_provider=cal_provider,
        job_dispatcher=dispatcher,
        async_calendar=True,
    )
    setup_default_job_handlers(
        dispatcher=dispatcher,
        calendar_provider=cal_provider,
        in_memory_store=site_service._in_memory_bookings,
    )

    slot_ist = datetime(2026, 10, 22, 14, 0, tzinfo=OFFICE_TZ)
    req = SiteVisitRequest(
        lead_id="lead_e2e_b",
        property_id="grandeur_502",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )
    booking = await site_service.book(req)
    assert booking.calendar_status == CalendarSyncStatus.CALENDAR_PENDING.value

    # Worker executes and exhausts retries
    cal_job = JobRequest(
        job_type=JobType.CALENDAR_CREATE,
        payload={
            "visit_id": booking.visit_id,
            "lead_id": req.lead_id,
            "property_id": req.property_id,
            "scheduled_at": slot_ist.isoformat(),
            "is_in_memory": True,
        },
        idempotency_key=f"cal_create_{booking.visit_id}",
        max_retries=2,
    )
    job_res = await dispatcher.execute_job(cal_job)

    assert job_res.success is False
    assert job_res.attempts == 3
    # Customer reservation is retained but marked CALENDAR_FAILED
    final_booking = site_service._in_memory_bookings[booking.visit_id]
    assert final_booking.calendar_status == CalendarSyncStatus.CALENDAR_FAILED.value


@pytest.mark.asyncio
async def test_scenario_c_external_calendar_reschedule_reconciliation():
    """Scenario C: External event moved -> Webhook received -> Sync job -> internal booking updated."""
    orig_slot = datetime(2026, 10, 23, 11, 0, tzinfo=OFFICE_TZ)
    new_slot = datetime(2026, 10, 23, 16, 0, tzinfo=OFFICE_TZ)

    store = {
        "visit_e2e_c": {
            "visit_id": "visit_e2e_c",
            "calendar_event_id": "cal_evt_c",
            "scheduled_at": orig_slot,
            "calendar_status": "calendar_confirmed",
        }
    }

    # Simulate webhook handler dispatching sync job
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    setup_default_job_handlers(dispatcher=dispatcher, in_memory_store=store)

    sync_job = JobRequest(
        job_type=JobType.CALENDAR_SYNC,
        payload={
            "event_id": "cal_evt_c",
            "external_state": {"status": "confirmed", "start": new_slot.isoformat()},
        },
        idempotency_key="sync_job_c",
    )
    job_res = await dispatcher.execute_job(sync_job)

    assert job_res.success is True
    assert job_res.result["action_taken"] == "updated"
    assert store["visit_e2e_c"]["scheduled_at"] == new_slot


@pytest.mark.asyncio
async def test_scenario_d_external_cancellation_reconciliation():
    """Scenario D: External event cancelled -> Webhook received -> reservation flagged with follow-up."""
    slot = datetime(2026, 10, 24, 11, 0, tzinfo=OFFICE_TZ)
    store = {
        "visit_e2e_d": {
            "visit_id": "visit_e2e_d",
            "calendar_event_id": "cal_evt_d",
            "scheduled_at": slot,
            "calendar_status": "calendar_confirmed",
        }
    }

    dispatcher = JobDispatcher(base_retry_delay=0.01)
    setup_default_job_handlers(dispatcher=dispatcher, in_memory_store=store)

    sync_job = JobRequest(
        job_type=JobType.CALENDAR_SYNC,
        payload={
            "event_id": "cal_evt_d",
            "external_state": {"status": "cancelled"},
        },
        idempotency_key="sync_job_d",
    )
    job_res = await dispatcher.execute_job(sync_job)

    assert job_res.success is True
    assert job_res.result["action_taken"] == "flagged_discrepancy"
    assert store["visit_e2e_d"]["calendar_status"] == CalendarSyncStatus.CALENDAR_CANCELLED.value
    assert store["visit_e2e_d"]["requires_agent_followup"] is True


@pytest.mark.asyncio
async def test_scenario_e_duplicate_worker_idempotency():
    """Scenario E: Same calendar job delivered twice -> exactly one external calendar event created."""
    cal_provider = MockCalendarProvider()
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    setup_default_job_handlers(dispatcher=dispatcher, calendar_provider=cal_provider)

    slot_ist = datetime(2026, 10, 25, 11, 0, tzinfo=OFFICE_TZ)
    job_payload = {
        "visit_id": "visit_dup_test",
        "lead_id": "lead_dup_1",
        "property_id": "grandeur_301",
        "scheduled_at": slot_ist.isoformat(),
        "is_in_memory": True,
    }
    idemp_key = "cal_create:lead_dup_1:grandeur_301:2026-10-25T05:30:00+00:00"

    # First delivery
    req1 = JobRequest(job_type=JobType.CALENDAR_CREATE, payload=job_payload, idempotency_key=idemp_key)
    res1 = await dispatcher.execute_job(req1)
    assert res1.success is True
    assert len(cal_provider.events) == 1

    # Second delivery of duplicate message
    req2 = JobRequest(job_type=JobType.CALENDAR_CREATE, payload=job_payload, idempotency_key=idemp_key)
    res2 = await dispatcher.execute_job(req2)
    assert res2.success is True
    # Crucial assertion: provider must still only have 1 event
    assert len(cal_provider.events) == 1


@pytest.mark.asyncio
async def test_scenario_f_voice_latency_isolation():
    """Scenario F: External calendar latency does not block streaming voice responses."""
    cal_provider = MockCalendarProvider()
    # Simulate a slow external calendar provider
    cal_provider.simulated_latency = 0.5  # 500ms external API delay

    dispatcher = JobDispatcher(base_retry_delay=0.01)
    site_service = SiteVisitService(
        calendar_provider=cal_provider,
        job_dispatcher=dispatcher,
        async_calendar=True,
    )
    agent = SiteVisitAgent(site_visit_service=site_service)

    state = ConversationState(
        selected_property_id="Grandeur A-301",
        site_visit_date="Saturday",
        site_visit_time="4 PM",
        site_visit_confirmation_pending=True,
    )
    req = AgentRequest(
        session_id="session_lat_test",
        user_utterance="Yes, please book that.",
        conversation_state=state,
        lead_id="lead_lat_1",
    )

    t0 = time.perf_counter()
    events = []
    async for ev in agent.run(req):
        events.append(ev)
    duration_s = time.perf_counter() - t0

    # The voice agent should respond in less than 200ms without waiting for the 500ms external calendar call
    assert duration_s < 0.25
    final_ev = [ev for ev in events if ev.event_type.value == "final"][0]
    # Truthful spoken response:
    assert "confirm the calendar shortly" in final_ev.text
