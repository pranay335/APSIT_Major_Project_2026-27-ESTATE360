"""Calendar models for external calendar provider synchronization.
Phase 14 — Production integration boundaries.
"""
from datetime import datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class CalendarEventStatus(str, Enum):
    CONFIRMED = "confirmed"
    TENTATIVE = "tentative"
    CANCELLED = "cancelled"
    FAILED = "failed"


class CalendarAvailability(BaseModel):
    """Result of checking availability across external calendar / agent schedule."""
    available: bool
    slot: datetime | None = None
    slot_str: str | None = None
    reason: str | None = None
    provider: str = "mock"
    suggested_slots: list[str] = Field(default_factory=list)


class CalendarEventRequest(BaseModel):
    """Payload to create or schedule an external calendar event for a site visit."""
    lead_id: str
    property_id: str | None = None
    unit_id: str | None = None
    scheduled_at: datetime
    duration_minutes: int = 60
    customer_name: str | None = None
    customer_phone: str | None = None
    assigned_agent_id: str = "system"
    title: str = "Estate360 Site Visit"
    description: str | None = None
    idempotency_key: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CalendarEventResult(BaseModel):
    """Result of creating or modifying an external calendar event."""
    success: bool
    event_id: str | None = None
    status: CalendarEventStatus = CalendarEventStatus.CONFIRMED
    provider: str = "mock"
    message: str | None = None
    idempotency_key: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
