"""Lead & Pre-Lead Pydantic schemas — mirrors Database_Design_V1.md §4.2-4.3."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from app.services.knowledge.schemas import Configuration


class LeadStage(str, Enum):
    """The real-estate sales lifecycle, from a freshly generated lead to a
    won booking. NURTURING (gone quiet, being followed up) and LOST are side
    exits from the open stages — see lead/lifecycle.py for the allowed moves."""

    NEW = "New"                                    # generated, not yet contacted
    CONTACT_ATTEMPTED = "ContactAttempted"         # we tried, no real conversation yet
    CONTACTED = "Contacted"                        # a real conversation happened
    QUALIFIED = "Qualified"                        # needs/budget understood — a Deal exists
    SITE_VISIT_SCHEDULED = "SiteVisitScheduled"
    SITE_VISIT_COMPLETED = "SiteVisitCompleted"
    QUOTATION_SENT = "QuotationSent"               # a priced quotation has gone to the buyer
    QUOTATION_APPROVED = "QuotationApproved"       # the buyer approved it
    BOOKED = "Booked"                              # booking made
    WON = "Won"                                    # sale completed/registered
    NURTURING = "Nurturing"                        # not ready now — follow-up
    LOST = "Lost"

    @classmethod
    def _missing_(cls, value):
        """Records written before the lifecycle redesign carry the old stage
        names. Reading them as their new equivalents means an un-migrated
        record can never crash the app (the startup migration then rewrites
        them to the canonical values)."""
        legacy = LEGACY_STAGE_NAMES.get(value)
        return cls(legacy) if legacy else None


# old stored value -> current stage value. Also the safe fallback when an old
# value is read before the startup migration has rewritten it. (The migration
# itself decides Negotiation/Quotation more precisely, from the deal's real
# quotations — see lead/lifecycle.py.)
LEGACY_STAGE_NAMES: dict[str, str] = {
    "AttemptedContact": "ContactAttempted",
    "Connected": "Contacted",
    "SiteVisitDone": "SiteVisitCompleted",
    "Registered": "Won",
    "PropertyMatched": "Qualified",
    "Negotiation": "SiteVisitCompleted",
    "Quotation": "QuotationSent",
}


class ConsentChannel(BaseModel):
    granted: bool = False
    captured_at: datetime | None = None
    method: str | None = None


class Consent(BaseModel):
    call: ConsentChannel = Field(default_factory=ConsentChannel)
    whatsapp: ConsentChannel = Field(default_factory=ConsentChannel)
    email: ConsentChannel = Field(default_factory=ConsentChannel)


class CustomerState(BaseModel):
    stage: LeadStage = LeadStage.NEW
    intent: str | None = None
    objections: list[dict] = Field(default_factory=list)
    pending_tasks: list[str] = Field(default_factory=list)
    preferred_channel: str | None = None
    best_time_to_contact: str | None = None
    last_interaction_at: datetime | None = None
    memory_summary: str | None = None
    lost_reason: str | None = None
    # Set when a site visit is evaluated: positive | neutral | negative.
    visit_outcome: str | None = None
    # Captured directly via PATCH /leads/{leadId}/preferences — NOT
    # LLM-extracted from raw_inquiry (FR-LEAD-004's automatic extraction
    # remains a TODO until an LLM provider key is configured). Feeds the
    # Property Matching Agent (agent_runtime/matching.py).
    budget_min: float | None = None
    budget_max: float | None = None
    configuration_preference: Configuration | None = None
    location_preference: str | None = None


class LeadCreate(BaseModel):
    """Inbound payload — FR-LEAD-001. Either raw_inquiry (free text, extracted
    later by the LLM per FR-LEAD-004) or structured fields may be supplied."""
    name: str
    phone: str
    email: str | None = None
    campaign_id: str
    channel: str  # portal | webform | call | whatsapp | walkin | cp_referral
    raw_inquiry: str | None = None
    # Digital touchpoint attribution.
    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    utm_content: str | None = None
    utm_term: str | None = None
    # Portal touchpoint attribution.
    portal_listing_id: str | None = None
    portal_campaign_id: str | None = None
    # Offline touchpoint attribution.
    offline_location: str | None = None
    offline_reference: str | None = None
    event_name: str | None = None
    hoarding_code: str | None = None
    # Referral touchpoint attribution.
    referrer_id: str | None = None
    referral_code: str | None = None
    referral_type: str | None = None


class ContactUpdate(BaseModel):
    """Correct a lead's contact details (PATCH /leads/{id}/contact). Only the fields sent are changed."""
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    actor: str = "Manual"


