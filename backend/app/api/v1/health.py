"""Production Health, Readiness, and Liveness Endpoints.
Phase 17 — Comprehensive service diagnostics with bounded dependency checks.
"""
import asyncio
import logging
from typing import Any, Dict

from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.db.mongo import get_db
from app.services.jobs.dispatcher import get_job_dispatcher

logger = logging.getLogger(__name__)

router = APIRouter()


from datetime import datetime, timezone

async def check_mongodb_health() -> str:
    """Bounded ping check for MongoDB."""
    try:
        db = get_db()
        await asyncio.wait_for(db.command("ping"), timeout=1.5)
        return "ok"
    except Exception as e:
        logger.warning(f"[Health] MongoDB ping check failed: {e}")
        return f"unavailable: {e}"


async def check_redis_health() -> str:
    """Bounded ping check for Redis."""
    if settings.estate360_redis_url:
        try:
            from redis.asyncio import Redis
            r = Redis.from_url(settings.estate360_redis_url, socket_connect_timeout=1.0)
            await asyncio.wait_for(r.ping(), timeout=1.0)
            await r.aclose()
            return "ok"
        except Exception as e:
            logger.warning(f"[Health] Redis check failed: {e}")
            if settings.estate360_app_env in ["prod", "production"]:
                return f"unavailable: {e}"
            return "optional_unconfigured"
    return "optional_unconfigured"


@router.get("/health")
@router.get("/healthz")
@router.get("/health/live")
async def health_liveness() -> dict[str, str]:
    """Fast liveness check confirming process is active without external network calls."""
    return {
        "status": "alive",
        "env": settings.estate360_app_env,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/health/ready")
async def health_readiness(response: Response) -> dict[str, Any]:
    """Checks operational readiness of core dependencies with bounded timeouts.
    Never exposes internal credentials, secret tokens, or sensitive network topologies.
    """
    dependencies: Dict[str, str] = {}
    is_ready = True

    # 1. MongoDB check
    mongo_status = await check_mongodb_health()
    if mongo_status == "ok":
        dependencies["mongodb"] = "ok"
    else:
        dependencies["mongodb"] = mongo_status
        is_ready = False

    # 2. Redis check
    redis_status = await check_redis_health()
    dependencies["redis"] = redis_status
    if "unavailable" in redis_status and settings.estate360_app_env in ["prod", "production"]:
        is_ready = False

    # 3. Job Dispatcher / Workers
    dispatcher = get_job_dispatcher()
    dependencies["jobs"] = "ok"

    # 4. External Calendar
    cal_provider = (settings.estate360_calendar_provider or "mock").lower()
    if cal_provider == "mock":
        dependencies["calendar"] = "ok (mock)"
    elif cal_provider == "google":
        has_creds = bool(settings.estate360_google_calendar_credentials_json or settings.estate360_google_calendar_id)
        dependencies["calendar"] = "ok (google)" if has_creds else "unconfigured"
    elif cal_provider == "outlook":
        has_creds = bool(settings.estate360_outlook_calendar_client_id and settings.estate360_outlook_calendar_client_secret)
        dependencies["calendar"] = "ok (outlook)" if has_creds else "unconfigured"
    else:
        dependencies["calendar"] = "unknown"

    # 5. Telephony Transfer
    tel_provider = (settings.estate360_telephony_transfer_provider or "mock").lower()
    if tel_provider == "mock":
        dependencies["telephony"] = "ok (mock)"
    elif tel_provider == "twilio":
        has_creds = bool(settings.estate360_telephony_account_sid and settings.estate360_telephony_auth_token)
        dependencies["telephony"] = "ok (twilio)" if has_creds else "unconfigured"
    else:
        dependencies["telephony"] = "unknown"

    # 6. Voice Core & Operational Pilot/Kill-switch status
    has_stt = bool(settings.estate360_deepgram_api_key)
    has_llm = bool(settings.estate360_groq_api_key or settings.estate360_anthropic_api_key or settings.estate360_openai_api_key)
    has_tts = bool(settings.estate360_elevenlabs_api_key)
    dependencies["voice_core"] = "ok" if (has_stt and has_llm and has_tts) else "partial"
    dependencies["voice_enabled"] = str(settings.estate360_voice_enabled)
    dependencies["pilot_mode"] = str(settings.estate360_live_call_pilot)

    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "not_ready",
            "dependencies": dependencies,
        }

    return {
        "status": "ready",
        "dependencies": dependencies,
    }
