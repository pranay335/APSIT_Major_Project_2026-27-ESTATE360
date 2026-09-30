"""SiteVisit — Database_Design_V1.md §4.6, FR-VIS-001 through FR-VIS-005.

`assignedAgentId` (ref: User) is kept as a free-text field rather than a
real foreign key — there is no User/staff model in this build yet, so
"system" is the honest default rather than fabricating a staff roster.
"""
from datetime import datetime

from pydantic import BaseModel, Field


class VisitFeedback(BaseModel):
    sentiment: str | None = None
    objections_raised: list[str] = Field(default_factory=list)
    interest_level: str | None = None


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
    created_at: datetime
    updated_at: datetime
