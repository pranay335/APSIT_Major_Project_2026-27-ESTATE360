"""Campaign schemas — Database_Design_V1.md §4.1, SRS FR-CAM-001/002/006.

Upgraded for production-grade Campaign Management + Marketing Attribution
(Estate360 Campaign spec): hierarchy, lifecycle status, project association,
channel/source/medium, budget vs. actual spend, funnel targets, UTM
attribution, and ownership — while keeping `source_type` for backward
compatibility with existing Lead validation and seed data.
"""
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class CampaignType(str, Enum):
    PARENT = "parent"
    CHILD = "child"


class SourceType(str, Enum):
    DIGITAL = "digital"
    PORTAL = "portal"
    OFFLINE = "offline"
    REFERRAL = "referral"


class CampaignStatus(str, Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


# Valid forward/lateral transitions — governed CampaignStatus lifecycle
# (spec Feature 7): Draft -> Submitted -> Approved/Rejected -> Scheduled ->
# Active -> Paused/Resumed -> Completed -> Archived. A Child Campaign cannot
# reach Scheduled/Active without first passing through Approved — enforced
# here, not just suggested by the frontend (spec Feature 14).
ALLOWED_STATUS_TRANSITIONS: dict[CampaignStatus, set[CampaignStatus]] = {
    CampaignStatus.DRAFT: {CampaignStatus.PENDING_APPROVAL},
    CampaignStatus.PENDING_APPROVAL: {CampaignStatus.APPROVED, CampaignStatus.REJECTED},
    CampaignStatus.APPROVED: {CampaignStatus.SCHEDULED, CampaignStatus.ACTIVE},
    CampaignStatus.REJECTED: {CampaignStatus.DRAFT},
    CampaignStatus.SCHEDULED: {CampaignStatus.ACTIVE, CampaignStatus.DRAFT},
    CampaignStatus.ACTIVE: {CampaignStatus.PAUSED, CampaignStatus.COMPLETED},
    CampaignStatus.PAUSED: {CampaignStatus.ACTIVE, CampaignStatus.COMPLETED, CampaignStatus.ARCHIVED},
    CampaignStatus.COMPLETED: {CampaignStatus.ARCHIVED},
    CampaignStatus.ARCHIVED: set(),
}


# Which attribution field GROUPS are valid for each SourceType (spec §9/§19
# — "Property Portal campaign + Instagram UTM attribution should not be
# silently accepted"). Kept as one dict so the rule lives in exactly one
# place, mirroring CAMPAIGN_ATTRIBUTION_CONFIG on the frontend.
_UTM_FIELDS = {"utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"}
_PORTAL_FIELDS = {"portal_listing_id", "portal_campaign_id"}
_OFFLINE_FIELDS = {"offline_location", "offline_reference", "event_name", "event_date", "hoarding_code"}
_REFERRAL_FIELDS = {"referrer_id", "referral_code", "referral_type"}

_ALLOWED_ATTRIBUTION_FIELDS: dict[SourceType, set[str]] = {
    SourceType.DIGITAL: _UTM_FIELDS,
    SourceType.PORTAL: _PORTAL_FIELDS,
    SourceType.OFFLINE: _OFFLINE_FIELDS,
    SourceType.REFERRAL: _REFERRAL_FIELDS,
}
_ALL_ATTRIBUTION_FIELDS = _UTM_FIELDS | _PORTAL_FIELDS | _OFFLINE_FIELDS | _REFERRAL_FIELDS

# Editing any of these on a Child Campaign that has already been approved
# invalidates that approval (spec Feature 7: "Critical fields that may
# require re-approval after approval") — attribution fields are included
# since they define what the campaign IS acquiring against, same as budget/
# dates/targets.
CRITICAL_FIELDS_REQUIRING_REAPPROVAL = {
    "budget", "channel", "source", "project_id", "project_name",
    "end_date", "expected_leads_target", "expected_qualified_leads",
    "expected_site_visits", "expected_bookings", "expected_revenue",
} | _ALL_ATTRIBUTION_FIELDS


def _validate_attribution_matches_source_type(source_type: SourceType, values: dict) -> None:
    """Reject a clearly wrong attribution/source_type combination (e.g. a
    Property Portal campaign submitted with utm_source) while leaving every
    field optional — a campaign need not fill in ANY attribution field, it
    just can't fill in ones that belong to a different source type. Kept
    permissive on purpose: existing/older records are never validated
    retroactively, only new Create/Update payloads pass through this."""
    allowed = _ALLOWED_ATTRIBUTION_FIELDS.get(source_type, set())
    disallowed_but_set = [
        field for field in _ALL_ATTRIBUTION_FIELDS - allowed
        if values.get(field) not in (None, "")
    ]
    if disallowed_but_set:
        raise ValueError(
            f"{sorted(disallowed_but_set)} do not apply to source_type={source_type.value!r} "
            f"— attribution fields must match the campaign's Source Type"
        )


class CampaignCreate(BaseModel):
    type: CampaignType
    parent_id: str | None = None  # required if type == child, per FR-CAM-002
    name: str
    description: str | None = None
    source_type: SourceType  # broad bucket, retained for backward compatibility
    channel: str | None = None  # e.g. "Digital Media", "Property Portal"
    source: str | None = None  # e.g. "Instagram", "99acres"
    medium: str | None = None  # e.g. "Paid Social", "Portal Lead"
    project_id: str | None = None
    project_name: str | None = None
    start_date: date
    end_date: date | None = None
    budget: float | None = None
    expected_leads_target: int | None = None
    expected_qualified_leads: int | None = None
    expected_site_visits: int | None = None
    expected_bookings: int | None = None
    expected_revenue: float | None = None
    campaign_owner: str | None = None
    # Digital Media attribution — UTM (Dynamic Attribution spec §3/§10).
    utm_source: str | None = None
    utm_medium: str | None = None
    utm_campaign: str | None = None
    utm_content: str | None = None
    utm_term: str | None = None
    # Property Portal attribution (spec §4).
    portal_listing_id: str | None = None
    portal_campaign_id: str | None = None
    # Offline attribution (spec §5).
    offline_location: str | None = None
    offline_reference: str | None = None
    event_name: str | None = None
    event_date: date | None = None
    hoarding_code: str | None = None
    # Referral attribution (spec §6).
    referrer_id: str | None = None
    referral_code: str | None = None
    referral_type: str | None = None

    @model_validator(mode="after")
    def parent_id_required_for_child(self):
        if self.type == CampaignType.CHILD and not self.parent_id:
            raise ValueError("parent_id is required for a Child Campaign (FR-CAM-002)")
        if self.type == CampaignType.PARENT and self.parent_id:
            raise ValueError("A Parent Campaign must not have a parent_id")
        return self

    @model_validator(mode="after")
    def dates_consistent(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self

    @model_validator(mode="after")
    def non_negative_budget_and_targets(self):
        for field_name in (
            "budget", "expected_leads_target", "expected_qualified_leads",
            "expected_site_visits", "expected_bookings", "expected_revenue",
        ):
            value = getattr(self, field_name)
            if value is not None and value < 0:
                raise ValueError(f"{field_name} must not be negative")
        return self

    @model_validator(mode="after")
    def attribution_matches_source_type(self):
        _validate_attribution_matches_source_type(self.source_type, self.model_dump())
        return self


class CampaignUpdate(BaseModel):
    """PATCH /campaigns/{id}. Identity fields (`type`, `parent_id`) are
    intentionally excluded — changing what a campaign IS after it has
    generated Leads would silently rewrite historical attribution (spec
    §19/§32 Rule 3), so identity changes are not offered as an edit at all."""
    name: str | None = None
    description: str | None = None
    channel: str | None = None
    source: str | None = None
    medium: str | None = None
    project_id: str | None = None
    project_name: str | None = None
    end_date: date | None = None
    budget: float | None = None
    actual_spend: float | None = None
    expected_leads_target: int | None = None
    expected_qualified_leads: int | None = None
    expected_site_visits: int | None = None
    expected_bookings: int | None = None
    expected_revenue: float | None = None
    campaign_owner: str | None = None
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
    event_date: date | None = None
    hoarding_code: str | None = None
    referrer_id: str | None = None
    referral_code: str | None = None
    referral_type: str | None = None

    @model_validator(mode="after")
    def non_negative(self):
        for field_name in (
            "budget", "actual_spend", "expected_leads_target", "expected_qualified_leads",
            "expected_site_visits", "expected_bookings", "expected_revenue",
        ):
            value = getattr(self, field_name)
            if value is not None and value < 0:
                raise ValueError(f"{field_name} must not be negative")
        return self


class CampaignStatusUpdate(BaseModel):
    status: CampaignStatus


class CampaignApprovalAction(BaseModel):
    """POST /campaigns/{id}/submit-for-approval | /approve | /reject.
    `actor` is the human/role performing the action — no auth system exists
    yet (spec: no RBAC in this app), so it's supplied by the caller rather
    than fabricated; the frontend should default it to a placeholder like
    'Marketing Admin' rather than inventing a specific person's name."""
    actor: str
    comment: str | None = None


class CampaignOut(BaseModel):
    id: str
    type: CampaignType
    parent_id: str | None = None
    name: str
    description: str | None = None
    status: CampaignStatus = CampaignStatus.DRAFT
    source_type: SourceType
    channel: str | None = None
    source: str | None = None
    medium: str | None = None
    project_id: str | None = None
    project_name: str | None = None
    start_date: date
    end_date: date | None = None
    budget: float | None = None
    actual_spend: float | None = None
    expected_leads_target: int | None = None
    expected_qualified_leads: int | None = None
    expected_site_visits: int | None = None
    expected_bookings: int | None = None
    expected_revenue: float | None = None
    campaign_owner: str | None = None
    created_by: str | None = None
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
    event_date: date | None = None
    hoarding_code: str | None = None
    referrer_id: str | None = None
    referral_code: str | None = None
    referral_type: str | None = None
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    rejected_by: str | None = None
    rejected_at: datetime | None = None
    approval_comment: str | None = None
    created_at: datetime
    updated_at: datetime


class CampaignPerformance(BaseModel):
    """FR-CAM-006 — campaign performance dashboard. Sales-funnel metrics
    (site_visits, bookings, revenue) stay at 0/None rather than fabricated
    values until the Site Visit/Booking modules exist to supply real data —
    spec §12/§27: never invent missing metrics."""
    campaign_id: str
    leads_generated: int
    unique_leads: int = 0
    pre_leads: int = 0
    qualified_leads: int = 0
    qualification_rate: float | None = None
    site_visits: int = 0
    site_visit_conversion_rate: float | None = None
    bookings: int = 0
    booking_conversion_rate: float | None = None
    revenue: float | None = None
    budget: float | None = None
    actual_spend: float | None = None
    cost_per_lead: float | None = None
    cost_per_qualified_lead: float | None = None
    cost_per_site_visit: float | None = None
    cost_per_booking: float | None = None
    roi: float | None = None


class ChannelPerformance(BaseModel):
    """One row of a Parent Campaign's Child-Campaign comparison table
    (spec §15)."""
    campaign_id: str
    name: str
    channel: str | None = None
    source: str | None = None
    status: CampaignStatus
    performance: CampaignPerformance


class UtmMappingResult(BaseModel):
    """Result of matching inbound UTM params to a configured Campaign
    (spec §10). Deterministic: exact utm_campaign match on a Child
    Campaign's own utm_campaign field, or no match — never fabricated."""
    matched: bool
    campaign_id: str | None = None
    campaign_name: str | None = None
    reason: str


class TargetStatus(str, Enum):
    """Deterministic target-health label (Feature 1) — never a subjective
    'successful'/'good campaign' judgement, only a rule against the actual
    target the campaign owner set."""
    NOT_SET = "not_set"
    ON_TRACK = "on_track"
    BEHIND_TARGET = "behind_target"
    TARGET_ACHIEVED = "target_achieved"


class TargetMetric(BaseModel):
    label: str
    actual: int | float | None
    target: int | float | None
    progress_pct: float | None = None  # capped at 100 for display; actual/target are the source of truth
    status: TargetStatus


class TargetProgress(BaseModel):
    """Feature 1 — Target vs Actual."""
    campaign_id: str
    leads: TargetMetric
    qualified: TargetMetric
    site_visits: TargetMetric
    bookings: TargetMetric
    revenue: TargetMetric


class CampaignHealthStatus(str, Enum):
    """Deterministic campaign-level health, rolled up from TargetProgress —
    replaces any hardcoded 'On Track' label. Distinct from TargetStatus
    because it also has to express AHEAD_OF_TARGET and the no-data case
    across *all* targets at once, not just one metric."""
    NO_TARGET_SET = "no_target_set"
    ON_TRACK = "on_track"
    AHEAD_OF_TARGET = "ahead_of_target"
    BEHIND_TARGET = "behind_target"
    AT_RISK = "at_risk"


class CampaignHealth(BaseModel):
    """Campaign header health indicator — computed only from real target
    vs. actual data (leads/qualified/site visits/bookings), time elapsed in
    the campaign window, and status. Never a subjective judgement; never
    contradicts Targets & Progress, since it's derived from the same
    TargetMetric statuses shown there."""
    campaign_id: str
    status: CampaignHealthStatus
    time_elapsed_pct: float | None = None  # None if start/end dates don't support a window calc


class FunnelStage(BaseModel):
    label: str
    count: int
    conversion_from_previous: float | None = None  # None when previous stage count is 0
    conversion_from_leads: float | None = None


class Funnel(BaseModel):
    """Feature 4 — funnel with stage-to-stage and overall conversion %."""
    campaign_id: str
    stages: list[FunnelStage]


class DataQualityIssue(BaseModel):
    code: str
    message: str
    severity: str  # "warning" | "info"


class FunnelHealth(BaseModel):
    """Feature 5 — deterministic funnel-anomaly detection. Never explains
    WHY an inconsistency exists, only states WHAT is inconsistent."""
    campaign_id: str
    issues: list[DataQualityIssue]
    budget_exceeded: bool = False
    is_healthy: bool = True


class AcquisitionSourceBreakdown(BaseModel):
    source: str
    channel: str | None = None
    lead_count: int
    pct: float


class AcquisitionBreakdown(BaseModel):
    """Feature 6 — Lead Source / Channel breakdown, computed from real
    Pre-Lead campaign attribution (not UTM alone — spec explicitly warns
    UTM source != Campaign)."""
    campaign_id: str
    total_leads: int
    by_source: list[AcquisitionSourceBreakdown]


class TouchpointSummary(BaseModel):
    campaign_id: str
    campaign_name: str
    channel: str | None = None
    source: str | None = None
    contacted_at: datetime


class LeadAttribution(BaseModel):
    """One row of Feature 2's "Leads Generated" list."""
    lead_id: str
    name: str
    phone: str
    email: str | None = None
    lead_score: int
    stage: str
    original_campaign_id: str | None = None
    original_campaign_name: str | None = None
    latest_campaign_id: str | None = None
    latest_campaign_name: str | None = None
    touchpoint_count: int
    created_at: datetime


class TouchDistributionRow(BaseModel):
    campaign_id: str
    campaign_name: str
    lead_count: int
    pct: float


class CrossChannelJourney(BaseModel):
    from_campaign_id: str
    from_campaign_name: str
    to_campaign_id: str
    to_campaign_name: str
    lead_count: int


class CrossChannelAttribution(BaseModel):
    """Feature 11 — first/latest-touch distributions and multi-touch
    journeys, derived only from Leads that actually have 2+ distinct
    campaign touchpoints (spec: 'do not infer a journey if only one
    touchpoint exists')."""
    campaign_id: str
    first_touch_distribution: list[TouchDistributionRow]
    latest_touch_distribution: list[TouchDistributionRow]
    journeys: list[CrossChannelJourney]
    multi_touch_lead_count: int


class TimelineEvent(BaseModel):
    """Feature 7/8 — one entry of a Child Campaign's governed lifecycle
    timeline. Reuses the campaign document's own approval metadata plus
    status-change facts; no separate fabricated activity log."""
    event: str
    status_after: CampaignStatus
    occurred_at: datetime | None
    actor: str | None = None
    comment: str | None = None


class CampaignTimeline(BaseModel):
    campaign_id: str
    events: list[TimelineEvent]


class IntelligenceInsight(BaseModel):
    code: str
    message: str


class CampaignIntelligence(BaseModel):
    """Feature 10 — deterministic, rule-based insights only. No LLM
    integration exists in this repo, so this is explicitly NOT presented
    as AI-generated; `insights` is empty when no rule fires on real data."""
    campaign_id: str
    insights: list[IntelligenceInsight]
    ai_available: bool = False
