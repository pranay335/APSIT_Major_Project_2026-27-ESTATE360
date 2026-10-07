"""Cross-service test: Campaign performance aggregation reflects real Lead
data — FR-CAM-006. Kept separate from test_campaign_service.py since it
depends on the Lead service too, not just Campaign in isolation."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import create_campaign, get_campaign_performance, update_campaign
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def test_campaign_performance_counts_leads_but_cost_per_lead_needs_actual_spend(db):
    """Budget and actual_spend are different concepts (spec Feature 1) —
    CPL must stay unavailable when only budget (a plan) is set, not spend
    (what was actually paid)."""
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD,
            parent_id=parent.id,
            name="Instagram Ads",
            source_type=SourceType.DIGITAL,
            start_date=date(2026, 1, 1),
            budget=1000,
        ),
    )

    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=child.id, channel="webform"))

    perf = await get_campaign_performance(db, child.id)

    assert perf.leads_generated == 2
    assert perf.budget == 1000
    assert perf.actual_spend is None
    assert perf.cost_per_lead is None, "must not silently fall back to budget"
    assert perf.qualification_rate == 0  # both leads still stage=New


async def test_campaign_performance_computes_cost_per_lead_from_actual_spend(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads",
            source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=1000,
        ),
    )
    await update_campaign(db, child.id, CampaignUpdate(actual_spend=800))

    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=child.id, channel="webform"))

    perf = await get_campaign_performance(db, child.id)

    assert perf.actual_spend == 800
    assert perf.cost_per_lead == 400  # actual_spend 800 / 2 leads


async def test_campaign_performance_counts_leads_that_had_a_site_visit(db):
    """Regression: site_visits was hard-coded to 0, so a lead that visited (and went on to
    book) vanished from the Site Visits step of the funnel."""
    from bson import ObjectId

    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    visited = await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=child.id, channel="webform"))
    # two visits for the same lead still count as one visiting lead
    for _ in range(2):
        await db.site_visits.insert_one({"lead_id": ObjectId(visited.id), "status": "completed"})

    assert (await get_campaign_performance(db, child.id)).site_visits == 1
    assert (await get_campaign_performance(db, parent.id)).site_visits == 1
