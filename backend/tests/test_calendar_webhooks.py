"""Tests for Calendar Webhook Handlers.
Phase 16 — Verifies Google and Microsoft Graph webhook validation,
fast response processing, and background job dispatch.
"""
import pytest

from app.services.calendar.sync import (
    GoogleCalendarWebhookHandler,
    MicrosoftGraphWebhookHandler,
)
from app.services.jobs.dispatcher import JobDispatcher


@pytest.mark.asyncio
async def test_google_webhook_sync_ping():
    """Verify Google push notification initial sync ping returns 200 immediately."""
    headers = {
        "X-Goog-Channel-ID": "channel_123",
        "X-Goog-Resource-State": "sync",
        "X-Goog-Resource-URI": "https://www.googleapis.com/calendar/v3/calendars/primary/events",
    }
    status, body = await GoogleCalendarWebhookHandler.handle_notification(headers)
    assert status == 200
    assert body["status"] == "sync_acknowledged"


@pytest.mark.asyncio
async def test_google_webhook_event_notification():
    """Verify Google push notification for event change enqueues background sync job and returns 200."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    headers = {
        "X-Goog-Channel-ID": "channel_abc",
        "X-Goog-Resource-State": "exists",
        "X-Goog-Message-Number": "42",
        "X-Goog-Resource-URI": "https://www.googleapis.com/calendar/v3/calendars/primary/events",
    }
    status, body = await GoogleCalendarWebhookHandler.handle_notification(headers, dispatcher=dispatcher)
    assert status == 200
    assert body["status"] == "enqueued"
    assert dispatcher.telemetry.jobs_submitted == 1


@pytest.mark.asyncio
async def test_google_webhook_invalid_headers():
    """Verify missing required Google push headers returns 400."""
    headers = {"X-Goog-Resource-State": "exists"}  # missing Channel ID
    status, body = await GoogleCalendarWebhookHandler.handle_notification(headers)
    assert status == 400
    assert "error" in body


@pytest.mark.asyncio
async def test_microsoft_webhook_validation_handshake():
    """Verify Microsoft Graph webhook handshake returns the validationToken directly with 200."""
    params = {"validationToken": "SecretValidationToken_XYZ"}
    status, response_text = MicrosoftGraphWebhookHandler.handle_validation(params)
    assert status == 200
    assert response_text == "SecretValidationToken_XYZ"


@pytest.mark.asyncio
async def test_microsoft_webhook_change_notification():
    """Verify Microsoft Graph change notification enqueues background sync jobs and returns 202."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    payload = {
        "value": [
            {
                "subscriptionId": "sub_1",
                "changeType": "updated",
                "resource": "Users('agent@estate360.in')/Events('evt_graph_123')",
                "resourceData": {"id": "evt_graph_123"},
            }
        ]
    }
    status, body = await MicrosoftGraphWebhookHandler.handle_notification(payload, dispatcher=dispatcher)
    assert status == 202
    assert body["status"] == "accepted"
    assert body["enqueued"] == 1
    assert dispatcher.telemetry.jobs_submitted == 1


@pytest.mark.asyncio
async def test_microsoft_webhook_invalid_payload():
    """Verify malformed or empty Microsoft Graph notification returns 400."""
    status, body = await MicrosoftGraphWebhookHandler.handle_notification({})
    assert status == 400
    assert "error" in body
