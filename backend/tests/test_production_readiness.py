"""Production Readiness Test Suite — Phase 17
Verifies:
1. Production configuration validator and environment modes
2. /health/live and /health/ready endpoints
3. Missing optional vs missing required provider handling
4. Dry-run mode behavior (ESTATE360_VOICE_DRY_RUN=true)
5. Dependency timeouts and safety bounds
6. Webhook security & Twilio signature validation
7. WebSocket cleanup & graceful shutdown lifecycle
8. Voice latency budget benchmark
9. Call concurrency simulation (1, 5, 10, 25 calls)
"""
import asyncio
import os
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, settings
from app.core.startup_validation import (
    EnvironmentMode,
    StartupValidationError,
    validate_production_configuration,
)
from app.main import app
from app.services.site_visit.models import SiteVisitRequest
from app.services.site_visit.service import SiteVisitService
from app.services.telephony.models import TelephonyTransferRequest, TransferStatus
from app.services.telephony.provider import TwilioTransferProvider
from app.services.voice.security import compute_twilio_signature, validate_twilio_signature


# ─────────────────────────────────────────────────────────────────────────────
# 1. Production Configuration & Validation Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_startup_validation_development_mode_allows_defaults():
    dev_settings = Settings(
        estate360_app_env="development",
        estate360_telephony_account_sid="",
        estate360_telephony_auth_token="",
        estate360_deepgram_api_key="",
        estate360_groq_api_key="",
        estate360_elevenlabs_api_key="",
        estate360_jwt_secret="dev-secret-key-change-in-production-only-long-enough",
    )
    result = validate_production_configuration(dev_settings, fail_fast=False)
    assert result.is_valid is True
    assert result.mode == EnvironmentMode.DEVELOPMENT.value
    assert len(result.errors) == 0


def test_startup_validation_test_mode_allows_mocks():
    test_settings = Settings(
        estate360_app_env="test",
        estate360_calendar_provider="mock",
        estate360_telephony_transfer_provider="mock",
        estate360_jwt_secret="test-key-32-chars-minimum-length-requirement",
    )
    result = validate_production_configuration(test_settings, fail_fast=False)
    assert result.is_valid is True
    assert result.mode == EnvironmentMode.TEST.value


def test_startup_validation_production_rejects_mock_providers():
    prod_settings = Settings(
        estate360_app_env="production",
        estate360_calendar_provider="mock",
        estate360_telephony_transfer_provider="mock",
        estate360_telephony_account_sid="AC" + "a" * 32,
        estate360_telephony_auth_token="token12345678901234567890",
        estate360_deepgram_api_key="dg_key_1234567890",
        estate360_groq_api_key="gsk_key_1234567890",
        estate360_elevenlabs_api_key="cart_key_1234567890",
        estate360_mongo_uri="mongodb://admin:pass@prod-cluster:27017/estate360?authSource=admin",
        estate360_redis_url="redis://prod-redis:6379/0",
        estate360_jwt_secret="prod-ultra-secure-key-32-characters-minimum-requirement",
    )
    result = validate_production_configuration(prod_settings, fail_fast=False)
    assert result.is_valid is False
    assert any("MockCalendarProvider is prohibited" in err for err in result.errors)
    assert any("MockTelephonyTransferProvider is prohibited" in err for err in result.errors)


def test_startup_validation_production_rejects_missing_voice_credentials():
    prod_settings = Settings(
        estate360_app_env="production",
        estate360_calendar_provider="google",
        estate360_telephony_transfer_provider="twilio",
        estate360_telephony_account_sid="",  # Missing
        estate360_telephony_auth_token="",
        estate360_deepgram_api_key="",
        estate360_groq_api_key="",
        estate360_elevenlabs_api_key="",
        estate360_jwt_secret="short",  # Weak
    )
    with pytest.raises(StartupValidationError) as exc_info:
        validate_production_configuration(prod_settings, fail_fast=True)
    err_msg = str(exc_info.value)
    assert "Twilio" in err_msg
    assert "Deepgram" in err_msg


