"""SiteVisit — Database_Design_V1.md §4.6, FR-VIS-001 through FR-VIS-005.

`assignedAgentId` (ref: User) is kept as a free-text field rather than a
real foreign key — there is no User/staff model in this build yet, so
"system" is the honest default rather than fabricating a staff roster.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class VisitFeedback(BaseModel):
    sentiment: str | None = None
    objections_raised: list[str] = Field(default_factory=list)
    interest_level: str | None = None


class HeadOutcome(str, Enum):
    """How the site head says the visit went."""
    LOVED = "loved"
    WENT_WELL = "went_well"
    NEUTRAL = "neutral"
    MAY_REVISIT = "may_revisit"
    DIDNT_GO_WELL = "didnt_go_well"


class SiteHeadReviewIn(BaseModel):
    outcome: HeadOutcome
    liked_unit_id: str | None = None   # the flat the lead showed most interest in
    notes: str = Field(default="", max_length=1500)
    reviewer: str = "Site head"


class SiteHeadReview(SiteHeadReviewIn):
    at: datetime


class LeadVisitFeedback(BaseModel):
    """What the lead said on their feedback form."""
    rating: int = Field(ge=1, le=5)
    liked_unit_id: str | None = None
    intent: str                        # yes | maybe | no — "likely to move forward?"
    comments: str | None = None
    at: datetime


class VisitEvaluationOut(BaseModel):
    """The system's reading of the two reviews."""
    outcome: str                       # positive | neutral | negative | revisit | conflict
    method: str                        # both | site_head_only | human
    reason: str
    summary: str
    liked_unit_id: str | None = None
    unit_conflict: bool = False        # head and lead picked different flats
    decided_at: datetime | None = None


class SiteVisitCreate(BaseModel):
    lead_id: str
    deal_id: str
    unit_id: str | None = None
    scheduled_at: datetime
    assigned_agent_id: str = "system"


class SiteVisitAttendanceUpdate(BaseModel):
    attended: bool


class SiteVisitFeedbackUpdate(BaseModel):
    feedback: VisitFeedback


class SiteVisitRescheduleRequest(BaseModel):
    scheduled_at: datetime


class SiteVisitOut(BaseModel):
    id: str
    lead_id: str
    deal_id: str
    unit_id: str | None = None
    scheduled_at: datetime
    assigned_agent_id: str
    attended: bool | None = None
    feedback: VisitFeedback | None = None
    follow_up_action_triggered: str | None = None
    site_head_review: SiteHeadReview | None = None
    lead_feedback: LeadVisitFeedback | None = None
    feedback_requested_at: datetime | None = None
    evaluation: VisitEvaluationOut | None = None       # final, once decided
    evaluation_draft: VisitEvaluationOut | None = None  # computed, waiting on a person
    status: str = "scheduled"          # scheduled | awaiting_lead | needs_decision | completed | no_show
    created_at: datetime
    updated_at: datetime
