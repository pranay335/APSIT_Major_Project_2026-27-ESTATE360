"""What the early-stage inbox decisions do."""
from bson import ObjectId

from app.services.inbox.service import register_resolver
from app.services.lead.schemas import LeadStage
from app.services.lead.stage_actions import change_lead_stage


async def _unresponsive(db, esc: dict, decision: str, actor: str) -> str:
    lead_id = str(esc["lead_id"])
    if decision == "keep_trying":
        # Close any stale request so a fresh round starts at the next stall check.
        await db.engagement_requests.update_many({"lead_id": ObjectId(lead_id), "status": "pending"}, {"$set": {"status": "closed"}})
        return "The lead will be asked again on the next run."
    if decision == "handle":
        return "You are following up personally."
    target = LeadStage.NURTURING if decision == "nurture" else LeadStage.LOST
    await change_lead_stage(db, lead_id, target, actor=actor)
    return f"Lead moved to {target.value}."


async def _no_inventory(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "nurture":
        await change_lead_stage(db, str(esc["lead_id"]), LeadStage.NURTURING, actor=actor)
        return "Lead moved to Nurturing."
    return "Waiting for inventory." if decision == "keep_waiting" else "You are handling it."


register_resolver("lead_unresponsive", _unresponsive)
register_resolver("no_matching_inventory", _no_inventory)