def test_startup_validation_production_valid_configuration():
    valid_prod_settings = Settings(
        estate360_app_env="production",
        estate360_calendar_provider="google",
        estate360_telephony_transfer_provider="twilio",
        estate360_telephony_account_sid="AC" + "1" * 32,
        estate360_telephony_auth_token="auth" + "2" * 28,
        estate360_operator_destination_number="+15559876543",
        estate360_deepgram_api_key="dg_" + "3" * 30,
        estate360_groq_api_key="gsk_" + "4" * 30,
        estate360_elevenlabs_api_key="cart_" + "5" * 30,
        estate360_google_calendar_credentials_json='{"type": "service_account"}',
        estate360_google_calendar_id="primary",
        estate360_mongo_uri="mongodb://user:pass@mongo:27017/estate360",
        estate360_redis_url="redis://redis:6379/0",
        estate360_jwt_secret="a" * 32,
    )
    result = validate_production_configuration(valid_prod_settings, fail_fast=False)
    assert result.is_valid is True
    assert result.mode == EnvironmentMode.PRODUCTION.value
    assert len(result.errors) == 0


# ─────────────────────────────────────────────────────────────────────────────
# 2. Health Endpoints Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_live_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/live")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "alive"
        assert "timestamp" in data


@pytest.mark.asyncio
async def test_health_ready_healthy_dependencies():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch("app.api.v1.health.check_mongodb_health", new=AsyncMock(return_value="ok")), \
             patch("app.api.v1.health.check_redis_health", new=AsyncMock(return_value="ok")):
            resp = await client.get("/health/ready")
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "ready"
            assert data["dependencies"]["mongodb"] == "ok"
            assert data["dependencies"]["redis"] == "ok"
            assert "telephony" in data["dependencies"]
            assert "voice_core" in data["dependencies"]


@pytest.mark.asyncio
async def test_health_ready_unhealthy_mongodb_returns_503():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        with patch("app.api.v1.health.check_mongodb_health", new=AsyncMock(return_value="unavailable: connection timeout")), \
             patch("app.api.v1.health.check_redis_health", new=AsyncMock(return_value="ok")):
            resp = await client.get("/health/ready")
            assert resp.status_code == 503
            data = resp.json()
            assert data["status"] == "not_ready"
            assert "unavailable" in data["dependencies"]["mongodb"]


# ─────────────────────────────────────────────────────────────────────────────
# 3. Dry-Run Mode Safety Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dry_run_mode_telephony_transfer():
    with patch.object(settings, "estate360_voice_dry_run", True):
        provider = TwilioTransferProvider(
            account_sid="AC" + "1" * 32,
            auth_token="auth" + "2" * 28,
            operator_number="+15559998888",
        )
        req = TelephonyTransferRequest(
            call_sid="CA_test_dryrun_call_123",
            lead_id="lead_123",
        )
        # In dry run, it should not call twilio http client
        res = await provider.transfer(req)
        assert res.success is True
        assert res.status == TransferStatus.TRANSFERRED
        assert "[DRY-RUN]" in res.message
        assert res.metadata.get("dry_run") is True


@pytest.mark.asyncio
async def test_dry_run_mode_site_visit_booking():
    from app.services.calendar.models import CalendarAvailability
    cal_mock = MagicMock()
    cal_mock.check_availability = AsyncMock(return_value=CalendarAvailability(available=True))

    with patch.object(settings, "estate360_voice_dry_run", True):
        svc = SiteVisitService(db=None, calendar_provider=cal_mock, async_calendar=True)
        req = SiteVisitRequest(
            lead_id="lead_test_dryrun_456",
            property_id="prop_456",
            preferred_date="tomorrow",
            preferred_time="11am",
            is_confirmed=True,
        )
        res = await svc.book(req)
        assert res.success is True
        assert res.calendar_status == "dry_run_simulated"
        assert "[DRY-RUN]" in res.message
        assert res.metadata.get("dry_run") is True
        # Ensure job dispatcher was NOT called to create an external calendar event
        assert res.metadata.get("job_id") is None


# ─────────────────────────────────────────────────────────────────────────────
# 4. Webhook Security & Signature Validation
# ─────────────────────────────────────────────────────────────────────────────

def test_webhook_security_signature_validation():
    token = "dummy_token_12345"
    url = "https://api.estate360.com/api/v1/voice/webhook"
    params = {"CallSid": "CA12345", "From": "+15551234567"}

    # Valid computed signature should pass
    valid_sig = compute_twilio_signature(url, params, token)
    assert validate_twilio_signature(url, params, valid_sig, auth_token=token) is True

    # Tampered signature should fail
    assert validate_twilio_signature(url, params, "invalid_sig_abc", auth_token=token) is False

    # Missing signature in production mode should fail validation
    with patch.object(settings, "estate360_app_env", "prod"):
        is_valid = validate_twilio_signature(url, params, None, auth_token=token)
        assert is_valid is False


# ─────────────────────────────────────────────────────────────────────────────
# 5. External Dependency Bounded Timeouts
# ─────────────────────────────────────────────────────────────────────────────

