"""What each quotation inbox decision actually does."""
from datetime import datetime, timezone

from bson import ObjectId

from app.services.inbox.service import register_resolver
from app.services.lead.schemas import LeadStage
from app.services.lead.stage_actions import change_lead_stage
from app.services.quotation_agent import service as agent


async def _confirm(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "cancel":
        await agent.cancel_draft(db, esc["ref_id"])
        return "Cancelled — the agent will leave this deal to you."
    result = await agent.release(db, esc["ref_id"], actor)
    return {
        "delivered": "Sent to the lead on WhatsApp and email.",
        "held": "Marked sent, but this is a high-value deal — a manager must approve before it reaches the lead.",
        "undelivered": "Confirmed, but it could not be delivered — see the Inbox.",
    }[result]


async def _high_value(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "hold":
        return "Held — the quotation has not been sent to the lead."
    sent = await agent.approve_held_high_value(db, esc["ref_id"], actor)
    return "Approved and sent to the lead." if sent else "Approved, but it could not be delivered."


async def _discount_request(db, esc: dict, decision: str, actor: str) -> str:
    doc = await db.quotations.find_one({"_id": ObjectId(esc["ref_id"])})
    if not doc:
        return "Quotation not found."
    if decision == "decline":
        await db.quotations.update_one({"_id": doc["_id"]}, {"$set": {"buyer_response": None, "pending_request": None}})
        return "Kept the current price."
    from app.core.config import settings

    target = doc.get("pending_request", {}).get("target_pct") or doc["discount_pct"]
    pct = settings.estate360_quotation_max_auto_discount_pct if decision == "offer_max" else target
    deal = await db.deals.find_one({"_id": doc["deal_id"]})
    await agent.draft_quotation(db, str(doc["lead_id"]), deal, str(doc["unit_id"]), pct,
                                note=f"Revised at your request — discount now {pct:g}%.", change_note=doc.get("change_note"))
    return f"Drafted at {pct:g}% — confirm it in the Inbox."


async def _needs_human(db, esc: dict, decision: str, actor: str) -> str:
    lead_id = str(esc["lead_id"])
    if decision == "handle":
        lead = await db.leads.find_one({"_id": ObjectId(lead_id)})
        await db.deals.update_many({"lead_id": lead["_id"]}, {"$set": {"quotation_paused": True}})
        return "The agent will leave this deal to you."
    target = LeadStage.NURTURING if decision == "nurture" else LeadStage.LOST
    await change_lead_stage(db, lead_id, target, actor=actor)
    return f"Lead moved to {target.value}."


async def _no_response(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "resend":
        await db.quotations.update_one(
            {"_id": ObjectId(esc["ref_id"])},
            {"$set": {"chase_sends": 0, "last_chase_at": datetime.now(timezone.utc), "chase_closed": False}, "$inc": {"resend_round": 1}},
        )
        return "Reminders will start again."
    target = LeadStage.NURTURING if decision == "nurture" else LeadStage.LOST
    await change_lead_stage(db, str(esc["lead_id"]), target, actor=actor)
    return f"Lead moved to {target.value}."


async def _undeliverable(db, esc: dict, decision: str, actor: str) -> str:
    return "Noted — you are sending it yourself."


register_resolver("quotation_confirm", _confirm)
register_resolver("quotation_high_value", _high_value)
register_resolver("quotation_discount_request", _discount_request)
register_resolver("quotation_needs_human", _needs_human)
register_resolver("quotation_no_response", _no_response)
register_resolver("quotation_undeliverable", _undeliverable)
