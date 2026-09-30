"""update_preferences() — feeds the Property Matching Agent. Against an
in-memory Mongo double, per Testing_Strategy_V1.md §4.
"""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.knowledge.schemas import Configuration
from app.services.lead.schemas import LeadCreate, PreferencesUpdate
from app.services.lead.service import LeadNotFoundError, create_lead, update_preferences


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_lead(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=child.id, channel="webform"))
    return lead.id


async def test_new_lead_has_no_preferences_by_default(db):
    lead_id = await _make_lead(db)
    updated = await update_preferences(db, lead_id, PreferencesUpdate())
    assert updated.customer_state.budget_max is None
    assert updated.customer_state.configuration_preference is None


async def test_setting_preferences_persists_them(db):
    lead_id = await _make_lead(db)

    updated = await update_preferences(
        db, lead_id,
        PreferencesUpdate(budget_min=6000000, budget_max=8500000, configuration_preference=Configuration.TWO_BHK, location_preference="Thane"),
    )

    assert updated.customer_state.budget_min == 6000000
    assert updated.customer_state.budget_max == 8500000
    assert updated.customer_state.configuration_preference == Configuration.TWO_BHK
    assert updated.customer_state.location_preference == "Thane"


async def test_partial_update_does_not_reset_other_fields(db):
    """PATCH semantics — a field absent from the request must not clobber
    an already-captured preference (exclude_unset)."""
    lead_id = await _make_lead(db)
    await update_preferences(db, lead_id, PreferencesUpdate(budget_max=8500000, configuration_preference=Configuration.TWO_BHK))

    updated = await update_preferences(db, lead_id, PreferencesUpdate(location_preference="Thane"))

    assert updated.customer_state.budget_max == 8500000
    assert updated.customer_state.configuration_preference == Configuration.TWO_BHK
    assert updated.customer_state.location_preference == "Thane"


async def test_update_preferences_raises_for_unknown_lead(db):
    with pytest.raises(LeadNotFoundError):
        await update_preferences(db, "000000000000000000000000", PreferencesUpdate(budget_max=1))
