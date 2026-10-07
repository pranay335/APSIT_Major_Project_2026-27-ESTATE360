"""Manual lifecycle moves for a Lead (e.g. to Nurturing or Lost).

Kept apart from lead/service.py because a lead that already has an open Deal
must move *through the Deal* — "Deal.stage mirrors Lead.customerState.stage
from Qualified onward" — and the Deal service itself depends on the lead
service, so this module sits above both.
"""
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import TERMINAL_DEAL_STAGES, DealStageUpdate
from app.services.deal.service import update_deal_stage
from app.services.lead.lifecycle import can_transition, set_lead_stage
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead, recompute_scores


class InvalidStageTransitionError(ValueError):
    """The requested move isn't allowed from the lead's current stage."""


async def change_lead_stage(db: AsyncIOMotorDatabase, lead_id: str, target: LeadStage, *, actor: str = "Manual") -> dict:
    lead = await get_lead(db, lead_id)
    if not lead:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    current = LeadStage(lead["customer_state"]["stage"])
    if target == current:
        return lead

    open_deal = await db.deals.find_one(
        {"lead_id": ObjectId(lead_id), "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}}
    )
    if open_deal:
        # Raises the Deal service's own transition / governance errors.
        await update_deal_stage(db, str(open_deal["_id"]), DealStageUpdate(stage=target, actor=actor))
    else:
        if not can_transition(current, target):
            raise InvalidStageTransitionError(f"Cannot move a lead from {current.value!r} to {target.value!r}")
        await set_lead_stage(db, lead_id, target, reason=f"Manual move {current.value} → {target.value}", actor=actor)
        await recompute_scores(db, lead_id)

    return await get_lead(db, lead_id)
