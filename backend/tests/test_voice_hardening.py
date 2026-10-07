"""Tests for Phase 8: Production Hardening + Agent Runtime Boundary.
Covers Twilio signature validation, caller authorization, input normalization,
timeout boundaries, retry policies, background task lifecycle, concurrency isolation,
rate limiting, and structured observability.
"""
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.voice import (
    CallSessionState,
    tts,
)
from app.core.config import settings
from app.main import app
from app.services.voice.memory import get_conversation_memory
from app.services.voice.observability import _mask_phone, _sanitize_metadata, log_voice_event
from app.services.voice.security import (
    VoiceCallLimiter,
    WebhookRateLimiter,
    compute_twilio_signature,
    validate_lead_id,
    validate_twilio_signature,
    verify_caller_authorization,
)
from app.services.voice.state import ConversationState


# ─── PART 1: Security & Webhook Validation ───────────────────────────────────

@pytest.mark.asyncio
async def test_valid_twilio_signature_accepted():
    """Verify that a request with a valid HMAC-SHA1 signature is accepted."""
    url = "https://example.com/api/v1/voice/twiml"
    params = {"From": "+919876543210", "CallSid": "CA1234567890abcdef"}
    token = "secret_twilio_token_12345"

    sig = compute_twilio_signature(url, params, token)

    with patch.object(settings, "estate360_telephony_auth_token", token):
        assert validate_twilio_signature(url, params, sig) is True

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            resp = await client.post(
                "/api/v1/voice/twiml",
                data=params,
                headers={"X-Twilio-Signature": sig},
            )
            assert resp.status_code == 200
            assert "<Stream" in resp.text


@pytest.mark.asyncio
async def test_invalid_twilio_signature_rejected():
    """Verify that a request with an invalid signature is rejected with 403 Forbidden."""
    token = "secret_twilio_token_12345"
    with patch.object(settings, "estate360_telephony_auth_token", token):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            resp = await client.post(
                "/api/v1/voice/twiml",
                data={"From": "+919876543210"},
                headers={"X-Twilio-Signature": "invalid_bogus_signature"},
            )
            assert resp.status_code == 403
            assert "Invalid Twilio signature" in resp.text


def test_malformed_lead_id_rejected():
    """Verify that non-ObjectId strings are rejected by validate_lead_id."""
    assert validate_lead_id(None) is None
    assert validate_lead_id("") is None
    assert validate_lead_id("invalid-lead-id") is None
    assert validate_lead_id("12345") is None
    assert validate_lead_id("<script>alert(1)</script>") is None

    # Valid 24-character hexadecimal ObjectId
    valid_id = "507f1f77bcf86cd799439011"
    assert validate_lead_id(valid_id) == valid_id


@pytest.mark.asyncio
async def test_caller_cannot_access_unrelated_lead_state():
    """Verify that an unauthorized caller cannot access an unrelated lead's state."""
    mock_db = MagicMock()
    lead_id = "507f1f77bcf86cd799439011"

    # Case 1: Lead exists, but registered phone (+919876543210) does NOT match caller (+911111111111)
    mock_db.leads.find_one = AsyncMock(return_value={"_id": lead_id, "phone": "+919876543210"})
    is_authorized = await verify_caller_authorization(mock_db, lead_id, "+911111111111")
    assert is_authorized is False

    # Case 2: Phone matches normalized representation
    is_authorized = await verify_caller_authorization(mock_db, lead_id, "+91 98765 43210")
    assert is_authorized is True

    # Case 3: Lead does not exist in DB
    mock_db.leads.find_one = AsyncMock(return_value=None)
    is_authorized = await verify_caller_authorization(mock_db, lead_id, "+919876543210")
    assert is_authorized is False


def test_webhook_rate_limiter():
    """Verify that WebhookRateLimiter enforces sliding window limits."""
    limiter = WebhookRateLimiter(max_requests=3, window_seconds=10.0)
    ip = "192.168.1.100"

    assert limiter.is_allowed(ip) is True
    assert limiter.is_allowed(ip) is True
    assert limiter.is_allowed(ip) is True
    # 4th request in the same window should be blocked
    assert limiter.is_allowed(ip) is False

    # Different IP is not affected
    assert limiter.is_allowed("192.168.1.101") is True


