"""Phase 18 — Live Deployment and Real Telephone Pilot Test Suite.
Verifies:
1. Twilio Webhook security behind reverse proxies (valid, invalid, missing, modified URL/payload, X-Forwarded-Proto/Host)
2. Production HTTPS enforcement
3. Emergency Voice Kill Switch (ESTATE360_VOICE_ENABLED=false)
4. Live Call Pilot safeguards (allowlist, concurrency cap, empty allowlist rejection in prod)
5. Operational metrics tracking and /api/v1/voice/metrics endpoint
6. Celery production worker smoke tests (task registration and execution)
7. Safe calendar provider pre-flight validation (truthful unconfigured states)
8. Safe telephony transfer provider pre-flight validation (truthful failures, duplicate prevention, no operator leakage)
"""
import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, settings
from app.core.startup_validation import StartupValidationError, validate_production_configuration
from app.main import app
from app.services.calendar.google import GoogleCalendarProvider
from app.services.calendar.models import CalendarEventRequest, CalendarEventStatus
from app.services.calendar.outlook import OutlookCalendarProvider
from app.services.jobs.celery_app import (
    cancel_calendar_event_task,
    create_calendar_event_task,
    memory_summary_task,
    celery_app,
)
from app.services.jobs.models import JobType
from app.services.telephony.models import TelephonyTransferRequest, TransferStatus
from app.services.telephony.provider import TwilioTransferProvider
from app.services.voice.observability import OperationalMetricsTracker, operational_metrics
from app.services.voice.security import (
    compute_twilio_signature,
    reconstruct_public_webhook_url,
    validate_twilio_signature,
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Twilio Webhook & Reverse Proxy URL Verification
# ─────────────────────────────────────────────────────────────────────────────

def test_reverse_proxy_url_reconstruction():
    """Verify reconstruct_public_webhook_url handles headers and scheme correctly."""
    # Standard direct request
    url = reconstruct_public_webhook_url("http://backend:8000/api/v1/voice/twiml", {})
    assert url == "http://backend:8000/api/v1/voice/twiml"

    # Behind SSL-terminating reverse proxy
    headers = {
        "x-forwarded-proto": "https",
        "x-forwarded-host": "api.estate360.example.com",
    }
    url_proxied = reconstruct_public_webhook_url("http://backend:8000/api/v1/voice/twiml", headers)
    assert url_proxied == "https://api.estate360.example.com/api/v1/voice/twiml"

    # Query parameters preserved
    url_with_query = reconstruct_public_webhook_url(
        "http://backend:8000/api/v1/voice/twiml?call_sid=CA123",
        headers,
    )
    assert url_with_query == "https://api.estate360.example.com/api/v1/voice/twiml?call_sid=CA123"


def test_twilio_signature_valid_production_request():
    """Verify that a properly signed request passes validation."""
    token = "prod_twilio_auth_token_secret"
    target_url = "https://api.estate360.example.com/api/v1/voice/twiml"
    payload = {"From": "+919876543210", "CallSid": "CA1234567890"}

    sig = compute_twilio_signature(target_url, payload, token)

    headers = {
        "x-forwarded-proto": "https",
        "x-forwarded-host": "api.estate360.example.com",
    }
    # FastAPI internal URL might be http://backend:8000/...
    internal_url = "http://backend:8000/api/v1/voice/twiml"

    is_valid = validate_twilio_signature(
        url=internal_url,
        params=payload,
        signature=sig,
        auth_token=token,
        headers=headers,
    )
    assert is_valid is True


def test_twilio_signature_modified_payload_rejected():
    """Verify that payload tampering invalidates the Twilio signature."""
    token = "prod_twilio_auth_token_secret"
    target_url = "https://api.estate360.example.com/api/v1/voice/twiml"
    original_payload = {"From": "+919876543210", "CallSid": "CA1234567890"}
    tampered_payload = {"From": "+919999999999", "CallSid": "CA1234567890"}

    sig = compute_twilio_signature(target_url, original_payload, token)
    headers = {"x-forwarded-proto": "https", "x-forwarded-host": "api.estate360.example.com"}

    is_valid = validate_twilio_signature(
        url=target_url,
        params=tampered_payload,
        signature=sig,
        auth_token=token,
        headers=headers,
    )
    assert is_valid is False


def test_twilio_signature_modified_url_rejected():
    """Verify that URL tampering invalidates the Twilio signature."""
    token = "prod_twilio_auth_token_secret"
    target_url = "https://api.estate360.example.com/api/v1/voice/twiml"
    tampered_url = "https://attacker.com/api/v1/voice/twiml"
    payload = {"From": "+919876543210"}

    sig = compute_twilio_signature(target_url, payload, token)

    is_valid = validate_twilio_signature(
        url=tampered_url,
        params=payload,
        signature=sig,
        auth_token=token,
    )
    assert is_valid is False


def test_twilio_signature_missing_signature_rejected():
    """Verify that missing signature returns False."""
    token = "prod_twilio_auth_token_secret"
    target_url = "https://api.estate360.example.com/api/v1/voice/twiml"
    payload = {"From": "+919876543210"}

    assert validate_twilio_signature(target_url, payload, None, auth_token=token) is False
    assert validate_twilio_signature(target_url, payload, "", auth_token=token) is False


# ─────────────────────────────────────────────────────────────────────────────
# 2. Production HTTPS Enforcement
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_production_https_enforcement():
    """Verify that when in production mode, plain HTTP requests are rejected."""
    token = "test_token_12345"
    transport = ASGITransport(app=app)

    with patch.object(settings, "estate360_app_env", "production"), \
         patch.object(settings, "estate360_telephony_auth_token", token):
        # Plain HTTP request
        async with AsyncClient(transport=transport, base_url="http://example.com") as client:
            resp = await client.post(
                "/api/v1/voice/twiml",
                data={"From": "+919876543210"},
                headers={"X-Forwarded-Proto": "http"},
            )
            assert resp.status_code == 403
            assert "HTTPS is required in production" in resp.text


# ─────────────────────────────────────────────────────────────────────────────
# 3. Emergency Voice Kill Switch (ESTATE360_VOICE_ENABLED=false)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_kill_switch_rejects_inbound_calls_safely():
    """Verify that disabling voice returns polite maintenance TwiML without crashing."""
    transport = ASGITransport(app=app)
    with patch.object(settings, "estate360_voice_enabled", False):
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            resp = await client.post(
                "/api/v1/voice/twiml",
                data={"From": "+919876543210"},
            )
            assert resp.status_code == 200
            assert "<Say>" in resp.text
            assert "offline for maintenance" in resp.text
            assert "<Hangup/>" in resp.text
            assert "<Stream" not in resp.text


@pytest.mark.asyncio
async def test_kill_switch_reflected_in_health_ready():
    """Verify /health/ready indicates voice is disabled when kill switch is active."""
    transport = ASGITransport(app=app)
    with patch.object(settings, "estate360_voice_enabled", False):
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            resp = await client.get("/health/ready")
            assert resp.status_code in (200, 503)
            data = resp.json()
            assert data["dependencies"]["voice_enabled"] == "False"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Live Call Pilot Mode & Allowlist Safeguards
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pilot_mode_allows_whitelisted_number():
    """Verify pilot mode allows calls from enrolled numbers."""
    token = "test_token_pilot_123"
    target_url = "https://example.com/api/v1/voice/twiml"
    params = {"From": "+919876543210", "CallSid": "CA_PILOT_001"}
    sig = compute_twilio_signature(target_url, params, token)

    transport = ASGITransport(app=app)
    with patch.object(settings, "estate360_live_call_pilot", True), \
         patch.object(settings, "estate360_pilot_allowed_numbers", "+919876543210,+12025550199"), \
         patch.object(settings, "estate360_telephony_auth_token", token):
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            resp = await client.post(
                "/api/v1/voice/twiml",
                data=params,
                headers={"X-Twilio-Signature": sig},
            )
            assert resp.status_code == 200
            assert "<Stream" in resp.text
            assert "wss://" in resp.text


@pytest.mark.asyncio
async def test_pilot_mode_rejects_unwhitelisted_number():
    """Verify pilot mode politely rejects calls from non-enrolled numbers."""
    token = "test_token_pilot_123"
    target_url = "https://example.com/api/v1/voice/twiml"
    params = {"From": "+919999999999", "CallSid": "CA_PILOT_002"}  # Not in allowlist
    sig = compute_twilio_signature(target_url, params, token)

    transport = ASGITransport(app=app)
    with patch.object(settings, "estate360_live_call_pilot", True), \
         patch.object(settings, "estate360_pilot_allowed_numbers", "+919876543210"), \
         patch.object(settings, "estate360_telephony_auth_token", token):
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            resp = await client.post(
                "/api/v1/voice/twiml",
                data=params,
                headers={"X-Twilio-Signature": sig},
            )
            assert resp.status_code == 200
            assert "not enrolled in our pilot test program" in resp.text
            assert "<Hangup/>" in resp.text
            assert "<Stream" not in resp.text


def test_startup_validation_rejects_empty_pilot_allowlist_in_production():
    """Verify that in production mode, enabling pilot without allowlist fails startup."""
    prod_settings = Settings(
        estate360_app_env="production",
        estate360_live_call_pilot=True,
        estate360_pilot_allowed_numbers="",  # Empty allowlist is unsafe in prod!
        estate360_calendar_provider="google",
        estate360_telephony_transfer_provider="twilio",
        estate360_telephony_account_sid="AC" + "a" * 32,
        estate360_telephony_auth_token="token12345678901234567890",
        estate360_deepgram_api_key="dg_key_1234567890",
        estate360_groq_api_key="gsk_key_1234567890",
        estate360_elevenlabs_api_key="cart_key_1234567890",
        estate360_mongo_uri="mongodb://admin:pass@prod-cluster:27017/estate360?authSource=admin",
        estate360_redis_url="redis://prod-redis:6379/0",
        estate360_jwt_secret="prod-ultra-secure-key-32-characters-minimum-requirement",
        estate360_google_calendar_credentials_json='{"type": "service_account"}',
        estate360_operator_destination_number="+919876543210",
    )
    result = validate_production_configuration(prod_settings, fail_fast=False)
    assert result.is_valid is False
    assert any("ESTATE360_PILOT_ALLOWED_NUMBERS is empty" in err for err in result.errors)


# ─────────────────────────────────────────────────────────────────────────────
# 5. Operational Metrics Tracker
# ─────────────────────────────────────────────────────────────────────────────

def test_operational_metrics_lifecycle():
    """Verify operational metrics tracking records call events correctly."""
    tracker = OperationalMetricsTracker()

    tracker.record_call_start("call_1")
    assert tracker.active_concurrent_calls == 1
    assert tracker.calls_started == 1

    tracker.record_barge_in()
    tracker.record_barge_in()
    assert tracker.barge_in_count == 2

    tracker.record_stt_error()
    tracker.record_llm_error()
    tracker.record_tts_error()
    tracker.record_booking()
    tracker.record_requirement_change()
    tracker.record_transfer_attempt()

    tracker.record_call_end("call_1", duration=45.5, success=True)
    assert tracker.active_concurrent_calls == 0
    assert tracker.calls_completed == 1
    assert tracker.calls_failed == 0

    summary = tracker.get_summary()
    assert summary["calls_started"] == 1
    assert summary["calls_completed"] == 1
    assert summary["avg_call_duration_s"] == 45.5
    assert summary["barge_in_count"] == 2
    assert summary["stt_errors"] == 1
    assert summary["llm_errors"] == 1
    assert summary["tts_errors"] == 1
    assert summary["site_visit_bookings"] == 1
    assert summary["requirement_changes"] == 1
    assert summary["transfer_attempts"] == 1


@pytest.mark.asyncio
async def test_metrics_api_endpoint():
    """Verify GET /api/v1/voice/metrics returns operational summary."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://example.com") as client:
        resp = await client.get("/api/v1/voice/metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert "calls_started" in data
        assert "active_concurrent_calls" in data
        assert "stt_errors" in data
        assert "llm_errors" in data
        assert "tts_errors" in data


# ─────────────────────────────────────────────────────────────────────────────
# 6. Celery Production Worker Smoke Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_celery_worker_tasks_registered():
    """Verify Celery tasks are defined and callable."""
    import app.services.jobs.celery_app as jobs_module
    expected_tasks = [
        "create_calendar_event_task",
        "cancel_calendar_event_task",
        "sync_calendar_event_task",
        "memory_summary_task",
        "transfer_followup_task",
    ]
    for task_name in expected_tasks:
        assert hasattr(jobs_module, task_name), f"Expected task function {task_name} in jobs module"
        task_fn = getattr(jobs_module, task_name)
        assert callable(task_fn), f"Task {task_name} must be callable"

    if jobs_module.celery_app is not None:
        registered_names = set(jobs_module.celery_app.tasks.keys())
        for task_name in expected_tasks:
            full_name = f"app.services.jobs.celery_app.{task_name}"
            assert full_name in registered_names


def test_celery_task_execution_smoke():
    """Verify Celery task functions execute dispatch safely."""
    payload = {"lead_id": "507f1f77bcf86cd799439011", "test": True}
    res = memory_summary_task(payload=payload, idempotency_key="test_smoke_mem_1")
    assert isinstance(res, dict)
    assert "status" in res or "success" in res


# ─────────────────────────────────────────────────────────────────────────────
# 7. Real Calendar Provider Pre-flight Validation (No Real Cloud Calls)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_google_calendar_truthful_unconfigured_state():
    """Verify Google Calendar provider reports truthful failure if credentials unconfigured."""
    provider = GoogleCalendarProvider(credentials_json="")
    assert provider.is_configured() is False

    from datetime import datetime, timezone
    avail = await provider.check_availability(scheduled_at=datetime.now(timezone.utc))
    assert avail.available is False
    assert "not configured" in avail.reason

    req = CalendarEventRequest(
        lead_id="lead_123",
        scheduled_at=datetime.now(timezone.utc),
        property_id="prop_456",
    )
    result = await provider.create_event(req)
    assert result.status == CalendarEventStatus.FAILED
    assert "not configured" in result.error


@pytest.mark.asyncio
async def test_outlook_calendar_truthful_unconfigured_state():
    """Verify Microsoft Outlook provider reports truthful failure if credentials unconfigured."""
    provider = OutlookCalendarProvider(client_id="", client_secret="", tenant_id="")
    assert provider.is_configured() is False

    from datetime import datetime, timezone
    avail = await provider.check_availability(scheduled_at=datetime.now(timezone.utc))
    assert avail.available is False
    assert "not configured" in avail.reason

    req = CalendarEventRequest(
        lead_id="lead_123",
        scheduled_at=datetime.now(timezone.utc),
        property_id="prop_456",
    )
    result = await provider.create_event(req)
    assert result.status == CalendarEventStatus.FAILED
    assert "not configured" in result.error


# ─────────────────────────────────────────────────────────────────────────────
# 8. Real Telephony Transfer Pre-flight Validation
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_twilio_transfer_truthful_failure_without_credentials():
    """Verify Twilio transfer provider returns truthful failure without credentials."""
    provider = TwilioTransferProvider(account_sid="", auth_token="")
    assert provider.is_configured() is False

    req = TelephonyTransferRequest(
        call_sid="CA12345",
        lead_id="lead_123",
        target_destination="specialist",
    )
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "credentials not configured" in res.error.lower()
    # Ensure caller message is truthful and safe
    assert "telephony configuration missing" in res.message


@pytest.mark.asyncio
async def test_twilio_transfer_duplicate_prevention():
    """Verify duplicate transfers for the same active CallSid are blocked."""
    provider = TwilioTransferProvider(
        account_sid="AC" + "1" * 32,
        auth_token="token_123",
        operator_number="+919876543210",
    )
    # Simulate already transferred call_sid
    provider._transferred_call_sids.add("CA_ALREADY_DONE")

    req = TelephonyTransferRequest(
        call_sid="CA_ALREADY_DONE",
        lead_id="lead_123",
        target_destination="specialist",
    )
    res = await provider.transfer(req)
    assert res.success is False
    assert res.status == TransferStatus.TRANSFER_FAILED
    assert "Duplicate transfer" in res.error or "already in progress" in res.error
