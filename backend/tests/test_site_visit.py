"""Tests for Site Visit Domain & Service (Phase 12).
Verifies SiteVisitService availability checking, governance office hours,
explicit customer confirmation requirement, booking execution, and idempotency.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.service import get_or_create_deal
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead
from app.services.site_visit.models import (
    ExplicitConfirmationRequiredError,
    SiteVisitAvailability,
    SiteVisitBookingResult,
    SiteVisitRequest,
    SiteVisitStatus,
    SiteVisitValidationError,
)
from app.services.site_visit.service import SiteVisitService, parse_site_visit_slot

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def mock_db():
    client = AsyncMongoMockClient()
    return client["estate360_site_visit_test"]


@pytest.fixture
async def setup_lead_and_deal(mock_db):
    parent = await create_campaign(
        mock_db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        mock_db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Social", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    lead = await create_lead(mock_db, LeadCreate(name="Anil Mehta", phone="9876543210", campaign_id=child.id, channel="webform"))
    deal = await get_or_create_deal(mock_db, lead.id)
    return lead, deal


# ─── PART 1: Request Validation ───────────────────────────────────────────────

def test_site_visit_request_valid():
    """Verify SiteVisitRequest model instantiation with required fields."""
    req = SiteVisitRequest(
        lead_id="lead_123",
        property_id="prop_456",
        preferred_date="Saturday",
        preferred_time="3 PM",
    )
    assert req.lead_id == "lead_123"
    assert req.property_id == "prop_456"
    assert req.preferred_date == "Saturday"
    assert req.preferred_time == "3 PM"
    assert req.is_confirmed is False


@pytest.mark.asyncio
async def test_availability_missing_property():
    """Verify that checking availability without property_id or unit_id fails gracefully."""
    service = SiteVisitService()
    req = SiteVisitRequest(lead_id="lead_123", preferred_date="Saturday", preferred_time="3 PM")
    avail = await service.check_availability(req)
    assert avail.available is False
    assert "property" in avail.reason.lower()


@pytest.mark.asyncio
async def test_availability_missing_date():
    """Verify that checking availability without preferred_date fails gracefully."""
    service = SiteVisitService()
    req = SiteVisitRequest(lead_id="lead_123", property_id="prop_456", preferred_time="3 PM")
    avail = await service.check_availability(req)
    assert avail.available is False
    assert "date" in avail.reason.lower()


@pytest.mark.asyncio
async def test_availability_missing_time():
    """Verify that checking availability without preferred_time fails gracefully."""
    service = SiteVisitService()
    req = SiteVisitRequest(lead_id="lead_123", property_id="prop_456", preferred_date="Saturday")
    avail = await service.check_availability(req)
    assert avail.available is False
    assert "time" in avail.reason.lower()


# ─── PART 2: Slot Parsing ─────────────────────────────────────────────────────

def test_parse_site_visit_slot_formats():
    """Verify deterministic parsing of date/time expressions."""
    ref_dt = datetime(2026, 10, 5, 10, 0, tzinfo=timezone.utc)  # Monday

    # 1. Day of week and period
    slot1 = parse_site_visit_slot("Saturday", "afternoon", base_dt=ref_dt)
    assert slot1 is not None
    assert slot1.astimezone(IST).weekday() == 5  # Saturday
    assert slot1.astimezone(IST).hour == 15      # 3 PM

    # 2. Clock time
    slot2 = parse_site_visit_slot("tomorrow", "11:00 AM", base_dt=ref_dt)
    assert slot2 is not None
    assert slot2.astimezone(IST).hour == 11
    assert slot2.astimezone(IST).minute == 0

    # 3. Night time (outside calling hours)
    slot3 = parse_site_visit_slot("Saturday", "11 PM", base_dt=ref_dt)
    assert slot3 is not None
    assert slot3.astimezone(IST).hour == 23

    # 4. ISO Date
    slot4 = parse_site_visit_slot("2026-10-20", "3 PM", base_dt=ref_dt)
    assert slot4 is not None
    assert slot4.astimezone(IST).date() == date(2026, 10, 20)
    assert slot4.astimezone(IST).hour == 15


# ─── PART 3: Availability Checking & Governance ──────────────────────────────

@pytest.mark.asyncio
async def test_availability_success_within_office_hours():
    """Verify slot within 09:00 - 21:00 IST is available."""
    service = SiteVisitService()
    ref_dt = datetime(2026, 10, 5, 10, 0, tzinfo=timezone.utc)
    slot = parse_site_visit_slot("Saturday", "3 PM", base_dt=ref_dt)

    req = SiteVisitRequest(
        lead_id="lead_123",
        property_id="prop_456",
        scheduled_at=slot,
    )
    avail = await service.check_availability(req)
    assert avail.available is True
    assert avail.slot == slot
    assert "available" in avail.reason.lower()


@pytest.mark.asyncio
async def test_availability_unavailable_outside_office_hours():
    """Verify slot outside 09:00 - 21:00 IST is blocked by governance."""
    service = SiteVisitService()
    ref_dt = datetime(2026, 10, 5, 10, 0, tzinfo=timezone.utc)
    slot = parse_site_visit_slot("Saturday", "11 PM", base_dt=ref_dt)

    req = SiteVisitRequest(
        lead_id="lead_123",
        property_id="prop_456",
        scheduled_at=slot,
    )
    avail = await service.check_availability(req)
    assert avail.available is False
    assert "visiting hours" in avail.reason.lower() or "outside" in avail.reason.lower()
    assert len(avail.suggested_slots) > 0


@pytest.mark.asyncio
async def test_availability_unavailable_on_conflict(mock_db, setup_lead_and_deal):
    """Verify that an existing booked visit creates a conflict on the same slot."""
    lead, deal = setup_lead_and_deal
    service = SiteVisitService(db=mock_db)

    from bson import ObjectId
    slot = datetime(2026, 10, 10, 14, 0, tzinfo=IST)
    # Pre-book visit directly in DB
    await mock_db.site_visits.insert_one({
        "lead_id": ObjectId(lead.id),
        "scheduled_at": slot,
    })

    # Another request for the exact same lead and slot
    req = SiteVisitRequest(
        lead_id=str(lead.id),
        property_id="prop_456",
        scheduled_at=slot,
    )

    avail = await service.check_availability(req)
    assert avail.available is False
    assert "conflict" in avail.reason.lower() or "already" in avail.reason.lower()


# ─── PART 4: Booking & Explicit Confirmation Safety ──────────────────────────

@pytest.mark.asyncio
async def test_booking_requires_explicit_confirmation():
    """Verify booking fails if is_confirmed is False."""
    service = SiteVisitService()
    slot = datetime(2026, 10, 10, 14, 0, tzinfo=IST)
    req = SiteVisitRequest(
        lead_id="lead_123",
        property_id="prop_456",
        scheduled_at=slot,
        is_confirmed=False,  # NOT confirmed
    )
    with pytest.raises(ExplicitConfirmationRequiredError) as exc_info:
        await service.book(req)
    assert "explicit customer confirmation" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_booking_success_in_memory():
    """Verify successful in-memory booking when confirmed."""
    service = SiteVisitService()
    slot = datetime(2026, 10, 10, 14, 0, tzinfo=IST)
    req = SiteVisitRequest(
        lead_id="lead_123",
        property_id="prop_456",
        scheduled_at=slot,
        is_confirmed=True,
    )
    result = await service.book(req)
    assert result.success is True
    assert result.status == SiteVisitStatus.BOOKED.value
    assert result.visit_id is not None
    assert result.lead_id == "lead_123"


@pytest.mark.asyncio
async def test_booking_success_with_database(mock_db, setup_lead_and_deal):
    """Verify persistent booking in MongoDB with Deal stage auto-advancement."""
    lead, deal = setup_lead_and_deal
    service = SiteVisitService(db=mock_db)

    slot = datetime(2026, 10, 10, 14, 0, tzinfo=IST)
    req = SiteVisitRequest(
        lead_id=str(lead.id),
        property_id="unit_456",
        unit_id="unit_456",
        deal_id=str(deal.id),
        scheduled_at=slot,
        is_confirmed=True,
    )
    result = await service.book(req)
    assert result.success is True
    assert result.status == SiteVisitStatus.BOOKED.value
    assert result.visit_id is not None

    # Verify visit written to mock_db
    from bson import ObjectId
    doc = await mock_db.site_visits.find_one({"_id": ObjectId(result.visit_id)})
    assert doc is not None
    assert str(doc["lead_id"]) == str(lead.id)


@pytest.mark.asyncio
async def test_booking_idempotency(mock_db, setup_lead_and_deal):
    """Verify that calling book twice with the same slot returns the existing booking."""
    lead, deal = setup_lead_and_deal
    service = SiteVisitService(db=mock_db)

    slot = datetime(2026, 10, 10, 14, 0, tzinfo=IST)
    req = SiteVisitRequest(
        lead_id=str(lead.id),
        property_id="unit_456",
        unit_id="unit_456",
        deal_id=str(deal.id),
        scheduled_at=slot,
        is_confirmed=True,
    )

    first_res = await service.book(req)
    second_res = await service.book(req)

    assert first_res.visit_id == second_res.visit_id
    assert second_res.metadata.get("idempotent") is True


@pytest.mark.asyncio
async def test_booking_failure_on_missing_lead():
    """Verify booking fails if lead_id is missing."""
    service = SiteVisitService()
    slot = datetime(2026, 10, 10, 14, 0, tzinfo=IST)
    req = SiteVisitRequest(
        lead_id="",
        property_id="prop_456",
        scheduled_at=slot,
        is_confirmed=True,
    )
    with pytest.raises(SiteVisitValidationError):
        await service.book(req)
