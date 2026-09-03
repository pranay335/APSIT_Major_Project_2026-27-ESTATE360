"""Lead & Pre-Lead Pydantic schemas — mirrors Database_Design_V1.md §4.2-4.3."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class LeadStage(str, Enum):
    NEW = "New"
    ATTEMPTED_CONTACT = "AttemptedContact"
    CONNECTED = "Connected"
    QUALIFIED = "Qualified"
    SITE_VISIT_SCHEDULED = "SiteVisitScheduled"
    SITE_VISIT_DONE = "SiteVisitDone"
    NEGOTIATION = "Negotiation"
    BOOKED = "Booked"
    REGISTERED = "Registered"
    LOST = "Lost"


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


class LeadCreate(BaseModel):
    """Inbound payload — FR-LEAD-001. Either raw_inquiry (free text, extracted
    later by the LLM per FR-LEAD-004) or structured fields may be supplied."""
    name: str
    phone: str
    email: str | None = None
    campaign_id: str
    channel: str  # portal | webform | call | whatsapp | walkin | cp_referral
    raw_inquiry: str | None = None


class LeadOut(BaseModel):
    id: str
    name: str
    phone: str
    email: str | None = None
    campaign_id: str
    customer_state: CustomerState
    consent: Consent
    lead_score: int = 0
    win_probability: int | None = None
    deduplicated: bool = False
    created_at: datetime
    updated_at: datetime
