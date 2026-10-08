"""Booking Agent — automates Quotation Approved → Booked → payments.

  1. SEND THE FORM   — the lead gets the booking details and a secure form: payment plan, and the
                       reference of their booking-amount payment (payments are SIMULATED here).
  2. A PERSON CONFIRMS — the booking is created only after a human confirms it (the Inbox).
                       Confirming also verifies the booking-amount payment.
  3. FORWARD         — the confirmation and payment schedule go to the lead automatically.
  4. COLLECT         — reminders 7 days before and on the due date; the lead reports a payment on a
                       link; a person verifies it; overdue instalments are escalated.
  5. CLOSE           — when everything is paid a person is asked to mark the lead Won.

No LLM: it is all money. Only bookings created by this agent (`agent_managed`) get reminders and
escalations — bookings made by hand are left alone.
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.cadence import MAX_ATTEMPTS, RESEND_AFTER_DAYS
from app.services.channels.schemas import MessageChannel
from app.services.booking.schemas import InstallmentInput, PaymentPlanType
from app.services.booking.service import confirm_dispatch, create_booking, record_payment
from app.services.booking_agent.plans import PLAN_LABELS, build_schedule
from app.services.inbox.schemas import DecisionOption
from app.services.inbox.service import raise_escalation
from app.services.lead.schemas import LeadStage
from app.services.lead.service import get_lead
from app.services.quotation.pdf import rs
from app.services.quotation.schemas import QuotationStatus
from app.services.quotation_agent.service import _send_one, deliverable_channels, deal_quotations, open_deal
from app.services.visit_agent.slots import IST

AGENT = "BookingAgent"
FORM_RESEND_DAYS = RESEND_AFTER_DAYS
MAX_FORM_SENDS = MAX_ATTEMPTS

T_FORM = "booking_form_v1"
T_CONFIRMED = "booking_confirmation_v1"
T_REMIND_7 = "payment_reminder_t7_v1"
T_REMIND_3 = "payment_reminder_t3_v1"
T_REMIND_0 = "payment_reminder_t0_v1"
T_OVERDUE_NOTICE = "payment_overdue_notice_v1"

# FR-PAY-002/003/004: a reminder 7 days before (WhatsApp + email), 3 days before (email), and on the due date.
# FR-PAY-006: 7 days after the due date a formal overdue notice goes to the lead and a manager is alerted.
_REMINDER_ORDER = ("t7", "t3", "t0")
_REMINDER_TEMPLATES = {"t7": T_REMIND_7, "t3": T_REMIND_3, "t0": T_REMIND_0}
OVERDUE_NOTICE_DAYS = 7


class BookingAgentError(ValueError):
    pass


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _today(now: datetime):
    return _aware(now).astimezone(IST).date()


def accepted_quotation(quotes: list[dict]) -> dict | None:
    return next((q for q in quotes if q["status"] == QuotationStatus.ACCEPTED.value), None)


async def _send_all(
    db, lead: dict, subject: str, body: str, template: str, related_id: str, now: datetime, *, prefer_email: bool = False
) -> bool:
    """Send on every channel the lead allows. `prefer_email` sends by email only, falling back to the
    other channels if the lead has no deliverable email, so a reminder is never lost."""
    ok = False
    channels = deliverable_channels(lead)
    if prefer_email:
        channels = [c for c in channels if c == MessageChannel.EMAIL] or channels
    for ch in channels:
        ok = await _send_one(db, str(lead["_id"]), ch, subject, body, template, None, related_id, now) or ok
    return ok


def schedule_for(req: dict, total: float, start) -> tuple[float, list[dict]]:
    return build_schedule(total, req["plan"], settings.estate360_booking_amount_pct, start)


# ---- 1. the form --------------------------------------------------------------------------------

async def _send_form(db: AsyncIOMotorDatabase, lead: dict, req: dict, now: datetime) -> bool:
    from app.services.booking_agent import purposes as booking_purposes  # noqa: F401
    from app.services.portal import purposes  # noqa: F401
    from app.services.portal.service import create_link

    link = await create_link(db, str(lead["_id"]), "booking_form", ref_id=str(req["_id"]), ttl_days=7, now=now)
    first = (lead["name"] or "there").split()[0]
    body = (f"Hi {first}, thank you for approving your quotation! To book your home, please review the booking details and "
            f"choose your payment plan here: {link.url}")
    if not await _send_all(db, lead, "Your booking details", body, T_FORM, str(req["_id"]), now):
        return False
    await db.booking_requests.update_one({"_id": req["_id"]}, {"$set": {"last_sent_at": now}, "$inc": {"sends": 1}})
    return True


async def send_form_now(db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None) -> dict:
    """A person asks the system to send (or re-send) the booking form right now — the manual twin of
    the autonomous step. Ignores the resend wait and an earlier "I'll handle it", and raises
    BookingAgentError with a plain reason when it can't."""
    now = now or datetime.now(timezone.utc)
    lead = await get_lead(db, lead_id)
    if not lead:
        raise BookingAgentError("Lead not found.")
    if LeadStage(lead["customer_state"]["stage"]) != LeadStage.QUOTATION_APPROVED:
        raise BookingAgentError("A booking form can be sent once the lead has approved a quotation.")
    deal = await open_deal(db, lead["_id"])
    if not deal:
        raise BookingAgentError("This lead has no open deal.")
    quote = accepted_quotation(await deal_quotations(db, deal["_id"]))
    if not quote:
        raise BookingAgentError("There is no accepted quotation to book against.")
    if not deliverable_channels(lead):
        raise BookingAgentError("The lead hasn't agreed to WhatsApp or email, so the form can't be sent. Use \"Book manually\" in the Deal section instead.")

    req = await db.booking_requests.find_one({"deal_id": deal["_id"], "status": {"$in": ["pending", "submitted"]}})
    if req and req["status"] == "submitted":
        raise BookingAgentError("The lead already completed the form — confirm or cancel it below.")
    if not req:
        req = {"deal_id": deal["_id"], "lead_id": lead["_id"], "quotation_id": quote["_id"], "status": "pending", "sends": 0, "created_at": now}
        req["_id"] = (await db.booking_requests.insert_one(req)).inserted_id
    if deal.get("booking_paused"):
        await db.deals.update_one({"_id": deal["_id"]}, {"$set": {"booking_paused": False}})
    if not await _send_form(db, lead, req, now):
        raise BookingAgentError("The booking form could not be delivered. Try again, or use \"Book manually\".")
    return {"request_id": str(req["_id"]), "resent": req["sends"] > 0}


