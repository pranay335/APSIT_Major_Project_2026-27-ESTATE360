"""Production Startup & Configuration Validator.
Phase 17 — Verifies environment readiness, security parameters, cloud credentials,
and operational boundaries across development, test, and production modes.
"""
from enum import Enum
import logging
from typing import Any, Dict, List

from pydantic import BaseModel, Field

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EnvironmentMode(str, Enum):
    """Supported Estate360 runtime environment modes."""
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"

    @classmethod
    def from_str(cls, val: str) -> "EnvironmentMode":
        normalized = (val or "").strip().lower()
        if normalized in ["prod", "production"]:
            return cls.PRODUCTION
        elif normalized in ["test", "testing"]:
            return cls.TEST
        return cls.DEVELOPMENT


class StartupValidationError(RuntimeError):
    """Raised when application startup configuration validation fails."""
    pass


class ValidationResult(BaseModel):
    """Structured report of configuration validation."""
    valid: bool
    mode: str
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    component_status: Dict[str, str] = Field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return self.valid


def validate_production_configuration(settings: Settings, fail_fast: bool = False) -> ValidationResult:
    """Validates application configuration against operational requirements.
    In production mode, strictly enforces cloud credentials and rejects mock providers.
    Never exposes or logs secret tokens, keys, or passwords.
    """
    env_str = getattr(settings, "estate360_app_env", None) or getattr(settings, "estate360_env", "development")
    mode = EnvironmentMode.from_str(env_str)
    errors: list[str] = []
    warnings: list[str] = []
    status: dict[str, str] = {}

    # 1. MongoDB
    has_mongo = bool(settings.estate360_mongo_uri and settings.estate360_mongo_db_name)
    status["mongodb"] = "configured" if has_mongo else "missing"
    if not has_mongo:
        errors.append("MongoDB URI or database name is not configured.")

    # 2. Redis
    has_redis = bool(settings.estate360_redis_url)
    status["redis"] = "configured" if has_redis else "missing"
    if not has_redis and mode == EnvironmentMode.PRODUCTION:
        errors.append("Redis URL is required in production for distributed locking and worker queuing.")

    # 3. JWT Security
    jwt_secret = settings.estate360_jwt_secret
    is_weak_jwt = not jwt_secret or jwt_secret in ["change-me-in-env", "secret", "default"] or len(jwt_secret) < 16
    status["jwt_auth"] = "secure" if not is_weak_jwt else "weak_or_default"
    if is_weak_jwt:
        if mode == EnvironmentMode.PRODUCTION:
            errors.append("Production requires a strong, non-default ESTATE360_JWT_SECRET (min 16 chars).")
        else:
            warnings.append("Using default or weak JWT secret in non-production mode.")

    # 4. Voice Core (Twilio / STT / LLM / TTS)
    has_twilio = bool(settings.estate360_telephony_account_sid and settings.estate360_telephony_auth_token)
    status["twilio_auth"] = "configured" if has_twilio else "missing"

    has_stt = bool(settings.estate360_deepgram_api_key)
    status["stt_deepgram"] = "configured" if has_stt else "missing"

    has_llm = bool(
        settings.estate360_groq_api_key
        or settings.estate360_anthropic_api_key
        or settings.estate360_openai_api_key
    )
    status["llm_provider"] = "configured" if has_llm else "missing"

    has_tts = bool(settings.estate360_elevenlabs_api_key)
    status["tts_elevenlabs"] = "configured" if has_tts else "missing"

    if mode == EnvironmentMode.PRODUCTION:
        if not has_twilio:
            errors.append("Twilio Account SID and Auth Token must be configured in production.")
        if not has_stt:
            errors.append("Deepgram STT API Key is required in production.")
        if not has_llm:
            errors.append("At least one LLM API Key (Groq, Anthropic, or OpenAI) is required in production.")
        if not has_tts:
            errors.append("ElevenLabs TTS API Key is required in production.")

    # 5. External Calendar
    cal_provider = (settings.estate360_calendar_provider or "mock").lower()
    status["calendar_provider"] = cal_provider
    if mode == EnvironmentMode.PRODUCTION and cal_provider == "mock":
        errors.append("MockCalendarProvider is prohibited in production. Configure 'google' or 'outlook'.")

    if cal_provider == "google":
        has_google = bool(settings.estate360_google_calendar_credentials_json or settings.estate360_google_calendar_id)
        status["google_calendar"] = "configured" if has_google else "missing"
        if not has_google:
            errors.append("Google Calendar is selected but credentials or calendar ID are missing.")
    elif cal_provider == "outlook":
        has_outlook = bool(
            settings.estate360_outlook_calendar_client_id
            and settings.estate360_outlook_calendar_client_secret
            and settings.estate360_outlook_calendar_tenant_id
        )
        status["outlook_calendar"] = "configured" if has_outlook else "missing"
        if not has_outlook:
            errors.append("Outlook Calendar is selected but Client ID, Secret, or Tenant ID are missing.")

    # 6. Telephony Transfer
    tel_provider = (settings.estate360_telephony_transfer_provider or "mock").lower()
    status["telephony_transfer_provider"] = tel_provider
    if mode == EnvironmentMode.PRODUCTION and tel_provider == "mock":
        errors.append("MockTelephonyTransferProvider is prohibited in production. Configure 'twilio'.")

    if tel_provider == "twilio":
        has_dest = bool(settings.estate360_operator_destination_number)
        status["operator_destination"] = "configured" if has_dest else "missing"
        if not has_dest:
            errors.append("Twilio live transfer is enabled but operator destination phone number is missing.")

    # 7. Live Pilot & Operational Controls (Phase 18)
    voice_enabled = getattr(settings, "estate360_voice_enabled", True)
    status["voice_enabled"] = "enabled" if voice_enabled else "disabled"
    if not voice_enabled:
        warnings.append("Emergency Kill Switch is ACTIVE: estate360_voice_enabled is False. Inbound calls will be politely rejected.")

    is_pilot = getattr(settings, "estate360_live_call_pilot", False)
    status["live_call_pilot"] = "active" if is_pilot else "disabled"
    if is_pilot:
        pilot_numbers = getattr(settings, "estate360_pilot_allowed_numbers", "").strip()
        status["pilot_allowlist"] = "configured" if pilot_numbers else "empty"
        if not pilot_numbers and mode == EnvironmentMode.PRODUCTION:
            errors.append("ESTATE360_LIVE_CALL_PILOT is enabled in production but ESTATE360_PILOT_ALLOWED_NUMBERS is empty. An explicit allowlist is required to prevent toll abuse.")

    is_valid = len(errors) == 0
    if fail_fast and not is_valid:
        raise StartupValidationError(f"Configuration validation failed: {'; '.join(errors)}")

    return ValidationResult(
        valid=is_valid,
        mode=mode.value,
        errors=errors,
        warnings=warnings,
        component_status=status,
    )
