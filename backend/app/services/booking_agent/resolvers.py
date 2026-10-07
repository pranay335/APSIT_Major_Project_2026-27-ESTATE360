"""What each booking inbox decision actually does."""
from datetime import datetime, timezone

from bson import ObjectId

from app.services.booking.service import record_payment
from app.services.booking_agent import service as agent
from app.services.inbox.service import register_resolver
from app.services.lead.schemas import LeadStage
from app.services.lead.stage_actions import change_lead_stage
from app.services.quotation.pdf import rs


async def _booking_confirm(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "cancel":
        await agent.cancel_request(db, esc["ref_id"])
        return "Cancelled — the agent will leave this booking to you."
    return await agent.confirm_booking(db, esc["ref_id"], actor)


async def _payment_verify(db, esc: dict, decision: str, actor: str) -> str:
    inst = await db.payment_installments.find_one({"_id": ObjectId(esc["ref_id"])})
    if not inst or not inst.get("reported"):
        return "Nothing to verify."
    booking = await db.bookings.find_one({"_id": inst["booking_id"]})
    lead = await db.leads.find_one({"_id": booking["lead_id"]})
    now = datetime.now(timezone.utc)
    if decision == "verify":
        rep = inst["reported"]
        await record_payment(db, str(booking["_id"]), str(inst["_id"]), paid_amount=rep["amount"], receipt_ref=rep["reference"])
        await db.payment_installments.update_one({"_id": inst["_id"]}, {"$unset": {"reported": ""}})
        await agent._send_all(db, lead, "Payment received", f"Hi {lead['name'].split()[0]}, we've received your payment of {rs(rep['amount'])}. Thank you!",
                              agent.T_REMIND_0, str(inst["_id"]), now)
        return "Payment recorded."
    await db.payment_installments.update_one({"_id": inst["_id"]}, {"$unset": {"reported": ""}})
    await agent._send_all(db, lead, "About your payment", f"Hi {lead['name'].split()[0]}, we couldn't verify the payment you reported. Please check the reference and tell us again.",
                          agent.T_REMIND_0, str(inst["_id"]), now)
    return "Rejected — the lead was asked to check and report again."


async def _payment_overdue(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "handled":
        return "You are following up."
    inst = await db.payment_installments.find_one({"_id": ObjectId(esc["ref_id"])})
    if inst:
        await db.payment_installments.update_one({"_id": inst["_id"]}, {"$unset": {"reminders.t0": ""}})
    return "Another reminder will go out on the next run."


async def _needs_human(db, esc: dict, decision: str, actor: str) -> str:
    lead_id = str(esc["lead_id"])
    if decision == "handle":
        await db.deals.update_many({"lead_id": ObjectId(lead_id)}, {"$set": {"booking_paused": True}})
        return "The agent will leave this booking to you."
    if decision == "send_again":
        await db.booking_requests.update_one({"_id": ObjectId(esc["ref_id"])}, {"$set": {"status": "pending", "sends": 0, "last_sent_at": None}})
        return "The booking form will go out again on the next run."
    target = LeadStage.NURTURING if decision == "nurture" else LeadStage.LOST
    await change_lead_stage(db, lead_id, target, actor=actor)
    return f"Lead moved to {target.value}."


async def _complete(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "not_yet":
        return "Left as Booked."
    await change_lead_stage(db, str(esc["lead_id"]), LeadStage.WON, actor=actor)
    return "Lead marked as Won."


register_resolver("booking_confirm", _booking_confirm)
register_resolver("payment_verify", _payment_verify)
register_resolver("payment_overdue", _payment_overdue)
register_resolver("booking_needs_human", _needs_human)
register_resolver("booking_complete", _complete)
