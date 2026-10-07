"""Central settings, loaded from environment variables.

Naming follows the Project Rulebook convention: ESTATE360_<SERVICE>_<VARIABLE>.
See .env.example at the repo root for the full variable list.
"""
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    estate360_app_port: int = 8000
    estate360_app_env: str = "dev"

    # Mongo
    estate360_mongo_uri: str = "mongodb://localhost:27017"
    estate360_mongo_db_name: str = "estate360"

    # Redis (cache, Celery broker, event bus)
    estate360_redis_url: str = "redis://localhost:6379/0"

    # Qdrant
    estate360_qdrant_url: str = "http://localhost:6333"

    # Auth
    estate360_jwt_secret: str = "change-me-in-env"
    estate360_jwt_algorithm: str = "HS256"
    estate360_jwt_expiry_minutes: int = 60

    # LLM providers
    estate360_anthropic_api_key: str = ""
    estate360_openai_api_key: str = ""
    estate360_groq_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "ESTATE360_GROQ_API_KEY",
            "estate360_groq_api_key",
            "GROQ_API_KEY",
            "groq_api_key",
        ),
    )
    estate360_groq_model: str = Field(
        default="qwen/qwen3.8-27b",
        validation_alias=AliasChoices(
            "ESTATE360_GROQ_MODEL",
            "estate360_groq_model",
            "GROQ_MODEL",
            "groq_model",
        ),
    )

    # Voice AI
    estate360_deepgram_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "ESTATE360_DEEPGRAM_API_KEY",
            "estate360_deepgram_api_key",
            "DEEPGRAM_API_KEY",
            "deepgram_api_key",
        ),
    )
    estate360_deepgram_model: str = Field(
        default="nova-2",
        validation_alias=AliasChoices(
            "ESTATE360_DEEPGRAM_MODEL",
            "estate360_deepgram_model",
            "DEEPGRAM_MODEL",
            "deepgram_model",
        ),
    )
    estate360_elevenlabs_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "ESTATE360_ELEVENLABS_API_KEY",
            "estate360_elevenlabs_api_key",
            "ELEVENLABS_API_KEY",
            "elevenlabs_api_key",
        ),
    )
    estate360_elevenlabs_model: str = Field(
        default="eleven_turbo_v2_5",
        validation_alias=AliasChoices(
            "ESTATE360_ELEVENLABS_MODEL",
            "estate360_elevenlabs_model",
            "ELEVENLABS_MODEL",
            "elevenlabs_model",
        ),
    )
    estate360_elevenlabs_voice_id: str = Field(
        default="21m00Tcm4TlvDq8ikWAM",  # Standard Rachel voice
        validation_alias=AliasChoices(
            "ESTATE360_ELEVENLABS_VOICE_ID",
            "estate360_elevenlabs_voice_id",
            "ELEVENLABS_VOICE_ID",
            "elevenlabs_voice_id",
        ),
    )

    # Telephony (provider TBD — HLD Open Question / PRD Q-1)
    estate360_telephony_provider: str = ""
    estate360_telephony_account_sid: str = ""
    estate360_telephony_auth_token: str = ""

    # WhatsApp (Meta Cloud API)
    estate360_whatsapp_access_token: str = ""
    estate360_whatsapp_phone_number_id: str = ""

    # Email
    estate360_sendgrid_api_key: str = ""

    # Governance — calling hours (TRAI hard rule, not overridable via config)
    estate360_governance_calling_hour_start: int = 9   # 09:00 IST
    estate360_governance_calling_hour_end: int = 21    # 21:00 IST

    # External Calendar (Phase 15 — mock | google | outlook)
    estate360_calendar_provider: str = "mock"
    estate360_google_calendar_credentials_json: str = ""
    estate360_google_calendar_id: str = "primary"
    estate360_outlook_calendar_client_id: str = ""
    estate360_outlook_calendar_client_secret: str = ""
    estate360_outlook_calendar_tenant_id: str = ""
    estate360_outlook_calendar_user_id: str = ""

    # Telephony Transfer (Phase 15 — mock | twilio | exotel)
    estate360_telephony_transfer_provider: str = "mock"
    estate360_operator_destination_number: str = ""
    estate360_twilio_from_number: str = ""

    # Timezone (default Asia/Kolkata)
    estate360_office_timezone: str = "Asia/Kolkata"

    # Production Voice Safety & Timeouts (Phase 17)
    estate360_voice_dry_run: bool = False
    estate360_external_timeout_seconds: float = 5.0

    # Live Call Pilot & Operational Controls (Phase 18)
    estate360_voice_enabled: bool = True
    estate360_live_call_pilot: bool = False
    estate360_pilot_allowed_numbers: str = ""
    estate360_max_pilot_call_duration_seconds: int = 300
    estate360_max_concurrent_pilot_calls: int = 2

    @property
    def is_production(self) -> bool:
        return self.estate360_app_env.lower() in ("prod", "production")


settings = Settings()

