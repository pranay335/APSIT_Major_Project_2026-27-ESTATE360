"""Site Visit Models.
Phase 12 — Framework-agnostic site visit request, availability, and booking representations.
"""
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class SiteVisitStatus(str, Enum):
    """Lifecycle status for a site visit conversational flow."""
    REQUESTED = "requested"
    CHECKING_AVAILABILITY = "checking_availability"
    PENDING_CONFIRMATION = "pending_confirmation"
    BOOKED = "booked"
    CANCELLED = "cancelled"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class SiteVisitRequest(BaseModel):
    """Structured representation of a site visit request."""
    lead_id: str
    property_id: str | None = None
    unit_id: str | None = None
    deal_id: str | None = None
    preferred_date: str | None = None
    preferred_time: str | None = None
    scheduled_at: datetime | None = None
    is_confirmed: bool = False
    assigned_agent_id: str = "system"
    proposed_by: str = "SiteVisitAgent"
    customer_name: str | None = None
    customer_phone: str | None = None
    async_calendar: bool | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SiteVisitAvailability(BaseModel):
    """Deterministic availability assessment for a requested site visit slot."""
    available: bool
    slot: datetime | None = None
    slot_str: str | None = None
    reason: str
    suggested_slots: list[str] = Field(default_factory=list)


class SiteVisitBookingResult(BaseModel):
    """Controlled, auditable result of a site visit booking operation."""
    success: bool
    visit_id: str | None = None
    lead_id: str
    deal_id: str | None = None
    property_id: str | None = None
    unit_id: str | None = None
    scheduled_at: datetime | None = None
    status: str = SiteVisitStatus.BOOKED.value
    calendar_status: str | None = None
    message: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


# ─── Exceptions ───────────────────────────────────────────────────────────────

class SiteVisitValidationError(ValueError):
    """Raised when a site visit request is missing mandatory fields."""


class ExplicitConfirmationRequiredError(ValueError):
    """Raised when booking is attempted without explicit customer confirmation."""
