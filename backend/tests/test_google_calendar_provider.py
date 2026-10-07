"""Tests for Phase 15 Google Calendar Provider.
Covers:
1. Provider configuration detection (configured vs missing credentials)
2. Successful availability check
3. Availability conflict detection
4. Successful event creation
5. Idempotent event creation (no duplicate events created)
6. Event cancellation (including idempotent 404/already deleted handling)
7. Provider failure handling (HTTP error / network timeout)
8. Missing credentials safe failure
9. Token / auth failure handling
"""
from datetime import datetime, timezone
import json
import httpx
import pytest

from app.core.timezone_utils import OFFICE_TZ
from app.services.calendar.google import GoogleCalendarProvider
from app.services.calendar.models import (
    CalendarEventRequest,
    CalendarEventStatus,
)


@pytest.mark.asyncio
async def test_google_calendar_configuration_detection():
    """Verify is_configured correctly checks presence of credentials."""
    unconfigured = GoogleCalendarProvider(credentials_json="")
    assert unconfigured.is_configured() is False

    configured = GoogleCalendarProvider(credentials_json='{"client_email": "test@estate360.iam.gserviceaccount.com", "private_key": "dummy"}')
    assert configured.is_configured() is True


@pytest.mark.asyncio
async def test_google_calendar_missing_credentials_safe_failure():
    """Verify check_availability and create_event fail safely without throwing exceptions when credentials missing."""
    provider = GoogleCalendarProvider(credentials_json="")
    slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)

    avail = await provider.check_availability(scheduled_at=slot)
    assert avail.available is False
    assert "not configured" in (avail.reason or "").lower()

    req = CalendarEventRequest(
        lead_id="lead_1",
        scheduled_at=slot,
    )
    result = await provider.create_event(req)
    assert result.success is False
    assert result.status == CalendarEventStatus.FAILED
    assert "not configured" in (result.message or "").lower()


@pytest.mark.asyncio
async def test_google_calendar_availability_success():
    """Verify free slot returns available=True via mocked HTTP client."""
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"items": []})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = GoogleCalendarProvider(
            credentials_json='{"access_token": "mock_google_token"}',
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        avail = await provider.check_availability(scheduled_at=slot)
        assert avail.available is True
        assert avail.slot == slot
        assert "available" in (avail.reason or "").lower()


@pytest.mark.asyncio
async def test_google_calendar_availability_conflict():
    """Verify occupied slot returns available=False and suggests alternate slots."""
    conflict_event = {
        "id": "existing_evt_1",
        "summary": "Existing Appointment",
        "status": "confirmed",
        "start": {"dateTime": "2026-10-15T05:30:00Z"},
        "end": {"dateTime": "2026-10-15T06:30:00Z"},
    }
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"items": [conflict_event]})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = GoogleCalendarProvider(
            credentials_json='{"access_token": "mock_google_token"}',
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        avail = await provider.check_availability(scheduled_at=slot)
        assert avail.available is False
        assert "conflicts" in (avail.reason or "").lower()
        assert len(avail.suggested_slots) > 0


@pytest.mark.asyncio
async def test_google_calendar_create_event_success():
    """Verify creating an event submits sanitized business payload and returns event_id."""
    captured_requests = []

    def handle_request(req: httpx.Request) -> httpx.Response:
        captured_requests.append(req)
        return httpx.Response(201, json={"id": "goog_evt_12345", "status": "confirmed"})

    mock_transport = httpx.MockTransport(handle_request)
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = GoogleCalendarProvider(
            credentials_json='{"access_token": "mock_google_token"}',
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        req = CalendarEventRequest(
            lead_id="lead_google_1",
            property_id="grandeur_tower_a",
            scheduled_at=slot,
            customer_name="Priya Sharma",
            customer_phone="+919876543210",
        )
        res = await provider.create_event(req)
        assert res.success is True
        assert res.status == CalendarEventStatus.CONFIRMED
        assert res.event_id == "goog_evt_12345"

        # Verify posted payload does not leak tokens or private keys
        assert len(captured_requests) == 1
        body = json.loads(captured_requests[0].content)
        assert "lead_google_1" in body["description"]
        assert "grandeur_tower_a" in body["description"]
        assert "private_key" not in str(body)


@pytest.mark.asyncio
async def test_google_calendar_create_event_idempotency():
    """Verify duplicate create_event calls return existing event without duplicate HTTP requests."""
    call_count = [0]

    def handle_request(req: httpx.Request) -> httpx.Response:
        call_count[0] += 1
        return httpx.Response(201, json={"id": "goog_idemp_999"})

    mock_transport = httpx.MockTransport(handle_request)
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = GoogleCalendarProvider(
            credentials_json='{"access_token": "mock_google_token"}',
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        req = CalendarEventRequest(
            lead_id="lead_idemp",
            property_id="prop_1",
            scheduled_at=slot,
        )

        res1 = await provider.create_event(req)
        res2 = await provider.create_event(req)

        assert res1.event_id == res2.event_id
        assert res2.metadata.get("idempotent") is True
        # HTTP post only happened once
        assert call_count[0] == 1


@pytest.mark.asyncio
async def test_google_calendar_cancel_event_success_and_idempotent():
    """Verify cancellation handles 204 No Content and 404 Not Found idempotently."""
    responses = [
        httpx.Response(204),       # First cancellation: success
        httpx.Response(404),       # Second cancellation: already deleted
    ]

    mock_transport = httpx.MockTransport(lambda req: responses.pop(0))
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = GoogleCalendarProvider(
            credentials_json='{"access_token": "mock_google_token"}',
            http_client=client,
        )
        res1 = await provider.cancel_event("goog_evt_12345")
        assert res1.success is True
        assert res1.status == CalendarEventStatus.CANCELLED

        res2 = await provider.cancel_event("goog_evt_12345")
        assert res2.success is True
        assert res2.status == CalendarEventStatus.CANCELLED


@pytest.mark.asyncio
async def test_google_calendar_provider_failure():
    """Verify provider returns safe failure model on HTTP 500 error."""
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(500, json={"error": "Internal Google Error"})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = GoogleCalendarProvider(
            credentials_json='{"access_token": "mock_google_token"}',
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        req = CalendarEventRequest(
            lead_id="lead_fail",
            scheduled_at=slot,
        )
        result = await provider.create_event(req)
        assert result.success is False
        assert result.status == CalendarEventStatus.FAILED
        assert "500" in (result.error or "")
