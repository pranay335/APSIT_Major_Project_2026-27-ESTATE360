"""Channel comparison rollup (spec §15) and UTM->Campaign mapping (spec §10)."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from bson import ObjectId

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import create_campaign, get_channel_performance, map_utm, update_campaign
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def test_channel_performance_aggregates_each_child_separately(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=1000),
    )
    google = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Google Search", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=2000),
    )
    await update_campaign(db, instagram.id, CampaignUpdate(actual_spend=1000))

    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=instagram.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=instagram.id, channel="webform"))
    await create_lead(db, LeadCreate(name="C", phone="9333333333", campaign_id=google.id, channel="webform"))

    rows = await get_channel_performance(db, parent.id)
    by_name = {r.name: r for r in rows}

    assert by_name["Instagram Ads"].performance.leads_generated == 2
    assert by_name["Google Search"].performance.leads_generated == 1
    assert by_name["Instagram Ads"].performance.cost_per_lead == 500  # actual_spend 1000 / 2 leads
    assert by_name["Google Search"].performance.cost_per_lead is None  # no actual_spend set


async def test_parent_performance_sums_children(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=1000),
    )
    google = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Google Search", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=2000),
    )
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=instagram.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=google.id, channel="webform"))

    from app.services.campaign.service import get_campaign_performance
    perf = await get_campaign_performance(db, parent.id)

    assert perf.leads_generated == 2
    assert perf.budget == 3000


async def test_channel_performance_tolerates_legacy_child_missing_status_field(db):
    """Regression test — a Child Campaign doc in the real database was
    missing the `status` field entirely (predates it being always set, or
    a partial/manual insert), which crashed GET /campaigns/{parent}/channels
    with a raw KeyError. get_channel_performance must degrade the same way
    to_out() already does for a missing status: default to Draft rather
    than raising."""
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    await db.campaigns.update_one({"_id": ObjectId(child.id)}, {"$unset": {"status": ""}})

    rows = await get_channel_performance(db, parent.id)

    assert len(rows) == 1
    assert rows[0].status == CampaignStatus.DRAFT


async def test_utm_mapping_matches_configured_child_campaign(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads",
            source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1),
            utm_source="instagram", utm_campaign="thane_2bhk_sep",
        ),
    )

    result = await map_utm(db, utm_campaign="thane_2bhk_sep", utm_source="instagram")

    assert result.matched is True
    assert result.campaign_id == child.id


async def test_utm_mapping_unmapped_when_no_match_does_not_fabricate(db):
    result = await map_utm(db, utm_campaign="nonexistent_campaign", utm_source="instagram")

    assert result.matched is False
    assert result.campaign_id is None


async def test_utm_mapping_without_utm_campaign_reports_unmapped(db):
    result = await map_utm(db, utm_campaign=None, utm_source="instagram")

    assert result.matched is False
