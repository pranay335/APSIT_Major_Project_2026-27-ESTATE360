"""Actual spend can never be negative, recorded without a budget, or exceed
the allocated budget — including by lowering the budget under what has
already been spent."""
from datetime import date

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import SpendExceedsBudgetError, create_campaign, update_campaign


@pytest.fixture
def db():
    return AsyncMongoMockClient()["estate360_test"]


async def _child(db, budget=10000):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="P", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    )
    return await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent.id, name="C", source_type=SourceType.DIGITAL,
            start_date=date(2026, 1, 1), budget=budget,
        ),
    )


async def test_spend_within_budget_is_saved(db):
    child = await _child(db)
    doc = await update_campaign(db, child.id, CampaignUpdate(actual_spend=4000))
    assert doc["actual_spend"] == 4000


async def test_spend_equal_to_budget_is_allowed(db):
    child = await _child(db)
    doc = await update_campaign(db, child.id, CampaignUpdate(actual_spend=10000))
    assert doc["actual_spend"] == 10000


async def test_spend_above_budget_is_rejected(db):
    child = await _child(db)
    with pytest.raises(SpendExceedsBudgetError):
        await update_campaign(db, child.id, CampaignUpdate(actual_spend=10001))


async def test_rejected_spend_is_not_saved(db):
    child = await _child(db)
    await update_campaign(db, child.id, CampaignUpdate(actual_spend=3000))
    with pytest.raises(SpendExceedsBudgetError):
        await update_campaign(db, child.id, CampaignUpdate(actual_spend=99999))
    stored = await db.campaigns.find_one({"_id": ObjectId(child.id)})
    assert stored["actual_spend"] == 3000


async def test_negative_spend_is_rejected(db):
    child = await _child(db)
    # Rejected at the schema layer, before the service is ever reached.
    with pytest.raises(ValueError, match="must not be negative"):
        CampaignUpdate(actual_spend=-1)


async def test_zero_spend_is_allowed(db):
    child = await _child(db)
    doc = await update_campaign(db, child.id, CampaignUpdate(actual_spend=0))
    assert doc["actual_spend"] == 0


async def test_spend_without_any_budget_is_rejected(db):
    child = await _child(db, budget=None)
    with pytest.raises(SpendExceedsBudgetError):
        await update_campaign(db, child.id, CampaignUpdate(actual_spend=500))


async def test_lowering_budget_below_recorded_spend_is_rejected(db):
    child = await _child(db)
    await update_campaign(db, child.id, CampaignUpdate(actual_spend=6000))
    with pytest.raises(SpendExceedsBudgetError):
        await update_campaign(db, child.id, CampaignUpdate(budget=5000))


async def test_lowering_budget_to_or_above_spend_is_allowed(db):
    child = await _child(db)
    await update_campaign(db, child.id, CampaignUpdate(actual_spend=6000))
    doc = await update_campaign(db, child.id, CampaignUpdate(budget=6000))
    assert doc["budget"] == 6000


async def test_budget_and_spend_can_be_raised_together(db):
    child = await _child(db, budget=1000)
    doc = await update_campaign(db, child.id, CampaignUpdate(budget=20000, actual_spend=15000))
    assert doc["budget"] == 20000 and doc["actual_spend"] == 15000


async def test_recording_spend_does_not_reset_an_approved_campaign(db):
    """Spend is operational data, not a critical field — it must not revert
    an Approved/Active campaign to Draft the way a budget change does."""
    child = await _child(db)
    await db.campaigns.update_one({"_id": ObjectId(child.id)}, {"$set": {"status": CampaignStatus.ACTIVE.value}})
    doc = await update_campaign(db, child.id, CampaignUpdate(actual_spend=2500))
    assert doc["status"] == CampaignStatus.ACTIVE.value