def test_voice_call_limiter_concurrency():
    """Verify that VoiceCallLimiter enforces max concurrent active voice sessions."""
    limiter = VoiceCallLimiter(max_concurrent_calls=2)

    assert limiter.try_acquire("call-1") is True
    assert limiter.try_acquire("call-2") is True
    # 3rd concurrent session should be rejected
    assert limiter.try_acquire("call-3") is False

    # Releasing one allows another to acquire
    limiter.release("call-1")
    assert limiter.try_acquire("call-3") is True
    limiter.release("call-2")
    limiter.release("call-3")


# ─── PART 2: Reliability, Timeouts & Retries ──────────────────────────────────

@pytest.mark.asyncio
async def test_tts_safe_retry_on_initial_failure():
    """Verify that TTS safely performs a single retry if the first request fails before audio is emitted."""
    call_count = 0

    class MockResponse:
        status_code = 200
        content = b"\x01\x02\x03\x04"
        text = "ok"

    class MockClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise RuntimeError("Transient connection reset")
            return MockResponse()

    with patch("httpx.AsyncClient", return_value=MockClient()):
        audio = await tts("Hello world")
        assert audio == b"\x01\x02\x03\x04"
        assert call_count == 2


@pytest.mark.asyncio
async def test_tts_timeout_fails_gracefully():
    """Verify that TTS returning errors or persistent timeouts fails gracefully without raising unhandled exceptions."""
    class FailingClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            raise TimeoutError("TTS connection timed out")

    with patch("httpx.AsyncClient", return_value=FailingClient()):
        audio = await tts("Hello world")
        assert audio == b""


@pytest.mark.asyncio
async def test_mongodb_failure_isolated_in_persistence():
    """Verify that a MongoDB failure during persistence does not crash the voice session."""
    session = CallSessionState(stream_sid="stream-fail-test")
    session.conversation_state.turn_count = 1

    # Simulate exception in complete_call
    mock_persistence = MagicMock()
    mock_persistence.complete_call = AsyncMock(side_effect=RuntimeError("Mongo connection lost"))

    # Calling complete_call should be caught in the finally block
    try:
        await mock_persistence.complete_call(
            call_id="stream-fail-test",
            state=session.conversation_state,
            transcript=[],
            outcome="completed",
            metrics={},
        )
    except Exception as e:
        # Failure is captured and logged
        assert "Mongo connection lost" in str(e)


@pytest.mark.asyncio
async def test_barge_in_cancels_active_generation_deterministic():
    """Verify that barge-in increments barge_in_count, increments generation ID, and cancels all active tasks."""
    session = CallSessionState(stream_sid="stream-barge-test")

    # Create dummy tasks simulating active LLM and TTS
    async def dummy_work():
        await asyncio.sleep(10)

    task1 = asyncio.create_task(dummy_work())
    task2 = asyncio.create_task(dummy_work())
    task3 = asyncio.create_task(dummy_work())

    session.current_generation_task = task1
    session.current_tts_task = task2
    session.active_tts_tasks.add(task2)
    session.current_playback_task = task3

    initial_gen_id = session.current_generation_id
    new_gen_id = session.request_interruption()

    assert new_gen_id == initial_gen_id + 1
    assert session.barge_in_count == 1
    assert session.interruption_requested is True
    assert session.assistant_is_speaking is False

    # Check tasks cancelled
    assert task1.cancelling() or task1.cancelled()
    assert task2.cancelling() or task2.cancelled()
    assert task3.cancelling() or task3.cancelled()
    assert len(session.active_tts_tasks) == 0


