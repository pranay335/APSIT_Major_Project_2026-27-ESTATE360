"""Booking / PaymentInstallment — Database_Design_V1.md §4.8,
FR-PAY-001 through FR-PAY-007.

Payment installment schedules are entered directly by whoever creates the
Booking (the real negotiated plan) rather than auto-generated from
assumed construction milestones or percentages — there is no real
construction-progress entity in this build, so inventing milestone dates
would be fabricated data, not a real payment plan.
"""
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class PaymentPlanType(str, Enum):
    CLP = "CLP"
    DOWN_PAYMENT = "DownPayment"
    FLEXI = "Flexi"


class InstallmentStatus(str, Enum):
    UPCOMING = "Upcoming"
    DUE = "Due"
    PAID = "Paid"
    OVERDUE = "Overdue"


class InstallmentInput(BaseModel):
    due_date: date
    amount_due: float
    trigger_event: str | None = None


class BookingCreate(BaseModel):
    deal_id: str
    lead_id: str
    unit_id: str
    payment_plan_type: PaymentPlanType
    booking_amount_paid: float
    installments: list[InstallmentInput] = Field(default_factory=list)


class PaymentRecord(BaseModel):
    paid_amount: float
    receipt_ref: str | None = None


class ConfirmDispatch(BaseModel):
    confirmed_by: str


class PaymentInstallmentOut(BaseModel):
    id: str
    booking_id: str
    installment_number: int
    due_date: date
    amount_due: float
    trigger_event: str | None = None
    status: InstallmentStatus
    amount_paid: float | None = None
    paid_at: datetime | None = None
    receipt_ref: str | None = None
    # Computed at read-time from due_date/status — never stored, so it's
    # always current rather than stale from a scheduler that doesn't exist.
    is_overdue: bool


class BookingOut(BaseModel):
    id: str
    deal_id: str
    lead_id: str
    unit_id: str
    payment_plan_type: PaymentPlanType
    booking_amount_paid: float
    # FR-PAY-007 — null until an explicit human confirms; nothing may
    # claim the booking confirmation was sent before then.
    dispatch_confirmed_by: str | None = None
    created_at: datetime
