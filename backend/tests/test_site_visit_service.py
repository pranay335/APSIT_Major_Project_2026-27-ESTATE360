"""Site Visit Service — Database_Design_V1.md §4.6, FR-VIS-001..005.
Against an in-memory Mongo double, per Testing_Strategy_V1.md §4.
"""
from datetime import date, datetime, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.service import InvalidDealStageTransitionError, get_deal, get_or_create_deal
from app.services.knowledge.schemas import Configuration, PropertyProjectCreate, PropertyUnitCreate
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import LeadCreate, LeadStage
from app.services.lead.service import LeadNotFoundError, create_lead
from app.services.site_visit.schemas import VisitFeedback
from app.services.site_visit.service import (
    MismatchedDealLeadError,
    SiteVisitBlockedByGovernanceError,
    SiteVisitNotFoundError,
    book_site_visit,
    get_site_visit,
    list_site_visits,
    log_feedback,
    mark_attendance,
    reschedule_site_visit,
)


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)
OUTSIDE_HOURS = datetime(2026, 9, 3, 23, 0, tzinfo=timezone.utc)


_phone_counter = 0


async def _make_qualified_deal(db):
    """Each call must produce a genuinely distinct Lead — a repeated phone
    number would dedupe onto the SAME Lead (FR-LEAD-002, working as
    designed) instead of creating a second one."""
    global _phone_counter
    _phone_counter += 1
    phone = f"98765432{_phone_counter:02d}"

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
    return lead.id, deal.id


async def test_booking_within_office_hours_succeeds_and_advances_deal(db):
    lead_id, deal_id = await _make_qualified_deal(db)

    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)

    assert visit.attended is None
    deal = await get_deal(db, deal_id)
    assert deal.stage == LeadStage.SITE_VISIT_SCHEDULED


async def test_booking_outside_office_hours_is_blocked_and_deal_stage_unchanged(db):
    lead_id, deal_id = await _make_qualified_deal(db)

    with pytest.raises(SiteVisitBlockedByGovernanceError):
        await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=OUTSIDE_HOURS)

    deal = await get_deal(db, deal_id)
    assert deal.stage == LeadStage.QUALIFIED  # unchanged


async def test_booking_raises_for_unknown_lead(db):
    _, deal_id = await _make_qualified_deal(db)
    with pytest.raises(LeadNotFoundError):
        await book_site_visit(db, lead_id="000000000000000000000000", deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)


async def test_booking_raises_when_deal_does_not_belong_to_lead(db):
    lead_id_a, _ = await _make_qualified_deal(db)
    _, deal_id_b = await _make_qualified_deal(db)

    with pytest.raises(MismatchedDealLeadError):
        await book_site_visit(db, lead_id=lead_id_a, deal_id=deal_id_b, unit_id=None, scheduled_at=WITHIN_HOURS)


async def test_booking_raises_when_deal_not_in_qualified_stage(db):
    """A Deal already SiteVisitScheduled (or beyond) can't be re-booked
    through this path — same forward-only pipeline as everywhere else."""
    lead_id, deal_id = await _make_qualified_deal(db)
    await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)

    with pytest.raises(InvalidDealStageTransitionError):
        await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)


async def test_marking_attended_advances_deal_to_site_visit_done(db):
    lead_id, deal_id = await _make_qualified_deal(db)
    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)

    updated = await mark_attendance(db, visit.id, True)

    assert updated.attended is True
    deal = await get_deal(db, deal_id)
    assert deal.stage == LeadStage.SITE_VISIT_COMPLETED


async def test_marking_not_attended_does_not_advance_deal_or_fabricate_follow_up(db):
    """FR-VIS-005's auto re-scheduling outreach needs a Follow-Up Agent
    and scheduler that don't exist yet — follow_up_action_triggered must
    stay null, not claim an action that never happened."""
    lead_id, deal_id = await _make_qualified_deal(db)
    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)

    updated = await mark_attendance(db, visit.id, False)

    assert updated.attended is False
    assert updated.follow_up_action_triggered is None
    deal = await get_deal(db, deal_id)
    assert deal.stage == LeadStage.SITE_VISIT_SCHEDULED


async def test_log_feedback_persists_fields(db):
    lead_id, deal_id = await _make_qualified_deal(db)
    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)

    updated = await log_feedback(db, visit.id, VisitFeedback(sentiment="positive", interest_level="high", objections_raised=["price"]))

    assert updated.feedback.sentiment == "positive"
    assert updated.feedback.objections_raised == ["price"]


async def test_reschedule_updates_time_and_resets_attendance(db):
    lead_id, deal_id = await _make_qualified_deal(db)
    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)
    await mark_attendance(db, visit.id, False)

    new_time = datetime(2026, 9, 4, 15, 0, tzinfo=timezone.utc)
    updated = await reschedule_site_visit(db, visit.id, new_time)

    # mongomock (like real MongoDB) round-trips datetimes as naive UTC —
    # normalize before comparing, not a service bug.
    assert updated.scheduled_at.replace(tzinfo=timezone.utc) == new_time
    assert updated.attended is None


async def test_reschedule_to_outside_office_hours_is_blocked(db):
    lead_id, deal_id = await _make_qualified_deal(db)
    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=None, scheduled_at=WITHIN_HOURS)

    with pytest.raises(SiteVisitBlockedByGovernanceError):
        await reschedule_site_visit(db, visit.id, OUTSIDE_HOURS)


async def test_get_site_visit_raises_for_unknown_id(db):
    with pytest.raises(SiteVisitNotFoundError):
        await get_site_visit(db, "000000000000000000000000")


async def test_list_site_visits_filters_by_lead_id(db):
    lead_id_a, deal_id_a = await _make_qualified_deal(db)
    lead_id_b, deal_id_b = await _make_qualified_deal(db)
    await book_site_visit(db, lead_id=lead_id_a, deal_id=deal_id_a, unit_id=None, scheduled_at=WITHIN_HOURS)
    await book_site_visit(db, lead_id=lead_id_b, deal_id=deal_id_b, unit_id=None, scheduled_at=WITHIN_HOURS)

    only_a = await list_site_visits(db, lead_id=lead_id_a)
    assert len(only_a) == 1
    assert only_a[0].lead_id == lead_id_a


async def test_booking_seeds_unit_id_when_provided(db):
    lead_id, deal_id = await _make_qualified_deal(db)
    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    unit = await create_unit(db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000))

    visit = await book_site_visit(db, lead_id=lead_id, deal_id=deal_id, unit_id=unit.id, scheduled_at=WITHIN_HOURS)

    assert visit.unit_id == unit.id