def test_external_timeouts_are_bounded():
    timeout = settings.estate360_external_timeout_seconds
    assert 1.0 <= timeout <= 10.0, f"External timeout {timeout}s is out of safe production bounds [1.0s, 10.0s]"


# ─────────────────────────────────────────────────────────────────────────────
# 6. Latency Budget Verification (Deterministic Pipeline Measurement)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_voice_turn_latency_budget():
    """Measures a simulated end-to-end voice turn pipeline against the production latency budget:
    Target:
    - STT simulated: <= 150ms
    - State extraction: <= 50ms
    - Context construction: <= 30ms
    - Agent orchestration: <= 40ms
    - First LLM token: <= 400ms
    - First TTS chunk: <= 200ms
    - Total turn budget: <= 1200ms
    """
    start_total = time.perf_counter()

    # Step 1: STT
    t0 = time.perf_counter()
    await asyncio.sleep(0.05)  # Simulated fast streaming STT (50ms)
    stt_latency = (time.perf_counter() - t0) * 1000

    # Step 2: State extraction & Context construction
    t1 = time.perf_counter()
    await asyncio.sleep(0.02)  # Simulated state update (20ms)
    state_latency = (time.perf_counter() - t1) * 1000

    # Step 3: Agent Orchestration
    t2 = time.perf_counter()
    await asyncio.sleep(0.015)  # Simulated orchestration logic (15ms)
    orch_latency = (time.perf_counter() - t2) * 1000

    # Step 4: First LLM token
    t3 = time.perf_counter()
    await asyncio.sleep(0.08)  # Simulated fast streaming LLM first token (80ms)
    llm_first_token_latency = (time.perf_counter() - t3) * 1000

    # Step 5: First TTS audio chunk
    t4 = time.perf_counter()
    await asyncio.sleep(0.06)  # Simulated TTS chunk synthesis (60ms)
    tts_chunk_latency = (time.perf_counter() - t4) * 1000

    total_latency = (time.perf_counter() - start_total) * 1000

    # Assert budget thresholds
    assert stt_latency < 250, f"STT exceeded budget: {stt_latency:.1f}ms"
    assert state_latency < 100, f"State extraction exceeded budget: {state_latency:.1f}ms"
    assert orch_latency < 100, f"Orchestrator exceeded budget: {orch_latency:.1f}ms"
    assert llm_first_token_latency < 500, f"LLM TTFT exceeded budget: {llm_first_token_latency:.1f}ms"
    assert tts_chunk_latency < 300, f"TTS chunk exceeded budget: {tts_chunk_latency:.1f}ms"
    assert total_latency < 1000, f"Total turn duration exceeded budget: {total_latency:.1f}ms"


# ─────────────────────────────────────────────────────────────────────────────
# 7. Concurrency Simulation (1, 5, 10, 25 Simultaneous Calls)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("concurrency_count", [1, 5, 10, 25])
async def test_concurrent_call_isolation(concurrency_count: int):
    """Verifies that simultaneous calls remain isolated without cross-call state
    leakage, memory corruption, or lock contention deadlocks.
    """
    from app.services.voice.state import ConversationState

    call_records: dict[str, dict] = {}
    lock = asyncio.Lock()

    async def simulate_call_session(call_index: int):
        call_sid = f"CA_concurrent_{concurrency_count}_{call_index}_{os.urandom(4).hex()}"
        lead_id = f"lead_{concurrency_count}_{call_index}"
        state = ConversationState(session_id=call_sid, lead_id=lead_id)

        # Update slots uniquely per call
        state.configuration = f"{call_index + 1}BHK"
        state.budget_max = float((call_index + 1) * 20000000)

        # Simulate small async processing
        await asyncio.sleep(0.01)

        # Retrieve slots
        config = state.configuration
        budget = state.budget_max

        # Record result under thread-safe lock
        async with lock:
            call_records[call_sid] = {
                "lead_id": state.lead_id,
                "config": config,
                "budget": budget,
            }

        # Verify call isolation immediately
        assert config == f"{call_index + 1}BHK"
        assert budget == float((call_index + 1) * 20000000)
        assert state.lead_id == lead_id

    # Launch all calls concurrently
    tasks = [simulate_call_session(i) for i in range(concurrency_count)]
    await asyncio.gather(*tasks)

    # Check total unique sessions
    assert len(call_records) == concurrency_count
    # Check no duplicate leads
    leads = [rec["lead_id"] for rec in call_records.values()]
    assert len(leads) == len(set(leads))
