"""Human Escalation Domain Models.
Phase 12 — Controlled representations for human handoff and escalation requests.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EscalationReason(str, Enum):
    """Structured escalation reasons per Phase 12 specification."""
    CUSTOMER_REQUESTED_HUMAN = "customer_requested_human"
    NEGOTIATION_REQUEST = "negotiation_request"
    COMPLEX_QUERY = "complex_query"
    CUSTOMER_FRUSTRATION = "customer_frustration"
    NO_SUITABLE_PROPERTY = "no_suitable_property"
    HIGH_VALUE_LEAD = "high_value_lead"
    SYSTEM_FAILURE = "system_failure"


class EscalationPriority(str, Enum):
    """Priority level for human escalation queue routing."""
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class HumanEscalationRequest(BaseModel):
    """Structured payload requesting human escalation."""
    lead_id: str | None = None
    reason: EscalationReason = EscalationReason.CUSTOMER_REQUESTED_HUMAN
    priority: EscalationPriority = EscalationPriority.NORMAL
    notes: str | None = None
    user_utterance: str | None = None
    selected_property_id: str | None = None
    qualification: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    session_id: str | None = None
    call_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HumanEscalationResult(BaseModel):
    """Auditable result of a human escalation request."""
    escalation_id: str
    success: bool
    reason: EscalationReason
    priority: EscalationPriority
    lead_id: str | None = None
    status: str = "transfer_requested"
    message: str = ""
    target_team: str = "property_specialist"
    context: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
