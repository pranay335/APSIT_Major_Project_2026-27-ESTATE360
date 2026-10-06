"""Central settings, loaded from environment variables.

Naming follows the Project Rulebook convention: ESTATE360_<SERVICE>_<VARIABLE>.
See .env.example at the repo root for the full variable list.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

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

    # Free-tier, OpenAI-compatible providers used by the Conversation Brain.
    # `llm_provider` picks which is tried first; the other is the fallback.
    estate360_llm_provider: str = "groq"  # groq | openrouter
    estate360_groq_api_key: str = ""
    estate360_groq_model: str = "openai/gpt-oss-120b"
    estate360_openrouter_api_key: str = ""
    estate360_openrouter_model: str = "google/gemma-4-31b-it:free"
    estate360_llm_timeout_seconds: float = 30.0

    # Voice AI
    estate360_deepgram_api_key: str = ""
    estate360_elevenlabs_api_key: str = ""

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


settings = Settings()