class LeadOut(BaseModel):
    id: str
    name: str
    phone: str
    email: str | None = None
    campaign_id: str
    original_campaign_id: str | None = None  # first-touch — set once, never overwritten
    latest_campaign_id: str | None = None  # latest-touch — updated on each new Pre-Lead
    customer_state: CustomerState
    consent: Consent
    lead_score: int = 0
    win_probability: int | None = None
    # False until the first contact — the UI shows no score before then.
    scores_unlocked: bool = True
    deduplicated: bool = False
    pre_lead_count: int = 0
    # Only on the list endpoint: what needs a person, without a query per lead (see lead/attention.py).
    attention: dict | None = None
    created_at: datetime
    updated_at: datetime


class PreferencesUpdate(BaseModel):
    """PATCH /leads/{leadId}/preferences. Every field is optional/nullable
    so a preference can be captured incrementally as it's learned, and a
    field left out of a request is left untouched (not reset to null)."""

    budget_min: float | None = None
    budget_max: float | None = None
    configuration_preference: Configuration | None = None
    location_preference: str | None = None


class ConsentChannelName(str, Enum):
    CALL = "call"
    WHATSAPP = "whatsapp"
    EMAIL = "email"


class ConsentUpdate(BaseModel):
    """PATCH /leads/{leadId}/consent — the only way consent.<channel>.granted
    is ever set to True today; nothing defaults or infers consent."""
    channel: ConsentChannelName
    granted: bool
    method: str | None = None


class Channel(str, Enum):
    PORTAL = "portal"
    WEBFORM = "webform"
    CALL = "call"
    WHATSAPP = "whatsapp"
    WALKIN = "walkin"
    CP_REFERRAL = "cp_referral"
    # Native ad-platform lead forms (Meta/Google "instant forms"), currently
    # fed by the Google Form -> Apps Script intake bridge.
    INSTANT_FORM = "instant_form"


class StageChange(BaseModel):
    """POST /leads/{leadId}/stage — a manual lifecycle move (e.g. to
    Nurturing or Lost). Automatic progression never uses this endpoint."""
    stage: LeadStage
    actor: str = "Manual"


class StageEventOut(BaseModel):
    id: str
    lead_id: str
    from_stage: LeadStage
    to_stage: LeadStage
    reason: str
    actor: str
    at: datetime


class Disposition(str, Enum):
    FIRST_CONTACT = "first_contact"
    REPEAT_CONTACT = "repeat_contact"
    REENGAGEMENT = "reengagement"


class PreLeadCreate(BaseModel):
    """API_Specification_V1.md §4 — POST /leads/{leadId}/pre-leads. Used
    to manually log an additional touchpoint (e.g. a staff-logged walk-in)
    against an existing Lead, per Database_Design_V1.md §4.3."""
    channel: Channel
    campaign_id: str
    raw_inquiry: str | None = None
    disposition: Disposition = Disposition.REENGAGEMENT
    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    utm_content: str | None = None
    utm_term: str | None = None
    portal_listing_id: str | None = None
    portal_campaign_id: str | None = None
    offline_location: str | None = None
    offline_reference: str | None = None
    event_name: str | None = None
    hoarding_code: str | None = None
    referrer_id: str | None = None
    referral_code: str | None = None
    referral_type: str | None = None


class PreLeadOut(BaseModel):
    id: str
    lead_id: str
    channel: Channel
    campaign_id: str
    contacted_at: datetime
    raw_inquiry: str | None = None
    disposition: Disposition
    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    utm_content: str | None = None
    utm_term: str | None = None
    portal_listing_id: str | None = None
    portal_campaign_id: str | None = None
    offline_location: str | None = None
    offline_reference: str | None = None
    event_name: str | None = None
    hoarding_code: str | None = None
    referrer_id: str | None = None
    referral_code: str | None = None
    referral_type: str | None = None
    created_at: datetime


class ScoreFactor(BaseModel):
    key: str
    label: str
    points: int
    max: int | None = None
    detail: str


class ScoreBreakdown(BaseModel):
    """GET /leads/{leadId}/score-breakdown — why the scores are what they are."""
    unlocked: bool
    hidden_reason: str | None = None
    lead_score: int | None = None
    win_probability: int | None = None
    lead_factors: list[ScoreFactor] = Field(default_factory=list)
    win_factors: list[ScoreFactor] = Field(default_factory=list)
