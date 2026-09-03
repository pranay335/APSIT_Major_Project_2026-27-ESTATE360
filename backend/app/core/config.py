"""Central settings, loaded from environment variables.

Naming follows the Project Rulebook convention: NEXUS_<SERVICE>_<VARIABLE>.
See .env.example at the repo root for the full variable list.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    nexus_app_port: int = 8000
    nexus_app_env: str = "dev"

    # Mongo
    nexus_mongo_uri: str = "mongodb://localhost:27017"
    nexus_mongo_db_name: str = "nexus"

    # Redis (cache, Celery broker, event bus)
    nexus_redis_url: str = "redis://localhost:6379/0"

    # Qdrant
    nexus_qdrant_url: str = "http://localhost:6333"

    # Auth
    nexus_jwt_secret: str = "change-me-in-env"
    nexus_jwt_algorithm: str = "HS256"
    nexus_jwt_expiry_minutes: int = 60

    # LLM providers
    nexus_anthropic_api_key: str = ""
    nexus_openai_api_key: str = ""

    # Voice AI
    nexus_deepgram_api_key: str = ""
    nexus_elevenlabs_api_key: str = ""

    # Telephony (provider TBD — HLD Open Question / PRD Q-1)
    nexus_telephony_provider: str = ""
    nexus_telephony_account_sid: str = ""
    nexus_telephony_auth_token: str = ""

    # WhatsApp (Meta Cloud API)
    nexus_whatsapp_access_token: str = ""
    nexus_whatsapp_phone_number_id: str = ""

    # Email
    nexus_sendgrid_api_key: str = ""

    # Governance — calling hours (TRAI hard rule, not overridable via config)
    nexus_governance_calling_hour_start: int = 9   # 09:00 IST
    nexus_governance_calling_hour_end: int = 21    # 21:00 IST


settings = Settings()
