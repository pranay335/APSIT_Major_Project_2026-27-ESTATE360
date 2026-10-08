"""Governance schemas — Database_Design_V1.md §4.11 (GovernanceAuditLog),
SRS FR-GOV-001 through FR-GOV-013."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Decision(str, Enum):
    ALLOWED = "Allowed"
    BLOCKED = "Blocked"
    ESCALATED = "Escalated"


class RuleCheckResult(BaseModel):
    rule: str
    result: bool  # True = passed, False = failed
    reason: str


class ActionType(str, Enum):
    OUTBOUND_CALL = "outbound_call"
    WHATSAPP_SEND = "whatsapp_send"
    EMAIL_SEND = "email_send"
    QUOTATION_DISPATCH = "quotation_dispatch"
    DEAL_STAGE_CHANGE = "deal_stage_change"
    CAMPAIGN_STATUS_CHANGE = "campaign_status_change"
    SITE_VISIT_BOOKING = "site_visit_booking"
    BOOKING_DISPATCH_CONFIRMATION = "booking_dispatch_confirmation"


class GovernanceCheckRequest(BaseModel):
    """What an agent submits to the Governance Service before it may act.
    Mirrors Agent_Architecture_V1.md §4's `governance.check` tool contract."""
    action_type: ActionType
    proposed_by: str  # agent name or "system"
    lead_id: str | None = None
    deal_id: str | None = None
    channel: str | None = None  # call | whatsapp | email — for consent check
    phone: str | None = None  # for DNC check
    scheduled_at: datetime | None = None  # defaults to now if omitted
    discount_pct: float | None = None  # for budget authority check
    deal_value: float | None = None  # for high-value gate check
    template_id: str | None = None  # for DLT validation
    # Names of referenced projects that have no RERA number. None = the message references no project
    # (rule skipped); [] = it references projects and every one can be disclosed.
    projects_missing_rera: list[str] | None = None


class GovernanceDecision(BaseModel):
    decision: Decision
    rules_checked: list[RuleCheckResult]
    human_approval_required: bool = False
    # The AuditLogEntry this evaluation wrote — lets a caller (e.g.
    # Quotation) store a real approvalRef (Database_Design_V1.md §4.7)
    # pointing at the actual governance record, not a fabricated one.
    audit_log_entry_id: str | None = None


class RuleFailureCount(BaseModel):
    rule: str
    failure_count: int


class GovernanceSummary(BaseModel):
    total_entries: int
    allowed_count: int
    blocked_count: int
    escalated_count: int
    pending_human_approval_count: int
    rule_failure_counts: list[RuleFailureCount]


class AuditLogEntry(BaseModel):
    id: str
    action_type: str
    proposed_by: str
    subject_lead_id: str | None = None
    subject_deal_id: str | None = None
    subject_campaign_id: str | None = None
    rules_checked: list[RuleCheckResult]
    decision: Decision
    human_approval_required: bool
    approver_id: str | None = None
    approval_decision: str | None = None
    timestamp: datetime