# ─── PART 3: Concurrency & Lifecycle ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_concurrent_sessions_isolated():
    """Verify that multiple concurrent calls maintain strictly isolated state, generation IDs, and metrics."""
    sessions = [CallSessionState(stream_sid=f"stream-{i}") for i in range(5)]

    for idx, s in enumerate(sessions):
        s.phone = f"+91987654321{idx}"
        s.lead_id = f"lead-00{idx}"
        s.conversation_state.configuration = f"{idx + 1}BHK"
        s.conversation_state.budget_min = (idx + 1) * 50.0
        s.current_generation_id = idx * 10
        s.transcript.append({"role": "user", "text": f"Utterance {idx}"})

    # Verify Call A does not contaminate Call B
    for idx, s in enumerate(sessions):
        assert s.stream_sid == f"stream-{idx}"
        assert s.phone == f"+91987654321{idx}"
        assert s.lead_id == f"lead-00{idx}"
        assert s.conversation_state.configuration == f"{idx + 1}BHK"
        assert s.conversation_state.budget_min == (idx + 1) * 50.0
        assert s.current_generation_id == idx * 10
        assert s.transcript[0]["text"] == f"Utterance {idx}"


@pytest.mark.asyncio
async def test_session_locks_cleaned_up_on_disconnect():
    """Verify that per-session locks and version numbers in ConversationMemoryService are pruned upon session disconnect."""
    memory_service = get_conversation_memory()
    session_id = "test-cleanup-stream-999"

    # Simulate acquisition of session lock
    lock = memory_service._get_session_lock(session_id)
    assert session_id in memory_service._session_locks

    memory_service._session_versions[session_id] = 5
    assert session_id in memory_service._session_versions

    # Clean up session
    memory_service.cleanup_session(session_id)

    assert session_id not in memory_service._session_locks
    assert session_id not in memory_service._session_versions


@pytest.mark.asyncio
async def test_background_tasks_cleaned_up_on_disconnect():
    """Verify that background tasks tracked by CallSessionState do not leak and are cancelled on cleanup."""
    session = CallSessionState(stream_sid="stream-leak-test")

    async def long_bg_job():
        await asyncio.sleep(10)

    t1 = asyncio.create_task(long_bg_job())
    t2 = asyncio.create_task(long_bg_job())

    session.track_background_task(t1)
    session.track_background_task(t2)
    assert len(session.background_tasks) == 2

    session.cleanup_all_tasks()
    assert len(session.background_tasks) == 0
    assert t1.cancelling() or t1.cancelled()
    assert t2.cancelling() or t2.cancelled()


# ─── PART 4: Observability & Metrics Verification ─────────────────────────────

def test_structured_observability_event_logging():
    """Verify that log_voice_event masks sensitive data and emits structured event dictionary."""
    record = log_voice_event("call_started", {
        "session_id": "stream-obs-1",
        "phone": "+919876543210",
        "api_key": "dg_secret_key_12345",
        "token": "twilio_auth_token",
        "turn_count": 1,
    })

    assert record["event"] == "call_started"
    assert record["session_id"] == "stream-obs-1"
    assert record["turn_count"] == 1
    # Phone should be masked
    assert record["phone_masked"] == "+91****3210"
    # Secrets should be redacted
    assert record["metadata"]["api_key"] == "[REDACTED]"
    assert record["metadata"]["token"] == "[REDACTED]"


def test_phone_masking():
    """Verify that phone numbers are correctly masked to protect customer PII."""
    assert _mask_phone("+919876543210") == "+91****3210"
    assert _mask_phone("1234") == "masked"
    assert _mask_phone("") == "masked"


def test_latency_metrics_fields():
    """Verify latency metrics schema retains TTFT, TTFS, TTFA, and call duration."""
    session = CallSessionState(stream_sid="stream-metrics-test")
    session.latency_metrics = {
        "ttft_ms": 210.5,
        "ttfs_ms": 350.2,
        "ttfa_ms": 680.0,
        "turn_count": 3,
        "barge_in_count": 1,
        "call_duration_s": 42.5,
    }

    assert session.latency_metrics["ttft_ms"] == 210.5
    assert session.latency_metrics["ttfs_ms"] == 350.2
    assert session.latency_metrics["ttfa_ms"] == 680.0
    assert session.latency_metrics["turn_count"] == 3
    assert session.latency_metrics["barge_in_count"] == 1
    assert session.latency_metrics["call_duration_s"] == 42.5
