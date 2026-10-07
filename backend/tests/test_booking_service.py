"""Booking / PaymentInstallment Service — Database_Design_V1.md §4.8,
FR-PAY-001..007. Against an in-memory Mongo double, per
Testing_Strategy_V1.md §4.
"""
from datetime import date, timedelta

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.booking.schemas import InstallmentInput, InstallmentStatus, PaymentPlanType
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
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.schemas import DealStageUpdate
from app.services.deal.service import get_deal, get_or_create_deal, update_deal_stage
from app.services.knowledge.schemas import Configuration, PropertyProjectCreate, PropertyUnitCreate
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import LeadCreate, LeadStage
from app.services.lead.service import LeadNotFoundError, create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


_phone_counter = 0


async def _make_deal_at_negotiation(db):
    global _phone_counter
    _phone_counter += 1
    phone = f"92765432{_phone_counter:02d}"

    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone=phone, campaign_id=child.id, channel="webform"))
    deal = await get_or_create_deal(db, lead.id)
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_SENT))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_APPROVED))

    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    unit = await create_unit(db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000))

    return lead.id, deal.id, unit.id


async def test_creating_a_booking_advances_deal_to_booked_and_marks_unit_booked(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)

    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[],
    )

    assert booking.dispatch_confirmed_by is None
    deal = await get_deal(db, deal_id)
    assert deal.stage == LeadStage.BOOKED

    unit_doc = await db.property_units.find_one({"unit_number": "A-101"})
    assert unit_doc["availability_status"] == "Booked"


async def test_installments_are_persisted_from_real_input_not_generated(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    installments = [
        InstallmentInput(due_date=date(2026, 10, 1), amount_due=3500000, trigger_event="Foundation"),
        InstallmentInput(due_date=date(2027, 1, 1), amount_due=3500000, trigger_event="Possession"),
    ]

    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.CLP, booking_amount_paid=500000, installments=installments,
    )

    schedule = await get_payment_schedule(db, booking.id)
    assert len(schedule) == 2
    assert schedule[0].installment_number == 1
    assert schedule[0].trigger_event == "Foundation"
    assert schedule[0].status == InstallmentStatus.UPCOMING


async def test_recording_a_payment_marks_installment_paid(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000,
        installments=[InstallmentInput(due_date=date(2026, 10, 1), amount_due=7000000)],
    )
    schedule = await get_payment_schedule(db, booking.id)
    installment_id = schedule[0].id

    updated = await record_payment(db, booking.id, installment_id, paid_amount=7000000, receipt_ref="RCPT-001")

    assert updated.status == InstallmentStatus.PAID
    assert updated.amount_paid == 7000000
    assert updated.receipt_ref == "RCPT-001"
    assert updated.paid_at is not None


async def test_overdue_is_computed_not_stored(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    past_due = date.today() - timedelta(days=5)
    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000,
        installments=[InstallmentInput(due_date=past_due, amount_due=7000000)],
    )

    schedule = await get_payment_schedule(db, booking.id)
    assert schedule[0].is_overdue is True
    assert schedule[0].status == InstallmentStatus.UPCOMING  # status itself untouched

    await record_payment(db, booking.id, schedule[0].id, paid_amount=7000000, receipt_ref=None)
    paid_schedule = await get_payment_schedule(db, booking.id)
    assert paid_schedule[0].is_overdue is False  # paid installments are never overdue


async def test_record_payment_raises_when_installment_does_not_belong_to_booking(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    booking_a = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000,
        installments=[InstallmentInput(due_date=date(2026, 10, 1), amount_due=7000000)],
    )
    schedule = await get_payment_schedule(db, booking_a.id)

    with pytest.raises(InstallmentNotFoundError):
        await record_payment(db, "000000000000000000000000", schedule[0].id, paid_amount=1, receipt_ref=None)


async def test_confirm_dispatch_sets_confirmer_and_is_not_repeatable(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[],
    )
    assert booking.dispatch_confirmed_by is None

    confirmed = await confirm_dispatch(db, booking.id, "Manager Priya")
    assert confirmed.dispatch_confirmed_by == "Manager Priya"

    with pytest.raises(DispatchAlreadyConfirmedError):
        await confirm_dispatch(db, booking.id, "Manager Priya")


async def test_confirm_dispatch_writes_a_real_audit_entry(db):
    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    booking = await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[],
    )
    await confirm_dispatch(db, booking.id, "Manager Priya")

    entry = await db.governance_audit_log.find_one({"action_type": "booking_dispatch_confirmation"})
    assert entry is not None
    assert entry["approver_id"] == "Manager Priya"


async def test_create_booking_raises_for_unknown_lead(db):
    _, deal_id, unit_id = await _make_deal_at_negotiation(db)
    with pytest.raises(LeadNotFoundError):
        await create_booking(
            db, deal_id=deal_id, lead_id="000000000000000000000000", unit_id=unit_id,
            payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[],
        )


async def test_get_booking_raises_for_unknown_id(db):
    with pytest.raises(BookingNotFoundError):
        await get_booking(db, "000000000000000000000000")


async def test_list_bookings_filters_by_lead_id(db):
    lead_id_a, deal_id_a, unit_id_a = await _make_deal_at_negotiation(db)
    lead_id_b, deal_id_b, unit_id_b = await _make_deal_at_negotiation(db)
    await create_booking(db, deal_id=deal_id_a, lead_id=lead_id_a, unit_id=unit_id_a, payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[])
    await create_booking(db, deal_id=deal_id_b, lead_id=lead_id_b, unit_id=unit_id_b, payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[])

    only_a = await list_bookings(db, lead_id=lead_id_a)
    assert len(only_a) == 1
    assert only_a[0].lead_id == lead_id_a


async def test_booking_only_marks_the_booked_unit_not_the_whole_shortlist(db):
    """Regression: the Deal's units_of_interest is the matching shortlist; booking one
    unit must not take the other shortlisted units off the market."""
    from bson import ObjectId

    lead_id, deal_id, unit_id = await _make_deal_at_negotiation(db)
    project = await db.property_projects.find_one({})
    other = await create_unit(
        db, PropertyUnitCreate(project_id=str(project["_id"]), unit_number="B-202", carpet_area=900,
                               configuration=Configuration.THREE_BHK, base_price=9500000),
    )
    await db.deals.update_one({"_id": ObjectId(deal_id)}, {"$set": {"units_of_interest": [unit_id, other.id]}})

    await create_booking(
        db, deal_id=deal_id, lead_id=lead_id, unit_id=unit_id,
        payment_plan_type=PaymentPlanType.DOWN_PAYMENT, booking_amount_paid=500000, installments=[],
    )

    assert (await db.property_units.find_one({"unit_number": "A-101"}))["availability_status"] == "Booked"
    assert (await db.property_units.find_one({"unit_number": "B-202"}))["availability_status"] == "Available"
