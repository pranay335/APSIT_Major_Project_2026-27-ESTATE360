"""Booking Service — Database_Design_V1.md §4.8, FR-PAY-001..007.

Creating a Booking is what actually moves a Deal into `Booked` — the
same "system-created side effect" discipline every module in this build
follows (Deal marks its units unavailable on that same transition,
already wired). Confirming dispatch (FR-PAY-007) is a mandatory,
non-negotiable Human-In-The-Loop gate — not a threshold-based governance
rule, since there is no scenario in which this step is ever automated.
"""
from datetime import date, datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import DealStageUpdate
from app.services.deal.service import (
    DealStageBlockedByGovernanceError,
    InvalidDealStageTransitionError,
    get_deal,
    update_deal_stage,
)
from app.services.governance.audit_log import write_entry as write_governance_entry
from app.services.governance.schemas import ActionType, Decision
from app.services.knowledge.schemas import AvailabilityStatus
from app.services.knowledge.service import get_unit
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead
from app.services.booking.schemas import (
    BookingOut,
    InstallmentStatus,
    PaymentInstallmentOut,
)


class BookingNotFoundError(ValueError):
    """Raised when booking_id does not reference an existing Booking."""


class InstallmentNotFoundError(ValueError):
    """Raised when installment_id does not reference an existing
    PaymentInstallment on the given Booking."""


class DispatchAlreadyConfirmedError(ValueError):
    """Raised when confirm-dispatch is called on a Booking that already
    has a confirmer — confirmation is a one-way gate, not re-triggerable."""


async def create_booking(
    db: AsyncIOMotorDatabase,
    *,
    deal_id: str,
    lead_id: str,
    unit_id: str,
    payment_plan_type,
    booking_amount_paid: float,
    installments: list,
) -> BookingOut:
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    await get_deal(db, deal_id)  # raises DealNotFoundError
    await get_unit(db, unit_id)  # raises UnitNotFoundError

    now = datetime.now(timezone.utc)
    doc = {
        "deal_id": ObjectId(deal_id),
        "lead_id": ObjectId(lead_id),
        "unit_id": ObjectId(unit_id),
        "payment_plan_type": payment_plan_type.value if hasattr(payment_plan_type, "value") else payment_plan_type,
        "booking_amount_paid": booking_amount_paid,
        "dispatch_confirmed_by": None,
        "created_at": now,
    }
    result = await db.bookings.insert_one(doc)
    doc["_id"] = result.inserted_id

    for i, inst in enumerate(installments, start=1):
        await db.payment_installments.insert_one(
            {
                "booking_id": doc["_id"],
                "installment_number": i,
                "due_date": inst.due_date.isoformat(),
                "amount_due": inst.amount_due,
                "trigger_event": inst.trigger_event,
                "status": InstallmentStatus.UPCOMING.value,
                "amount_paid": None,
                "paid_at": None,
                "receipt_ref": None,
            }
        )

    # The Booking is the authoritative record of which unit was actually
    # booked — not Deal.units_of_interest, which only reflects Property
    # Matching's earlier shortlist and may not include the unit the buyer
    # ultimately picked during negotiation. Marked directly here (FR-INV-003)
    # rather than left to the Deal's own Booked-stage side effect.
    await db.property_units.update_one(
        {"_id": ObjectId(unit_id)}, {"$set": {"availability_status": AvailabilityStatus.BOOKED.value, "updated_at": now}}
    )

    # Booking a unit is what actually closes the Deal's negotiation.
    # Best-effort: a Deal separately blocked by the high-value gate, or
    # already Booked (a second Booking on the same Deal), must not stop
    # this Booking itself from being created and returned.
    try:
        await update_deal_stage(db, deal_id, DealStageUpdate(stage=LeadStage.BOOKED, actor="system"))
    except (InvalidDealStageTransitionError, DealStageBlockedByGovernanceError):
        pass

    return _booking_to_out(doc)


