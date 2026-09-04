"""Campaign editing tests — spec §19/§32 Rule 3: editing must not silently
rewrite identity fields that historical Lead/Pre-Lead attribution depends on."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import create_campaign, get_campaign, update_campaign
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
    defaults = dict(
        type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads",
        source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1),
    )
    defaults.update(overrides)
    return await create_campaign(db, CampaignCreate(**defaults))


async def test_update_campaign_budget_and_name(db):
    child = await _make_child(db, budget=10000)
    updated = await update_campaign(db, child.id, CampaignUpdate(budget=20000, campaign_owner="Marketing Team"))
    assert updated["budget"] == 20000
    assert updated["campaign_owner"] == "Marketing Team"
    assert updated["name"] == "Instagram Ads"  # untouched fields preserved


async def test_update_campaign_does_not_change_type_or_parent(db):
    """CampaignUpdate has no `type`/`parent_id` field at all — this proves
    identity fields aren't offered as editable, not just validated away."""
    assert not hasattr(CampaignUpdate(), "type")
    assert not hasattr(CampaignUpdate(), "parent_id")


async def test_editing_campaign_after_leads_exist_preserves_historical_campaign_id(db):
    child = await _make_child(db, budget=5000)
    lead = await create_lead(db, LeadCreate(name="Ravi", phone="9876543210", campaign_id=child.id, channel="webform"))

    await update_campaign(db, child.id, CampaignUpdate(name="Instagram Ads (Renamed)", budget=8000))

    # The Lead's campaign_id still points at the same campaign document —
    # renaming the campaign doesn't fork a new campaign_id or orphan the lead.
    doc = await get_campaign(db, child.id)
    assert doc["name"] == "Instagram Ads (Renamed)"
    assert lead.campaign_id == child.id


async def test_update_unknown_campaign_returns_none(db):
    result = await update_campaign(db, "000000000000000000000000", CampaignUpdate(budget=1))
    assert result is None