async def submit_form(db: AsyncIOMotorDatabase, request_id: str, answers: dict, *, now: datetime | None = None) -> str:
    """The lead chose a plan and reported their booking-amount payment → a person confirms."""
    now = now or datetime.now(timezone.utc)
    req = await db.booking_requests.find_one({"_id": ObjectId(request_id)})
    if not req or req["status"] != "pending":
        raise BookingAgentError("This booking form is no longer open.")
    plan = answers["plan"]
    quote = await db.quotations.find_one({"_id": req["quotation_id"]})
    if not quote:
        raise BookingAgentError("The quotation could not be found.")
    await db.booking_requests.update_one(
        {"_id": req["_id"]},
        {"$set": {"status": "submitted", "plan": plan, "payment_ref": answers["payment_ref"], "submitted_at": now}},
    )
    req.update(plan=plan, payment_ref=answers["payment_ref"])

    amount, rows = schedule_for(req, quote["total_amount"], _today(now))
    lead = await get_lead(db, str(req["lead_id"]))
    lines = " · ".join(f"{r['trigger_event']} {rs(r['amount_due'])} by {r['due_date']:%d %b %Y}" for r in rows)
    await raise_escalation(
        db, type="booking_confirm", title=f"Confirm booking for {lead['name'] if lead else 'the lead'}",
        reason=(f"Plan: {PLAN_LABELS[plan]}. Total {rs(quote['total_amount'])}; booking amount {rs(amount)} "
                f"(reference {answers['payment_ref']}) — confirming also verifies that payment. Then: {lines}. "
                "Confirming creates the booking and sends the confirmation to the lead."),
        options=[DecisionOption(key="confirm", label="Confirm booking", style="primary"),
                 DecisionOption(key="cancel", label="Cancel — I'll handle it", style="danger")],
        dedupe_key=f"booking_confirm:{req['_id']}", lead_id=str(req["lead_id"]),
        ref_type="booking_request", ref_id=str(req["_id"]), now=now,
    )
    return "Thank you! Our team will confirm your booking shortly and send you the details."


