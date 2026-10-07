"""Tests for Asynchronous Calendar Synchronization Flow.
Phase 16 — Verifies SiteVisitService asynchronous reservation creation,
background calendar job dispatch, bounded retries, exhaustion compensation, and cancellation.
"""
from datetime import datetime
import pytest

from app.core.timezone_utils import OFFICE_TZ
from app.services.calendar.provider import MockCalendarProvider
from app.services.calendar.sync import CalendarSyncStatus
from app.services.jobs.dispatcher import JobDispatcher
from app.services.jobs.handlers import setup_default_job_handlers
from app.services.jobs.models import JobRequest, JobType
from app.services.site_visit.models import SiteVisitRequest, SiteVisitStatus
from app.services.site_visit.service import SiteVisitService


@pytest.mark.asyncio
async def test_async_site_visit_reservation_pending_flow():
    """Verify booking with async_calendar=True creates an immediate reservation
    in CALENDAR_PENDING status without blocking for external calendar network calls.
    """
    cal_provider = MockCalendarProvider()
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    service = SiteVisitService(
        calendar_provider=cal_provider,
        job_dispatcher=dispatcher,
        async_calendar=True,
    )
    setup_default_job_handlers(
        dispatcher=dispatcher,
        calendar_provider=cal_provider,
        in_memory_store=service._in_memory_bookings,
    )

    slot_ist = datetime(2026, 10, 20, 11, 0, tzinfo=OFFICE_TZ)
    req = SiteVisitRequest(
        lead_id="lead_async_1",
        property_id="prop_grandeur",
        scheduled_at=slot_ist,
        is_confirmed=True,
        async_calendar=True,
    )

    booking = await service.book(req)
    assert booking.success is True
    assert booking.status == SiteVisitStatus.BOOKED.value
    assert booking.calendar_status == CalendarSyncStatus.CALENDAR_PENDING.value
    assert booking.metadata.get("job_id") is not None


@pytest.mark.asyncio
async def test_async_calendar_job_execution_confirms_reservation():
    """Verify executing the enqueued CALENDAR_CREATE job transitions the reservation
    from CALENDAR_PENDING to CALENDAR_CONFIRMED.
    """
    cal_provider = MockCalendarProvider()
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    service = SiteVisitService(
        calendar_provider=cal_provider,
        job_dispatcher=dispatcher,
        async_calendar=True,
    )
    setup_default_job_handlers(
        dispatcher=dispatcher,
        calendar_provider=cal_provider,
        in_memory_store=service._in_memory_bookings,
    )

    slot_ist = datetime(2026, 10, 20, 14, 0, tzinfo=OFFICE_TZ)
    req = SiteVisitRequest(
        lead_id="lead_async_2",
        property_id="prop_grandeur",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )
    booking = await service.book(req)
    visit_id = booking.visit_id

    # Execute the calendar job directly through dispatcher
    job_req = JobRequest(
        job_type=JobType.CALENDAR_CREATE,
        payload={
            "visit_id": visit_id,
            "lead_id": req.lead_id,
            "property_id": req.property_id,
            "scheduled_at": slot_ist.isoformat(),
            "is_in_memory": True,
        },
        idempotency_key=f"cal_create_{visit_id}",
    )
    res = await dispatcher.execute_job(job_req)

    assert res.success is True
    assert res.result["status"] == CalendarSyncStatus.CALENDAR_CONFIRMED.value
    assert len(cal_provider.events) == 1
    # Check updated booking in service memory
    updated_booking = service._in_memory_bookings[visit_id]
    assert updated_booking.calendar_status == CalendarSyncStatus.CALENDAR_CONFIRMED.value


@pytest.mark.asyncio
async def test_async_calendar_job_failure_and_exhaustion():
    """Verify repeated external provider errors exhaust bounded retries and
    mark the reservation as CALENDAR_FAILED without deleting the customer reservation.
    """
    cal_provider = MockCalendarProvider()
    cal_provider.should_fail_create = True
    cal_provider.failure_reason = "Calendar API quota exceeded"

    dispatcher = JobDispatcher(base_retry_delay=0.01)
    service = SiteVisitService(
        calendar_provider=cal_provider,
        job_dispatcher=dispatcher,
        async_calendar=True,
    )
    setup_default_job_handlers(
        dispatcher=dispatcher,
        calendar_provider=cal_provider,
        in_memory_store=service._in_memory_bookings,
    )

    slot_ist = datetime(2026, 10, 20, 16, 0, tzinfo=OFFICE_TZ)
    req = SiteVisitRequest(
        lead_id="lead_async_fail",
        property_id="prop_grandeur",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )
    booking = await service.book(req)
    visit_id = booking.visit_id

    job_req = JobRequest(
        job_type=JobType.CALENDAR_CREATE,
        payload={
            "visit_id": visit_id,
            "lead_id": req.lead_id,
            "property_id": req.property_id,
            "scheduled_at": slot_ist.isoformat(),
            "is_in_memory": True,
        },
        idempotency_key=f"cal_create_{visit_id}",
        max_retries=2,
    )
    res = await dispatcher.execute_job(job_req)

    assert res.success is False
    assert res.attempts == 3
    # Check that reservation exists and is marked as CALENDAR_FAILED
    updated_booking = service._in_memory_bookings[visit_id]
    assert updated_booking.calendar_status == CalendarSyncStatus.CALENDAR_FAILED.value


@pytest.mark.asyncio
async def test_async_calendar_cancellation_job():
    """Verify CALENDAR_CANCEL job cancels the external event and updates internal status."""
    cal_provider = MockCalendarProvider()
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    service = SiteVisitService(calendar_provider=cal_provider, job_dispatcher=dispatcher)
    setup_default_job_handlers(
        dispatcher=dispatcher,
        calendar_provider=cal_provider,
        in_memory_store=service._in_memory_bookings,
    )

    slot_ist = datetime(2026, 10, 21, 11, 0, tzinfo=OFFICE_TZ)
    req = SiteVisitRequest(
        lead_id="lead_cancel_test",
        property_id="prop_grandeur",
        scheduled_at=slot_ist,
        is_confirmed=True,
        async_calendar=False,  # sync booking to create external event
    )
    booking = await service.book(req)
    ext_event_id = booking.metadata.get("calendar_event_id")
    assert ext_event_id is not None
    assert len(cal_provider.events) == 1

    # Execute cancel job
    cancel_req = JobRequest(
        job_type=JobType.CALENDAR_CANCEL,
        payload={
            "event_id": ext_event_id,
            "visit_id": booking.visit_id,
        },
    )
    cancel_res = await dispatcher.execute_job(cancel_req)
    assert cancel_res.success is True
    assert cal_provider.events[ext_event_id]["status"] == "cancelled"
