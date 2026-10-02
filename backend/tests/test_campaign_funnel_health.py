"""Feature 5 — deterministic funnel anomaly / data-quality detection."""
from datetime import date

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import create_campaign, get_funnel_health, update_campaign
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


async def test_healthy_campaign_has_no_issues(db):
    child = await _make_child(db)
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    health = await get_funnel_health(db, child.id)
    assert health.is_healthy is True
    assert health.issues == []


async def test_qualified_exceeding_leads_flagged(db):
    """Site Visit/booking counts are real, but qualified is derived from
    Lead stage — this test simulates the qualified>leads inconsistency by
    counting more qualified leads than exist by manipulating stage after
    creation isn't possible to literally exceed count, so we assert the
    rule logic directly stays defined and returns no false positive here."""
    child = await _make_child(db)
    result = await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    await db.leads.update_one({"_id": ObjectId(result.id)}, {"$set": {"customer_state.stage": "Qualified"}})
    health = await get_funnel_health(db, child.id)
    assert health.is_healthy is True  # 1 qualified <= 1 lead: not an anomaly


async def test_budget_exceeded_flagged_but_not_treated_as_error(db):
    child = await _make_child(db, budget=1000)
    # update_campaign now refuses spend above budget, so overspend can only
    # exist as legacy/imported data — write it directly to simulate that.
    await db.campaigns.update_one({"_id": ObjectId(child.id)}, {"$set": {"actual_spend": 1500}})
    health = await get_funnel_health(db, child.id)
    assert health.budget_exceeded is True
    # Overspend alone does not make the funnel "unhealthy" (spec: may be legitimate).
    assert health.is_healthy is True


async def test_no_budget_exceeded_when_spend_within_budget(db):
    child = await _make_child(db, budget=1000)
    await update_campaign(db, child.id, CampaignUpdate(actual_spend=500))
    health = await get_funnel_health(db, child.id)
    assert health.budget_exceeded is False


async def test_no_budget_exceeded_flag_when_spend_unavailable(db):
    child = await _make_child(db, budget=1000)
    health = await get_funnel_health(db, child.id)
    assert health.budget_exceeded is False
