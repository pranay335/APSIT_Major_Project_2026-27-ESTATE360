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
    estate360_openrouter_model: str = "nvidia/nemotron-3-super-120b-a12b:free"
    estate360_llm_timeout_seconds: float = 30.0

    # Consent. When on, a NEW lead starts with call/WhatsApp/email consent granted
    # (method "default_demo", visible in the UI and audit). DNC, calling hours and
    # a lead's own opt-out still apply. Meant for demos — turn off for real use.
    estate360_demo_consent_default: bool = True

    # Public URL of the frontend, used to build links sent to leads (the lead portal).
    estate360_public_base_url: str = "http://localhost:5173"

    # Email sending. Leave the host empty to simulate (messages are recorded in the
    # outbox but not delivered). Works with any SMTP server, e.g. Gmail with an app password.
    estate360_smtp_host: str = ""
    estate360_smtp_port: int = 587
    estate360_smtp_user: str = ""
    estate360_smtp_password: str = ""
    estate360_smtp_from: str = ""
    estate360_smtp_use_tls: bool = True

    # Site-visit slots offered to leads (IST). Weekday numbers: Monday=0 … Sunday=6.
    estate360_visit_slot_start_hour: int = 10
    estate360_visit_slot_end_hour: int = 18
    estate360_visit_slot_minutes: int = 60
    estate360_visit_days_ahead: int = 7
    estate360_visit_min_notice_hours: int = 4
    estate360_visit_capacity_per_slot: int = 1
    estate360_visit_days_off: str = "6"

    # Quotation defaults used when the agent drafts a quotation. These are DEMO
    # values, shown to the lead as estimates — set your firm's real rates.
    estate360_quotation_gst_pct: float = 5.0
    estate360_quotation_registration_pct: float = 1.0
    estate360_quotation_parking: float = 0.0
    estate360_quotation_amenity: float = 0.0
    # Largest discount (%) the system may offer a lead on its own. Anything
    # beyond it is a person's decision (matches the governance threshold).
    estate360_quotation_max_auto_discount_pct: float = 5.0
    estate360_quotation_discount_step_pct: float = 1.0
    estate360_quotation_validity_days: int = 14

    # Booking: the share of the quoted total taken as the booking amount.
    estate360_booking_amount_pct: float = 10.0

    # Autonomy / scheduler. The kill switch lives in the database and is toggled from
    # the Inbox page; this is only its starting value. Interval 0 disables the loop.
    estate360_autonomy_enabled_default: bool = False
    estate360_scheduler_interval_seconds: int = 60
    estate360_scheduler_max_actions_per_tick: int = 25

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
