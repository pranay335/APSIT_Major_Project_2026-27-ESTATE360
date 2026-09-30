"""Deal — Database_Design_V1.md §4.4. "Created when a Lead reaches
Qualified" (VD V2 §5.3) — there is no manual creation endpoint by design;
see agent_runtime/service.py for where a Deal is actually created.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from app.services.lead.schemas import LeadStage

# Deal.stage "mirrors Lead.customerState.stage from Qualified onward"
# (Database_Design_V1.md §4.4) — reusing LeadStage rather than a parallel
# enum keeps the two pipelines from drifting apart.
DEAL_STAGES = (
    LeadStage.QUALIFIED,
    LeadStage.SITE_VISIT_SCHEDULED,
    LeadStage.SITE_VISIT_DONE,
    LeadStage.NEGOTIATION,
    LeadStage.BOOKED,
    LeadStage.REGISTERED,
    LeadStage.LOST,
)

# Forward-only pipeline, same discipline as Campaign's
# ALLOWED_STATUS_TRANSITIONS (campaign/schemas.py) — a Deal's stage is a
# lifecycle, not a free-form field. "Lost" is reachable from anywhere
# still in play; nothing is reachable from a closed Deal (Booked onward
# except the Registered handoff, or Lost).
ALLOWED_DEAL_STAGE_TRANSITIONS: dict[LeadStage, set[LeadStage]] = {
    LeadStage.QUALIFIED: {LeadStage.SITE_VISIT_SCHEDULED, LeadStage.LOST},
    LeadStage.SITE_VISIT_SCHEDULED: {LeadStage.SITE_VISIT_DONE, LeadStage.LOST},
    LeadStage.SITE_VISIT_DONE: {LeadStage.NEGOTIATION, LeadStage.LOST},
    LeadStage.NEGOTIATION: {LeadStage.BOOKED, LeadStage.LOST},
    LeadStage.BOOKED: {LeadStage.REGISTERED, LeadStage.LOST},
    LeadStage.REGISTERED: set(),
    LeadStage.LOST: set(),
}

# A Deal in one of these stages is closed — Database_Design_V1.md's own
# relationship diagram models Lead:Deal as 1-to-MANY ("Lead 1───* Deal"),
# so a closed Deal must never block a fresh one for the same Lead (e.g.
# re-engaging after Lost, or a repeat buyer after Registered).
TERMINAL_DEAL_STAGES = {LeadStage.LOST, LeadStage.REGISTERED}


class DealStageUpdate(BaseModel):
    stage: LeadStage
    actor: str = "system"


class DealValueUpdate(BaseModel):
    deal_value: float


class DealOut(BaseModel):
    id: str
    lead_id: str
    units_of_interest: list[str] = Field(default_factory=list)
    deal_value: float | None = None
    stage: LeadStage
    win_probability: int | None = None
    stalled_since: datetime | None = None
    created_at: datetime
    updated_at: datetime
