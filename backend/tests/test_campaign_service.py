"""Campaign Service tests — SRS FR-CAM-001/002/003/006."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import campaign_exists, create_campaign, get_campaign_performance, list_campaigns


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def test_create_parent_campaign(db):
    result = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    assert result.type == CampaignType.PARENT
    assert result.parent_id is None


async def test_create_child_campaign_under_valid_parent(db):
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
        ),
    )
    assert child.type == CampaignType.CHILD
    assert child.parent_id == parent.id


async def test_create_child_campaign_without_parent_id_rejected_at_schema_level():
    """FR-CAM-002: parent_id is required for a Child Campaign."""
    with pytest.raises(ValueError):
        CampaignCreate(type=CampaignType.CHILD, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))


async def test_create_child_campaign_with_nonexistent_parent_rejected(db):
    with pytest.raises(ValueError):
        await create_campaign(
            db,
            CampaignCreate(
                type=CampaignType.CHILD,
                parent_id="000000000000000000000000",
                name="Instagram Ads",
                source_type=SourceType.DIGITAL,
                start_date=date(2026, 1, 1),
            ),
        )


async def test_campaign_exists_true_for_real_campaign(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    assert await campaign_exists(db, parent.id) is True


async def test_campaign_exists_false_for_unknown_id(db):
    assert await campaign_exists(db, "000000000000000000000000") is False


async def test_campaign_exists_false_for_malformed_id(db):
    assert await campaign_exists(db, "not-a-valid-object-id") is False


async def test_list_campaigns_filters_by_type_and_parent(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Facebook Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )

    children = await list_campaigns(db, campaign_type="child", parent_id=parent.id)
    parents = await list_campaigns(db, campaign_type="parent")

    assert len(children) == 2
    assert len(parents) == 1


async def test_campaign_performance_with_no_leads(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=10000),
    )

    perf = await get_campaign_performance(db, child.id)

    assert perf.leads_generated == 0
    assert perf.qualification_rate is None
    assert perf.cost_per_lead is None
