"""Booking & Payment endpoints — API_Specification_V1.md §10,
FR-PAY-001 through FR-PAY-007."""
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.db.mongo import get_db
from app.services.deal.service import DealNotFoundError
from app.services.knowledge.service import UnitNotFoundError
from app.services.lead.service import LeadNotFoundError
from app.services.booking.schemas import (
    BookingCreate,
    BookingOut,
    ConfirmDispatch,
    PaymentInstallmentOut,
    PaymentRecord,
)
from app.services.booking.service import (
    BookingNotFoundError,
    DispatchAlreadyConfirmedError,
    InstallmentNotFoundError,
    ManualBookingError,
    book_manually,
    confirm_dispatch,
    create_booking,
    get_booking,
    get_payment_schedule,
    list_bookings,
    record_payment,
)

router = APIRouter()


@router.get("/requests")
async def get_booking_requests(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Booking requests the agent has opened for a lead (newest first), with the proposed schedule."""
    from datetime import datetime, timezone

    from app.core.config import settings
    from app.services.booking_agent.plans import PLAN_LABELS
    from app.services.booking_agent.service import schedule_for

    out = []
    async for r in db.booking_requests.find({"lead_id": ObjectId(lead_id)}).sort("created_at", -1):
        quote = await db.quotations.find_one({"_id": r["quotation_id"]}) or {}
        item = {
            "id": str(r["_id"]), "status": r["status"], "plan": r.get("plan"),
            "plan_label": PLAN_LABELS.get(r.get("plan")), "sends": r["sends"], "total": quote.get("total_amount"),
            "booking_id": str(r["booking_id"]) if r.get("booking_id") else None, "payment_ref": r.get("payment_ref"),
            "schedule": [], "booking_amount": None,
            "escalation_id": None,
        }
        if r.get("plan") and quote:
            amount, rows = schedule_for(r, quote["total_amount"], datetime.now(timezone.utc).date())
            item["booking_amount"] = amount
            item["schedule"] = [{"label": x["trigger_event"], "amount": x["amount_due"], "due_date": x["due_date"].isoformat()} for x in rows]
        esc = await db.escalations.find_one({"type": "booking_confirm", "ref_id": str(r["_id"]), "status": "open"})
        item["escalation_id"] = str(esc["_id"]) if esc else None
        out.append(item)
    return out


async def _decide_request(db, request_id: str, decision: str, actor: str):
    """Confirm / cancel through the matching Inbox item, so the two never disagree."""
    from app.services.booking_agent import resolvers  # noqa: F401
    from app.services.booking_agent.service import BookingAgentError, cancel_request, confirm_booking
    from app.services.inbox.service import EscalationClosedError, EscalationNotFoundError, resolve

    esc = await db.escalations.find_one({"type": "booking_confirm", "ref_id": request_id, "status": "open"})
    try:
        if esc:
            return {"result": (await resolve(db, str(esc["_id"]), decision, actor=actor)).resolution}
        if decision == "confirm":
            return {"result": await confirm_booking(db, request_id, actor)}
        await cancel_request(db, request_id)
        return {"result": "Cancelled."}
    except (BookingAgentError, EscalationClosedError, EscalationNotFoundError) as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "invalid_state", "message": str(e)}})


class SendFormIn(BaseModel):
    lead_id: str


@router.post("/requests/send-form", status_code=201)
async def post_send_form(payload: SendFormIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Send (or re-send) the booking form now — the manual twin of the autonomous step."""
    from app.services.booking_agent.service import BookingAgentError, send_form_now

    try:
        return await send_form_now(db, payload.lead_id)
    except BookingAgentError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_send", "message": str(e)}})


@router.post("/requests/{request_id}/confirm")
async def post_confirm_request(request_id: str, payload: ConfirmDispatch, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await _decide_request(db, request_id, "confirm", payload.confirmed_by)


@router.post("/requests/{request_id}/cancel")
async def post_cancel_request(request_id: str, payload: ConfirmDispatch, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await _decide_request(db, request_id, "cancel", payload.confirmed_by)


@router.post("", response_model=BookingOut, status_code=201)
async def post_booking(payload: BookingCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_booking(
            db,
            deal_id=payload.deal_id,
            lead_id=payload.lead_id,
            unit_id=payload.unit_id,
            payment_plan_type=payload.payment_plan_type,
            booking_amount_paid=payload.booking_amount_paid,
            installments=payload.installments,
        )
    except (LeadNotFoundError, DealNotFoundError, UnitNotFoundError) as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.post("/manual", response_model=BookingOut, status_code=201)
async def post_manual_booking(payload: BookingCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    """A person books a unit for a deal closed offline: the deal is walked to Booked, skipping the
    site-visit and quotation steps that were never recorded."""
    try:
        return await book_manually(
            db, deal_id=payload.deal_id, lead_id=payload.lead_id, unit_id=payload.unit_id,
            payment_plan_type=payload.payment_plan_type, booking_amount_paid=payload.booking_amount_paid,
            installments=payload.installments,
        )
    except (LeadNotFoundError, DealNotFoundError, UnitNotFoundError) as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except ManualBookingError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_book", "message": str(e)}})


@router.get("", response_model=list[BookingOut])
async def get_bookings(deal_id: str | None = None, lead_id: str | None = None, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_bookings(db, deal_id=deal_id, lead_id=lead_id)


@router.get("/{booking_id}", response_model=BookingOut)
async def get_booking_by_id(booking_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_booking(db, booking_id)
    except BookingNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.post("/{booking_id}/confirm-dispatch", response_model=BookingOut)
async def post_confirm_dispatch(booking_id: str, payload: ConfirmDispatch, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await confirm_dispatch(db, booking_id, payload.confirmed_by)
    except BookingNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except DispatchAlreadyConfirmedError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "already_confirmed", "message": str(e)}})


@router.get("/{booking_id}/payment-schedule", response_model=list[PaymentInstallmentOut])
async def get_schedule(booking_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_payment_schedule(db, booking_id)
    except BookingNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.patch("/{booking_id}/payments/{installment_id}", response_model=PaymentInstallmentOut)
async def patch_payment(booking_id: str, installment_id: str, payload: PaymentRecord, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await record_payment(
            db, booking_id, installment_id, paid_amount=payload.paid_amount, receipt_ref=payload.receipt_ref
        )
    except InstallmentNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
