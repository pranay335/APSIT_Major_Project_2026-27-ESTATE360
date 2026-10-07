"""What each site-visit inbox decision actually does."""
from datetime import datetime, timezone

from bson import ObjectId

from app.services.inbox.service import register_resolver
from app.services.lead.schemas import LeadStage
from app.services.lead.stage_actions import change_lead_stage
from app.services.visit_agent import service as visit


async def _not_scheduling(db, esc: dict, decision: str, actor: str) -> str:
    lead_id = str(esc["lead_id"])
    if decision == "send_new_slots":
        inv = await visit.create_invitation(db, lead_id, attempt=1)
        return "New slots will go out on the next run." if inv else "No free slots right now — try again later."
    target = LeadStage.NURTURING if decision == "nurture" else LeadStage.LOST
    await change_lead_stage(db, lead_id, target, actor=actor)
    return f"Lead moved to {target.value}."


async def _overdue(db, esc: dict, decision: str, actor: str) -> str:
    if decision != "no_show":
        return "Waiting for the site head's review."
    visit_doc = await db.site_visits.find_one({"_id": ObjectId(esc["ref_id"])})
    if not visit_doc:
        return "Visit not found."
    await db.site_visits.update_one({"_id": visit_doc["_id"]}, {"$set": {"attended": False}})
    await visit.start_reschedule(db, visit_doc, datetime.now(timezone.utc))
    return "Marked as a no-show; new slots will go out on the next run."


async def _reviews(db, esc: dict, decision: str, actor: str) -> str:
    visit_doc = await db.site_visits.find_one({"_id": ObjectId(esc["ref_id"])})
    if not visit_doc or not visit_doc.get("evaluation_draft"):
        return "Nothing to decide."
    draft = visit_doc["evaluation_draft"]
    if decision == "second_visit":
        await visit._rebook(db, visit_doc, draft, datetime.now(timezone.utc))
        return "A second visit will be offered."
    outcome = "positive" if decision == "positive" else "negative"
    await visit.finalize_visit(db, visit_doc, draft, outcome)
    return "Visit completed as positive." if outcome == "positive" else "Visit completed; lead moved to Nurturing."


register_resolver("visit_not_scheduling", _not_scheduling)
register_resolver("visit_overdue", _overdue)
register_resolver("visit_reviews_conflict", _reviews)
