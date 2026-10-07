"""Tests for Phase 14 Calendar Provider Abstraction and Site Visit Integration.
Covers:
1. availability success
2. availability conflict
3. create event success
4. create event failure
5. cancellation
6. provider unavailable
7. idempotent event creation
8. site visit booking compensation when calendar provider fails
"""
from datetime import datetime, timezone
import pytest

from app.services.calendar.models import (
    CalendarAvailability,
    CalendarEventRequest,
    CalendarEventResult,
    CalendarEventStatus,
)
from app.services.calendar.provider import (
    MockCalendarProvider,
    generate_calendar_idempotency_key,
)
from app.services.site_visit.models import SiteVisitRequest
from app.services.site_visit.service import SiteVisitService


@pytest.mark.asyncio
async def test_calendar_availability_success():
    """Verify availability check succeeds for free slot."""
    provider = MockCalendarProvider()
    slot = datetime(2026, 10, 10, 11, 0, tzinfo=timezone.utc)
    res = await provider.check_availability(scheduled_at=slot)
    assert res.available is True
    assert res.slot == slot
    assert res.provider == "mock_calendar"


@pytest.mark.asyncio
async def test_calendar_availability_conflict():
    """Verify slot conflict reporting when provider has existing booking or configured conflict."""
    provider = MockCalendarProvider()
    slot = datetime(2026, 10, 10, 11, 0, tzinfo=timezone.utc)
    provider.set_conflict_slot(slot)

    res = await provider.check_availability(scheduled_at=slot)
    assert res.available is False
    assert "conflicts" in (res.reason or "").lower()
    assert len(res.suggested_slots) > 0


@pytest.mark.asyncio
async def test_calendar_create_event_success():
    """Verify creating a calendar event succeeds and returns confirmed status."""
    provider = MockCalendarProvider()
    slot = datetime(2026, 10, 10, 15, 0, tzinfo=timezone.utc)
    req = CalendarEventRequest(
        lead_id="lead_123",
        property_id="prop_456",
        scheduled_at=slot,
        customer_name="Aarav Sharma",
        customer_phone="+919876543210",
    )
    result = await provider.create_event(req)
    assert result.success is True
    assert result.status == CalendarEventStatus.CONFIRMED
    assert result.event_id is not None
    assert result.idempotency_key is not None


@pytest.mark.asyncio
async def test_calendar_create_event_failure():
    """Verify failure handling when calendar provider encounters an error."""
    provider = MockCalendarProvider()
    provider.should_fail_create = True
    provider.failure_reason = "Google API 503 Service Unavailable"

    slot = datetime(2026, 10, 10, 15, 0, tzinfo=timezone.utc)
    req = CalendarEventRequest(
        lead_id="lead_fail",
        property_id="prop_456",
        scheduled_at=slot,
    )
    result = await provider.create_event(req)
    assert result.success is False
    assert result.status == CalendarEventStatus.FAILED
    assert "Google API 503" in (result.error or "")


@pytest.mark.asyncio
async def test_calendar_cancellation():
    """Verify cancelling an existing calendar event updates status to CANCELLED."""
    provider = MockCalendarProvider()
    slot = datetime(2026, 10, 10, 11, 0, tzinfo=timezone.utc)
    req = CalendarEventRequest(
        lead_id="lead_cancel",
        property_id="prop_1",
        scheduled_at=slot,
    )
    res = await provider.create_event(req)
    assert res.event_id is not None

    cancel_res = await provider.cancel_event(res.event_id, reason="Customer cancelled")
    assert cancel_res.success is True
    assert cancel_res.status == CalendarEventStatus.CANCELLED
    assert provider.events[res.event_id]["status"] == CalendarEventStatus.CANCELLED


@pytest.mark.asyncio
async def test_calendar_provider_unavailable():
    """Verify availability check failure when provider backend is unavailable."""
    provider = MockCalendarProvider()
    provider.should_fail_availability = True
    provider.failure_reason = "Calendar service connection timeout"

    slot = datetime(2026, 10, 10, 11, 0, tzinfo=timezone.utc)
    res = await provider.check_availability(scheduled_at=slot)
    assert res.available is False
    assert "timeout" in (res.reason or "").lower()


@pytest.mark.asyncio
async def test_calendar_idempotent_event_creation():
    """Verify repeated event creation with the same idempotency key returns existing event."""
    provider = MockCalendarProvider()
    slot = datetime(2026, 10, 12, 10, 0, tzinfo=timezone.utc)
    key = generate_calendar_idempotency_key("lead_idem", "prop_1", slot)

    req1 = CalendarEventRequest(
        lead_id="lead_idem",
        property_id="prop_1",
        scheduled_at=slot,
        idempotency_key=key,
    )
    res1 = await provider.create_event(req1)

    req2 = CalendarEventRequest(
        lead_id="lead_idem",
        property_id="prop_1",
        scheduled_at=slot,
        idempotency_key=key,
    )
    res2 = await provider.create_event(req2)

    assert res1.event_id == res2.event_id
    assert res2.metadata.get("idempotent") is True


@pytest.mark.asyncio
async def test_site_visit_service_with_calendar_provider_booking():
    """Verify SiteVisitService books calendar event upon explicit confirmation."""
    cal_provider = MockCalendarProvider()
    service = SiteVisitService(calendar_provider=cal_provider)

    # Valid office hour: 11:00 AM IST
    from app.services.governance.rules import IST
    slot_ist = datetime(2026, 10, 15, 11, 0, tzinfo=IST)

    req = SiteVisitRequest(
        lead_id="lead_voice_1",
        property_id="grandeur_tower_a",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )
    booking = await service.book(req)
    assert booking.success is True
    assert booking.metadata.get("calendar_event_id") is not None
    assert len(cal_provider.events) == 1


@pytest.mark.asyncio
async def test_site_visit_service_aborts_booking_when_calendar_fails():
    """Verify SiteVisitService aborts booking if external calendar provider fails."""
    cal_provider = MockCalendarProvider()
    cal_provider.should_fail_create = True
    cal_provider.failure_reason = "Outlook API token expired"

    service = SiteVisitService(calendar_provider=cal_provider)
    from app.services.governance.rules import IST
    slot_ist = datetime(2026, 10, 15, 11, 0, tzinfo=IST)

    req = SiteVisitRequest(
        lead_id="lead_voice_fail",
        property_id="grandeur_tower_a",
        scheduled_at=slot_ist,
        is_confirmed=True,
    )
    with pytest.raises(RuntimeError, match="External calendar booking failed"):
        await service.book(req)
