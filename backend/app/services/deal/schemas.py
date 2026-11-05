"""Deal — Database_Design_V1.md §4.4. "Created when a Lead reaches
Qualified" (VD V2 §5.3) — there is no manual creation endpoint by design;
see agent_runtime/service.py for where a Deal is actually created.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from app.services.lead.lifecycle import ALLOWED_STAGE_TRANSITIONS
from app.services.lead.schemas import LeadStage

# Deal.stage "mirrors Lead.customerState.stage from Qualified onward"
# (Database_Design_V1.md §4.4) — reusing LeadStage rather than a parallel
# enum keeps the two pipelines from drifting apart. A parked (Nurturing)
# deal is still open: it resumes at Qualified.
DEAL_STAGES = (
    LeadStage.QUALIFIED,
    LeadStage.SITE_VISIT_SCHEDULED,
    LeadStage.SITE_VISIT_COMPLETED,
    LeadStage.QUOTATION_SENT,
    LeadStage.QUOTATION_APPROVED,
    LeadStage.BOOKED,
    LeadStage.WON,
    LeadStage.NURTURING,
    LeadStage.LOST,
)

# Derived from the lead lifecycle (lead/lifecycle.py) — the Deal is the
# same pipeline from Qualified onward, so it can't have its own, drifting
# rules. A Deal can't go "back" to pre-qualification stages (a parked deal
# resumes at Qualified), so those targets are filtered out.
ALLOWED_DEAL_STAGE_TRANSITIONS: dict[LeadStage, set[LeadStage]] = {
    stage: {t for t in ALLOWED_STAGE_TRANSITIONS[stage] if t in DEAL_STAGES} for stage in DEAL_STAGES
}

# A Deal in one of these stages is closed — Database_Design_V1.md's own
# relationship diagram models Lead:Deal as 1-to-MANY ("Lead 1───* Deal"),
# so a closed Deal must never block a fresh one for the same Lead (e.g.
# re-engaging after Lost, or a repeat buyer after a Won sale).
TERMINAL_DEAL_STAGES = {LeadStage.LOST, LeadStage.WON}


class DealStageUpdate(BaseModel):
    stage: LeadStage
    actor: str = "system"


class DealValueUpdate(BaseModel):
    deal_value: float


class DealOut(BaseModel):
    id: str
    lead_id: str
    units_of_interest: list[str] = Field(default_factory=list)
    confirmed_unit_id: str | None = None  # the property this deal is about (chosen by a person or the lead)
    confirmed_unit_source: str | None = None  # how it was chosen: "email" link, "call", or "manual"
    confirmed_unit_at: datetime | None = None
    # The visit time the lead asked for (on the confirmation call). The visit is booked at it once the estimate
    # quotation is out, if that time is still free.
    preferred_visit_at: datetime | None = None
    preferred_visit_text: str | None = None
    preferred_visit_source: str | None = None
    deal_value: float | None = None
    stage: LeadStage
    win_probability: int | None = None
    stalled_since: datetime | None = None
    created_at: datetime
    updated_at: datetime
