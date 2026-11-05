"""Central settings, loaded from environment variables.

Naming follows the Project Rulebook convention: ESTATE360_<SERVICE>_<VARIABLE>.
See .env.example at the repo root for the full variable list.
"""
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    estate360_app_port: int = 8000
    estate360_app_env: str = "dev"
    estate360_public_url: str = ""

    # Mongo
    estate360_mongo_uri: str = "mongodb://localhost:27017"
    estate360_mongo_db_name: str = "estate360"

    # Redis (cache, Celery broker, event bus)
    estate360_redis_url: str = "redis://localhost:6379/0"

    # Qdrant
    estate360_qdrant_url: str = Field(
        default="http://localhost:6333",
        validation_alias=AliasChoices(
            "ESTATE360_QDRANT_URL",
            "estate360_qdrant_url",
            "QDRANT_URL",
            "qdrant_url",
        ),
    )
    estate360_qdrant_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "ESTATE360_QDRANT_API_KEY",
            "estate360_qdrant_api_key",
            "QDRANT_API_KEY",
            "qdrant_api_key",
        ),
    )

    # Auth
    estate360_jwt_secret: str = "change-me-in-env"
    estate360_jwt_algorithm: str = "HS256"
    estate360_jwt_expiry_minutes: int = 60
    
    # Telephony
    estate360_telephony_account_sid: str = ""
    estate360_telephony_auth_token: str = ""
    estate360_twilio_from_number: str = ""
    estate360_test_phone_number: str = "+918237488172"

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

    # Free-tier, OpenAI-compatible providers used by the Conversation Brain.
    # `llm_provider` picks which is tried first; the other is the fallback.
    estate360_llm_provider: str = "groq"  # groq | openrouter


    estate360_openrouter_api_key: str = ""
    estate360_openrouter_model: str = "nvidia/nemotron-3-super-120b-a12b:free"
    estate360_llm_timeout_seconds: float = 30.0

    # Consent. When on, a NEW lead starts with call/WhatsApp/email consent granted
    # (method "default_demo", visible in the UI and audit). DNC, calling hours and
    # a lead's own opt-out still apply. Meant for demos — turn off for real use.
    estate360_demo_consent_default: bool = True

    # Public URL of the frontend, used to build links sent to leads (the lead portal).
    estate360_public_base_url: str = "http://localhost:5173"

    # Who the lead is told to ask for: shown on site-visit confirmation emails. Leave the phone empty to omit it.
    estate360_company_name: str = "Vastu Realty"
    estate360_agent_name: str = "Site Head"
    estate360_agent_phone: str = ""
    estate360_agent_email: str = ""

    # Email sending. Leave the host empty to simulate (messages are recorded in the
    # outbox but not delivered). Works with any SMTP server, e.g. Gmail with an app password.
    estate360_smtp_host: str = ""
    estate360_smtp_port: int = 587
    estate360_smtp_user: str = ""
    estate360_smtp_password: str = ""
    estate360_smtp_from: str = ""
    estate360_smtp_use_tls: bool = True
    # Send every message by email, ignoring the lead's channel preference. For testing real delivery
    # while WhatsApp is only simulated; a lead with no email address can't be reached while it is on.
    estate360_force_email_channel: bool = False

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

    # Property call: once a Qualified lead has been emailed their shortlist, the voice agent rings them, presents up
    # to this many options and confirms WHICH home they want (it does not book a visit: the quotation and then the
    # visit follow from the choice). A lead who already chose in the email is not rung. OFF by default because it
    # dials real phone numbers; it also needs the voice/Twilio settings below. With a live pilot on, only
    # allow-listed numbers are ever dialled. If calling isn't possible the email link stays the way to choose.
    estate360_property_call_enabled: bool = False
    estate360_property_call_offers: int = 3
    # After a qualification call ends and the shortlist is emailed, wait this long before ringing about it (the call
    # that just ended must clear Twilio's call cooldown, and the lead should have the email in hand).
    estate360_property_call_delay_seconds: int = 60
    # After the confirmation call ends: send the negotiable quotation without waiting for a person (a quotation that
    # needs a manager's discount approval is still held), then book the visit this many seconds after it went out.
    estate360_quotation_auto_send_after_call: bool = False
    estate360_visit_after_quotation_seconds: int = 0
    # After a positive site visit: email the final quotation without waiting for a person (same discount-approval hold).
    estate360_final_quotation_auto_send: bool = False
    # Legacy setting, retained for existing environments. Shortlist emails now select project PDFs by RERA
    # registration from app/assets/brochures; this generic attachment is no longer used.
    estate360_property_call_brochure_path: str = "app/assets/Estate360_Grandeur_Thane_Brochure.pdf"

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
    estate360_voice_llm_model: str = "qwen/qwen3.8-27b"
    # Speech fragments arriving within this many seconds of each other form ONE caller turn.
    estate360_voice_turn_merge_window_seconds: float = 0.8
    # Below this average Deepgram confidence the agent asks the caller to repeat instead of guessing.
    estate360_voice_min_stt_confidence: float = 0.55
    # Run one throwaway agent turn when the server starts, so the first real caller does not wait ~10s for
    # lazy imports and the first connection to the language model. Costs one tiny LLM request per start.
    estate360_voice_warmup: bool = True
    estate360_deepgram_language: str = "en-IN"
    # Ask Deepgram to favour place names, project names and units (crore, lakh, BHK) so "Thane" is not heard as
    # "Tani". Uses the Nova-2 `keywords` parameter; switch off if a model change makes Deepgram reject it.
    estate360_deepgram_keywords_enabled: bool = True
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
    # Minimum gap between two AI calls to the same lead (stops a double click dialling twice).
    estate360_call_again_cooldown_seconds: int = 60
    # A call Twilio calls "completed" but that lasted this many seconds or fewer was almost never a
    # conversation (carrier voicemail answers instantly), so it is treated as not answered.
    estate360_short_call_seconds: int = 20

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

