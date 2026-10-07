"""Feature 1 (Target vs Actual) and Feature 4 (Funnel conversions) tests —
safe division, no fabricated targets, deterministic status labels."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType, TargetStatus
from app.services.campaign.service import create_campaign, get_funnel, get_target_progress
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child(db, **overrides):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    defaults = dict(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    defaults.update(overrides)
    return await create_campaign(db, CampaignCreate(**defaults))


async def test_target_progress_not_set_when_no_target_configured(db):
    child = await _make_child(db)  # no expected_leads_target
    progress = await get_target_progress(db, child.id)
    assert progress.leads.status == TargetStatus.NOT_SET
    assert progress.leads.target is None
    assert progress.leads.progress_pct is None


async def test_target_progress_behind_target(db):
    child = await _make_child(db, expected_leads_target=100)
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    progress = await get_target_progress(db, child.id)
    assert progress.leads.actual == 1
    assert progress.leads.target == 100
    assert progress.leads.progress_pct == 1.0
    assert progress.leads.status == TargetStatus.BEHIND_TARGET


async def test_target_progress_on_track(db):
    child = await _make_child(db, expected_leads_target=10)
    for i in range(8):
        await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=child.id, channel="webform"))
    progress = await get_target_progress(db, child.id)
    assert progress.leads.status == TargetStatus.ON_TRACK


async def test_target_progress_achieved_and_capped_at_100_for_display(db):
    child = await _make_child(db, expected_leads_target=2)
    for i in range(5):
        await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=child.id, channel="webform"))
    progress = await get_target_progress(db, child.id)
    assert progress.leads.actual == 5  # actual is never capped
    assert progress.leads.progress_pct == 100  # display bar is capped
    assert progress.leads.status == TargetStatus.TARGET_ACHIEVED


async def test_target_progress_never_calls_leads_only_successful(db):
    """Booking target must independently reflect its own (zero) progress —
    generating leads alone must not make bookings look achieved."""
    child = await _make_child(db, expected_leads_target=5, expected_bookings=5)
    for i in range(5):
        await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=child.id, channel="webform"))
    progress = await get_target_progress(db, child.id)
    assert progress.leads.status == TargetStatus.TARGET_ACHIEVED
    assert progress.bookings.actual == 0
    assert progress.bookings.status == TargetStatus.BEHIND_TARGET


async def test_funnel_shows_dash_not_zero_percent_on_zero_denominator(db):
    child = await _make_child(db)
    funnel = await get_funnel(db, child.id)
    leads_stage, qualified_stage = funnel.stages[0], funnel.stages[1]
    assert leads_stage.count == 0
    assert qualified_stage.conversion_from_previous is None  # not 0%, not fabricated


async def test_funnel_conversion_percentages_computed_correctly(db):
    child = await _make_child(db)
    leads = []
    for i in range(4):
        result = await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=child.id, channel="webform"))
        leads.append(result)

    from bson import ObjectId
    # Mark 2 of 4 as Qualified.
    for lead in leads[:2]:
        await db.leads.update_one({"_id": ObjectId(lead.id)}, {"$set": {"customer_state.stage": "Qualified"}})

    funnel = await get_funnel(db, child.id)
    leads_stage, qualified_stage = funnel.stages[0], funnel.stages[1]
    assert leads_stage.count == 4
    assert qualified_stage.count == 2
    assert qualified_stage.conversion_from_previous == 50.0
    assert qualified_stage.conversion_from_leads == 50.0
