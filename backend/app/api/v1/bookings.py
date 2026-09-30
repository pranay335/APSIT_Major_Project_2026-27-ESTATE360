"""Booking & Payment endpoints — API_Specification_V1.md §10,
FR-PAY-001 through FR-PAY-007."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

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
    confirm_dispatch,
    create_booking,
    get_booking,
    get_payment_schedule,
    list_bookings,
    record_payment,
)

router = APIRouter()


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
