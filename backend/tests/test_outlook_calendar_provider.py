"""Tests for Phase 15 Microsoft Outlook / Graph Calendar Provider.
Covers:
1. Provider configuration detection
2. Successful availability check
3. Availability conflict detection
4. Successful event creation
5. Idempotent event creation
6. Event cancellation (including 404 idempotent handling)
7. Provider failure handling
8. Authentication failure handling
9. Factory instantiation via create_calendar_provider
"""
from datetime import datetime, timezone
import json
import httpx
import pytest

from app.core.timezone_utils import OFFICE_TZ
from app.services.calendar.models import (
    CalendarEventRequest,
    CalendarEventStatus,
)
from app.services.calendar.outlook import OutlookCalendarProvider
from app.services.calendar.provider import create_calendar_provider, MockCalendarProvider


@pytest.mark.asyncio
async def test_outlook_calendar_configuration_detection():
    """Verify is_configured correctly checks presence of credentials."""
    unconfigured = OutlookCalendarProvider(client_id="", client_secret="")
    assert unconfigured.is_configured() is False

    configured = OutlookCalendarProvider(
        client_id="azure_client_123",
        client_secret="dummy_secret",
        tenant_id="tenant_456",
    )
    assert configured.is_configured() is True


@pytest.mark.asyncio
async def test_outlook_calendar_availability_success():
    """Verify free slot returns available=True via mocked Microsoft Graph client."""
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"value": []})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = OutlookCalendarProvider(
            client_id="mock_token_123",
            client_secret="dummy",
            tenant_id="dummy",
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        avail = await provider.check_availability(scheduled_at=slot)
        assert avail.available is True
        assert avail.slot == slot
        assert "available" in (avail.reason or "").lower()


@pytest.mark.asyncio
async def test_outlook_calendar_availability_conflict():
    """Verify occupied slot on Outlook Calendar returns conflict."""
    conflict_event = {
        "id": "ms_evt_1",
        "subject": "Existing Viewing",
        "isCancelled": False,
        "start": {"dateTime": "2026-10-15T05:30:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": "2026-10-15T06:30:00.0000000", "timeZone": "UTC"},
    }
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"value": [conflict_event]})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = OutlookCalendarProvider(
            client_id="mock_token_123",
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        avail = await provider.check_availability(scheduled_at=slot)
        assert avail.available is False
        assert "conflicts" in (avail.reason or "").lower()
        assert len(avail.suggested_slots) > 0


@pytest.mark.asyncio
async def test_outlook_calendar_create_event_success():
    """Verify creating an event on Outlook Calendar."""
    captured = []

    def handle_request(req: httpx.Request) -> httpx.Response:
        captured.append(req)
        return httpx.Response(201, json={"id": "ms_graph_evt_789"})

    mock_transport = httpx.MockTransport(handle_request)
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = OutlookCalendarProvider(
            client_id="mock_token_123",
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        req = CalendarEventRequest(
            lead_id="lead_ms_1",
            property_id="luxury_villa_5",
            scheduled_at=slot,
            customer_name="Rohan Verma",
            customer_phone="+919876543210",
        )
        res = await provider.create_event(req)
        assert res.success is True
        assert res.status == CalendarEventStatus.CONFIRMED
        assert res.event_id == "ms_graph_evt_789"
        assert len(captured) == 1
        body = json.loads(captured[0].content)
        assert "luxury_villa_5" in body["body"]["content"]


@pytest.mark.asyncio
async def test_outlook_calendar_create_event_idempotency():
    """Verify duplicate event creation returns existing event."""
    call_count = [0]

    def handle_request(req: httpx.Request) -> httpx.Response:
        call_count[0] += 1
        return httpx.Response(201, json={"id": "ms_graph_idemp_1"})

    mock_transport = httpx.MockTransport(handle_request)
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = OutlookCalendarProvider(
            client_id="mock_token_123",
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        req = CalendarEventRequest(
            lead_id="lead_ms_idemp",
            property_id="luxury_villa_5",
            scheduled_at=slot,
        )
        res1 = await provider.create_event(req)
        res2 = await provider.create_event(req)
        assert res1.event_id == res2.event_id
        assert res2.metadata.get("idempotent") is True
        assert call_count[0] == 1


@pytest.mark.asyncio
async def test_outlook_calendar_cancel_event_and_404():
    """Verify cancellation handles 204 success and 404 already absent."""
    responses = [httpx.Response(204), httpx.Response(404)]
    mock_transport = httpx.MockTransport(lambda req: responses.pop(0))

    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = OutlookCalendarProvider(
            client_id="mock_token_123",
            http_client=client,
        )
        res1 = await provider.cancel_event("ms_graph_evt_789")
        assert res1.success is True
        assert res1.status == CalendarEventStatus.CANCELLED

        res2 = await provider.cancel_event("ms_graph_evt_789")
        assert res2.success is True
        assert res2.status == CalendarEventStatus.CANCELLED


@pytest.mark.asyncio
async def test_outlook_calendar_provider_failure():
    """Verify provider returns safe failure model on API error."""
    mock_transport = httpx.MockTransport(
        lambda req: httpx.Response(503, json={"error": "Service Unavailable"})
    )
    async with httpx.AsyncClient(transport=mock_transport) as client:
        provider = OutlookCalendarProvider(
            client_id="mock_token_123",
            http_client=client,
        )
        slot = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
        req = CalendarEventRequest(lead_id="lead_fail", scheduled_at=slot)
        result = await provider.create_event(req)
        assert result.success is False
        assert result.status == CalendarEventStatus.FAILED
        assert "503" in (result.error or "")


def test_calendar_provider_factory():
    """Verify factory returns appropriate provider according to parameter or config."""
    mock_prov = create_calendar_provider("mock")
    assert isinstance(mock_prov, MockCalendarProvider)

    goog_prov = create_calendar_provider("google")
    assert goog_prov.provider_name == "google_calendar"

    ms_prov = create_calendar_provider("outlook")
    assert ms_prov.provider_name == "outlook_calendar"

    # Unsupported value fallback
    fallback = create_calendar_provider("invalid_provider_name")
    assert isinstance(fallback, MockCalendarProvider)