class ManualBookingError(ValueError):
    """The deal or unit cannot be booked by hand."""


# The forward path a deal takes to reach Quotation Approved, from which a Booking closes it.
_PATH_TO_APPROVAL = [
    LeadStage.QUALIFIED, LeadStage.SITE_VISIT_SCHEDULED, LeadStage.SITE_VISIT_COMPLETED,
    LeadStage.QUOTATION_SENT, LeadStage.QUOTATION_APPROVED,
]
_CLOSED_STAGES = {LeadStage.BOOKED, LeadStage.WON, LeadStage.LOST}


async def book_manually(
    db: AsyncIOMotorDatabase,
    *,
    deal_id: str,
    lead_id: str,
    unit_id: str,
    payment_plan_type,
    booking_amount_paid: float,
    installments: list,
    actor: str = "Manual",
) -> BookingOut:
    """A person books a unit for a deal that was closed outside the system (no site visit or quotation was
    recorded). The deal is walked forward through the normal stages, so the stage history and scores stay
    consistent, then the Booking is created exactly as for an approved quotation. This is the human
    decision, so the high-value manager gate does not block it; the audit log records who did it. The
    dispatch confirmation (FR-PAY-007) is still a separate human step."""
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    deal = await get_deal(db, deal_id)
    if deal.lead_id != lead_id:
        raise ManualBookingError("This deal belongs to a different lead.")
    if deal.stage in _CLOSED_STAGES:
        raise ManualBookingError(f"This deal is already {deal.stage.value}.")
    if await db.bookings.find_one({"deal_id": ObjectId(deal_id)}):
        raise ManualBookingError("This deal already has a booking.")
    unit = await get_unit(db, unit_id)
    shortlisted = unit_id in deal.units_of_interest
    if unit.availability_status != AvailabilityStatus.AVAILABLE and not (
        shortlisted and unit.availability_status in (AvailabilityStatus.RESERVED, AvailabilityStatus.ON_HOLD)
    ):
        raise ManualBookingError(f"Unit {unit.unit_number} is {unit.availability_status.value}, so it cannot be booked.")

    stage = deal.stage
    if stage == LeadStage.NURTURING:
        await update_deal_stage(db, deal_id, DealStageUpdate(stage=LeadStage.QUALIFIED, actor=actor), bypass_high_value_gate=True)
        stage = LeadStage.QUALIFIED
    for target in _PATH_TO_APPROVAL[_PATH_TO_APPROVAL.index(stage) + 1:]:
        await update_deal_stage(db, deal_id, DealStageUpdate(stage=target, actor=actor), bypass_high_value_gate=True)

    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, payment_plan_type=payment_plan_type,
        booking_amount_paid=booking_amount_paid, installments=installments,
    )
    await write_governance_entry(
        db, action_type="manual_booking", proposed_by=actor, decision=Decision.ALLOWED, rules_checked=[],
        human_approval_required=False, subject_lead_id=lead_id, subject_deal_id=deal_id,
    )
    return booking


async def get_booking(db: AsyncIOMotorDatabase, booking_id: str) -> BookingOut:
    doc = await db.bookings.find_one({"_id": ObjectId(booking_id)})
    if not doc:
        raise BookingNotFoundError(f"Booking {booking_id!r} does not exist")
    return _booking_to_out(doc)


async def list_bookings(
    db: AsyncIOMotorDatabase, *, deal_id: str | None = None, lead_id: str | None = None
) -> list[BookingOut]:
    query: dict = {}
    if deal_id:
        query["deal_id"] = ObjectId(deal_id)
    if lead_id:
        query["lead_id"] = ObjectId(lead_id)
    cursor = db.bookings.find(query).sort("created_at", -1)
    return [_booking_to_out(doc) async for doc in cursor]