# ---- 2/3. confirm and forward ------------------------------------------------------------------------------

async def confirm_booking(db: AsyncIOMotorDatabase, request_id: str, confirmer: str, *, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    req = await db.booking_requests.find_one({"_id": ObjectId(request_id)})
    if not req or req["status"] != "submitted":
        raise BookingAgentError("This booking isn't waiting for confirmation.")
    quote = await db.quotations.find_one({"_id": req["quotation_id"]})
    amount, rows = schedule_for(req, quote["total_amount"], _today(now))

    booking = await create_booking(
        db, deal_id=str(req["deal_id"]), lead_id=str(req["lead_id"]), unit_id=str(quote["unit_id"]),
        payment_plan_type=PaymentPlanType(req["plan"]), booking_amount_paid=amount,
        installments=[InstallmentInput(**r) for r in rows],
    )
    await db.bookings.update_one(
        {"_id": ObjectId(booking.id)},
        {"$set": {"agent_managed": True, "payment_ref": req.get("payment_ref"), "total_amount": quote["total_amount"]}},
    )
    await confirm_dispatch(db, booking.id, confirmer)  # the mandatory human gate (FR-PAY-007)
    await db.booking_requests.update_one(
        {"_id": req["_id"]}, {"$set": {"status": "confirmed", "booking_id": ObjectId(booking.id), "confirmed_by": confirmer, "confirmed_at": now}}
    )

    lead = await get_lead(db, str(req["lead_id"]))
    first = (lead["name"] or "there").split()[0]
    schedule = "\n".join(f"- {r['trigger_event']}: {rs(r['amount_due'])} by {r['due_date']:%d %b %Y}" for r in rows)
    body = (f"Hi {first}, your booking is confirmed! Booking amount received: {rs(amount)}. "
            f"Total: {rs(quote['total_amount'])}. Your payment schedule:\n{schedule}\nWe'll remind you before each date.")
    sent = await _send_all(db, lead, "Your booking is confirmed", body, T_CONFIRMED, booking.id, now)
    return "Booking created and the confirmation sent to the lead." if sent else "Booking created, but the confirmation could not be delivered."


async def cancel_request(db: AsyncIOMotorDatabase, request_id: str) -> None:
    req = await db.booking_requests.find_one({"_id": ObjectId(request_id)})
    if not req or req["status"] not in ("pending", "submitted"):
        raise BookingAgentError("This booking request is already closed.")
    await db.booking_requests.update_one({"_id": req["_id"]}, {"$set": {"status": "cancelled"}})
    await db.deals.update_one({"_id": req["deal_id"]}, {"$set": {"booking_paused": True}})


# ---- payments ---------------------------------------------------------------------------------------------------------

async def report_payment(db: AsyncIOMotorDatabase, installment_id: str, amount: float, reference: str, *, now: datetime | None = None) -> str:
    """The lead says they paid an instalment → a person verifies it."""
    now = now or datetime.now(timezone.utc)
    inst = await db.payment_installments.find_one({"_id": ObjectId(installment_id)})
    if not inst or inst["status"] == "Paid":
        raise BookingAgentError("This instalment is already paid.")
    await db.payment_installments.update_one({"_id": inst["_id"]}, {"$set": {"reported": {"amount": amount, "reference": reference, "at": now}}})
    booking = await db.bookings.find_one({"_id": inst["booking_id"]})
    lead = await get_lead(db, str(booking["lead_id"]))
    await raise_escalation(
        db, type="payment_verify", title=f"Verify {lead['name'] if lead else 'the lead'}'s payment of {rs(amount)}",
        reason=f"They report paying {inst['trigger_event'] or 'an instalment'} (due {inst['due_date']}) — reference {reference}. Check it against your records.",
        options=[DecisionOption(key="verify", label="Verified — record payment", style="primary"),
                 DecisionOption(key="reject", label="Can't verify", style="danger")],
        dedupe_key=f"payment_verify:{inst['_id']}:{now.isoformat()}", lead_id=str(booking["lead_id"]),
        ref_type="installment", ref_id=installment_id, now=now,
    )
    return "Thank you — we'll verify your payment and confirm shortly."


async def _payments_step(db: AsyncIOMotorDatabase, lead: dict, now: datetime) -> str:
    from app.services.booking_agent import purposes as booking_purposes  # noqa: F401
    from app.services.portal import purposes  # noqa: F401
    from app.services.portal.service import create_link

    today = _today(now)
    async for booking in db.bookings.find({"lead_id": lead["_id"], "agent_managed": True}):
        insts = [i async for i in db.payment_installments.find({"booking_id": booking["_id"]}).sort("installment_number", 1)]
        unpaid = [i for i in insts if i["status"] != "Paid"]
        if insts and not unpaid:
            _, created = await raise_escalation(
                db, type="booking_complete", title=f"All payments recorded for {lead['name']}",
                reason="Every instalment is paid. Mark the lead as Won?",
                options=[DecisionOption(key="won", label="Mark as Won", style="primary"), DecisionOption(key="not_yet", label="Not yet")],
                dedupe_key=f"booking_complete:{booking['_id']}", lead_id=str(lead["_id"]),
                ref_type="booking", ref_id=str(booking["_id"]), now=now,
            )
            return "escalated" if created else "skipped:already_escalated"
        for inst in unpaid:
            if inst.get("reported"):
                continue  # waiting for a person to verify
            due = inst["due_date"] if not isinstance(inst["due_date"], str) else datetime.fromisoformat(inst["due_date"]).date()
            days = (due - today).days
            reminders = inst.get("reminders") or {}
            key = "t0" if days <= 0 else ("t3" if days <= 3 else ("t7" if days <= 7 else None))
            later = _REMINDER_ORDER[_REMINDER_ORDER.index(key) + 1:] if key else ()
            if key and key not in reminders and not any(k in reminders for k in later):
                link = await create_link(db, str(lead["_id"]), "payment_report", ref_id=str(inst["_id"]), ttl_days=30, now=now)
                first = (lead["name"] or "there").split()[0]
                when = "is due today" if days == 0 else f"was due on {due:%d %b %Y}" if days < 0 else f"is due on {due:%d %b %Y}"
                body = (f"Hi {first}, a reminder: your {inst['trigger_event'] or 'next'} payment of {rs(inst['amount_due'])} {when}. "
                        f"Once you've paid, tell us here: {link.url}")
                ok = await _send_all(db, lead, "Payment reminder", body, _REMINDER_TEMPLATES[key], str(inst["_id"]), now, prefer_email=key == "t3")
                await db.payment_installments.update_one({"_id": inst["_id"]}, {"$set": {f"reminders.{key}": now}})
                return "reminded" if ok else "skipped:reminder_not_sent"
            if days <= -OVERDUE_NOTICE_DAYS and "t0" in reminders:
                if "overdue_notice" not in reminders:
                    link = await create_link(db, str(lead["_id"]), "payment_report", ref_id=str(inst["_id"]), ttl_days=30, now=now)
                    notice = (f"Dear {lead['name'] or 'Customer'}, this is a formal notice: your {inst['trigger_event'] or 'instalment'} payment of "
                              f"{rs(inst['amount_due'])}, due on {due:%d %b %Y}, is now {-days} days overdue. Please pay it and confirm here: "
                              f"{link.url}. If you have already paid, please tell us at the same link. Our team has been informed.")
                    await _send_all(db, lead, "Formal notice: payment overdue", notice, T_OVERDUE_NOTICE, str(inst["_id"]), now)
                    await db.payment_installments.update_one({"_id": inst["_id"]}, {"$set": {"reminders.overdue_notice": now}})
                _, created = await raise_escalation(
                    db, type="payment_overdue", title=f"{lead['name']}'s payment is overdue",
                    reason=f"{inst['trigger_event'] or 'An instalment'} of {rs(inst['amount_due'])} was due on {due:%d %b %Y} and has not been paid or reported.",
                    options=[DecisionOption(key="remind", label="Send another reminder", style="primary"), DecisionOption(key="handled", label="I'll follow up")],
                    dedupe_key=f"payment_overdue:{inst['_id']}", lead_id=str(lead["_id"]),
                    ref_type="installment", ref_id=str(inst["_id"]), now=now,
                )
                if created:
                    return "escalated"
    return "skipped:nothing_due"


# ---- autonomous operation ---------------------------------------------------------------------------------------

async def run_autonomous(db: AsyncIOMotorDatabase, llm, lead_id: str, *, now: datetime | None = None) -> str:
    """One autonomous step for a lead in Quotation Approved / Booked.
    Returns "form_sent", "form_resent", "reminded", "escalated" or "skipped:<why>"."""
    now = now or datetime.now(timezone.utc)
    lead = await get_lead(db, lead_id)
    if not lead:
        return "skipped:no_lead"
    stage = LeadStage(lead["customer_state"]["stage"])

    if stage == LeadStage.BOOKED:
        return await _payments_step(db, lead, now)
    if stage != LeadStage.QUOTATION_APPROVED:
        return "skipped:wrong_stage"

    deal = await open_deal(db, lead["_id"])
    if not deal:
        return "skipped:no_deal"
    if deal.get("booking_paused"):
        return "skipped:paused"
    if await db.escalations.find_one({"lead_id": lead["_id"], "type": "booking_needs_human", "status": "open"}):
        return "skipped:awaiting_decision"
    quote = accepted_quotation(await deal_quotations(db, deal["_id"]))
    if not quote:
        return "skipped:no_accepted_quotation"
    if not deliverable_channels(lead):
        return "skipped:no_channel"

    req = await db.booking_requests.find_one({"deal_id": deal["_id"], "status": {"$in": ["pending", "submitted"]}})
    if req and req["status"] == "submitted":
        return "skipped:awaiting_confirmation"
    if not req:
        req = {"deal_id": deal["_id"], "lead_id": lead["_id"], "quotation_id": quote["_id"], "status": "pending", "sends": 0, "created_at": now}
        req["_id"] = (await db.booking_requests.insert_one(req)).inserted_id
        return "form_sent" if await _send_form(db, lead, req, now) else "skipped:form_not_sent"

    if req.get("last_sent_at") and now < _aware(req["last_sent_at"]) + timedelta(days=FORM_RESEND_DAYS):
        return "skipped:waiting"
    if req["sends"] >= MAX_FORM_SENDS:
        await db.booking_requests.update_one({"_id": req["_id"]}, {"$set": {"status": "closed"}})
        _, created = await raise_escalation(
            db, type="booking_needs_human", title=f"{lead['name']} hasn't completed the booking form",
            reason=f"The booking form was sent {MAX_FORM_SENDS} times without an answer.",
            options=[DecisionOption(key="send_again", label="Send the form again", style="primary"),
                     DecisionOption(key="handle", label="I'll handle it"), DecisionOption(key="nurture", label="Move to Nurturing"),
                     DecisionOption(key="lost", label="Mark as Lost", style="danger")],
            dedupe_key=f"booking_needs_human:{req['_id']}", lead_id=str(lead["_id"]), ref_type="booking_request", ref_id=str(req["_id"]), now=now,
        )
        return "escalated" if created else "skipped:already_escalated"
    return "form_resent" if await _send_form(db, lead, req, now) else "skipped:form_not_sent"