async def get_payment_schedule(db: AsyncIOMotorDatabase, booking_id: str) -> list[PaymentInstallmentOut]:
    if not await db.bookings.find_one({"_id": ObjectId(booking_id)}):
        raise BookingNotFoundError(f"Booking {booking_id!r} does not exist")
    cursor = db.payment_installments.find({"booking_id": ObjectId(booking_id)}).sort("installment_number", 1)
    return [_installment_to_out(doc) async for doc in cursor]


async def record_payment(
    db: AsyncIOMotorDatabase, booking_id: str, installment_id: str, *, paid_amount: float, receipt_ref: str | None
) -> PaymentInstallmentOut:
    doc = await db.payment_installments.find_one({"_id": ObjectId(installment_id)})
    if not doc or str(doc["booking_id"]) != booking_id:
        raise InstallmentNotFoundError(
            f"Installment {installment_id!r} does not exist on Booking {booking_id!r}"
        )

    now = datetime.now(timezone.utc)
    await db.payment_installments.update_one(
        {"_id": doc["_id"]},
        {
            "$set": {
                "status": InstallmentStatus.PAID.value,
                "amount_paid": paid_amount,
                "paid_at": now,
                "receipt_ref": receipt_ref,
            }
        },
    )
    updated = await db.payment_installments.find_one({"_id": doc["_id"]})
    return _installment_to_out(updated)


async def confirm_dispatch(db: AsyncIOMotorDatabase, booking_id: str, confirmed_by: str) -> BookingOut:
    doc = await db.bookings.find_one({"_id": ObjectId(booking_id)})
    if not doc:
        raise BookingNotFoundError(f"Booking {booking_id!r} does not exist")
    if doc.get("dispatch_confirmed_by"):
        raise DispatchAlreadyConfirmedError(f"Booking {booking_id!r} dispatch was already confirmed")

    await db.bookings.update_one({"_id": doc["_id"]}, {"$set": {"dispatch_confirmed_by": confirmed_by}})

    # FR-PAY-007 — a real audit entry recording who confirmed, same
    # convention Campaign approvals and Quotation approvals already use.
    await write_governance_entry(
        db,
        action_type=ActionType.BOOKING_DISPATCH_CONFIRMATION.value,
        proposed_by=confirmed_by,
        decision=Decision.ALLOWED,
        rules_checked=[],
        human_approval_required=False,
        subject_lead_id=str(doc["lead_id"]),
        subject_deal_id=str(doc["deal_id"]),
        approver_id=confirmed_by,
        approval_decision=f"Booking confirmation dispatched for Booking {booking_id}",
    )

    updated = await db.bookings.find_one({"_id": doc["_id"]})
    return _booking_to_out(updated)


def _booking_to_out(doc: dict) -> BookingOut:
    return BookingOut(
        id=str(doc["_id"]),
        deal_id=str(doc["deal_id"]),
        lead_id=str(doc["lead_id"]),
        unit_id=str(doc["unit_id"]),
        payment_plan_type=doc["payment_plan_type"],
        booking_amount_paid=doc["booking_amount_paid"],
        dispatch_confirmed_by=doc.get("dispatch_confirmed_by"),
        created_at=doc["created_at"],
    )


def _installment_to_out(doc: dict) -> PaymentInstallmentOut:
    due_date = doc["due_date"]
    if isinstance(due_date, str):
        due_date = date.fromisoformat(due_date)
    is_overdue = doc["status"] != InstallmentStatus.PAID.value and due_date < datetime.now(timezone.utc).date()
    return PaymentInstallmentOut(
        id=str(doc["_id"]),
        booking_id=str(doc["booking_id"]),
        installment_number=doc["installment_number"],
        due_date=due_date,
        amount_due=doc["amount_due"],
        trigger_event=doc.get("trigger_event"),
        status=InstallmentStatus(doc["status"]),
        amount_paid=doc.get("amount_paid"),
        paid_at=doc.get("paid_at"),
        receipt_ref=doc.get("receipt_ref"),
        is_overdue=is_overdue,
    )
