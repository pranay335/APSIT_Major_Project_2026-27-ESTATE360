"""Feature 11 — cross-channel attribution: first/latest-touch distributions
and multi-touch journeys, built only from Leads with 2+ distinct campaign
touchpoints. Historical (first-touch) attribution must remain immutable."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign, get_cross_channel_attribution
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child(db, name, parent_id) -> str:
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent_id, name=name, source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    return child.id


async def test_single_touchpoint_lead_is_not_a_journey(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))

    attribution = await get_cross_channel_attribution(db, parent.id)

    assert attribution.multi_touch_lead_count == 0
    assert attribution.journeys == []


async def test_two_touchpoints_produce_a_journey(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    portal = await _make_child(db, "99acres", parent.id)

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))

    attribution = await get_cross_channel_attribution(db, parent.id)

    assert attribution.multi_touch_lead_count == 1
    assert len(attribution.journeys) == 1
    journey = attribution.journeys[0]
    assert journey.from_campaign_name == "Instagram Ads"
    assert journey.to_campaign_name == "99acres"


async def test_first_touch_distribution_reflects_original_campaign_only(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    portal = await _make_child(db, "99acres", parent.id)

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    # Second touchpoint on 99acres must NOT move Rahul into 99acres' first-touch bucket.
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))
    await create_lead(db, LeadCreate(name="Priya", phone="9111111111", campaign_id=portal, channel="portal"))

    attribution = await get_cross_channel_attribution(db, parent.id)
    first_touch_by_name = {r.campaign_name: r.lead_count for r in attribution.first_touch_distribution}
    latest_touch_by_name = {r.campaign_name: r.lead_count for r in attribution.latest_touch_distribution}

    assert first_touch_by_name.get("Instagram Ads") == 1  # Rahul stays Instagram first-touch
    assert first_touch_by_name.get("99acres") == 1  # Priya's own first touch
    assert latest_touch_by_name.get("99acres") == 2  # Rahul's latest + Priya's only touch


async def test_journey_endpoints_always_resolve_to_a_real_campaign_name(db):
    """Regression: a journey's from/to name must never fall back to the raw
    ObjectId string — every campaign_id touched by a Pre-Lead must be
    resolved, not just each Lead's original/latest_campaign_id."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    portal = await _make_child(db, "99acres", parent.id)
    referral = await _make_child(db, "Customer Referral", parent.id)

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=referral, channel="cp_referral"))

    # Scope the query to a single Child Campaign (as the Campaign Detail
    # page does) rather than the Parent, mirroring the real UI call.
    attribution = await get_cross_channel_attribution(db, instagram)

    for journey in attribution.journeys:
        assert journey.from_campaign_name != journey.from_campaign_id
        assert journey.to_campaign_name != journey.to_campaign_id


async def test_three_way_journey_uses_endpoints_not_intermediate(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    portal = await _make_child(db, "99acres", parent.id)
    referral = await _make_child(db, "Customer Referral", parent.id)

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=referral, channel="cp_referral"))

    attribution = await get_cross_channel_attribution(db, parent.id)

    assert len(attribution.journeys) == 1
    assert attribution.journeys[0].from_campaign_name == "Instagram Ads"
    assert attribution.journeys[0].to_campaign_name == "Customer Referral"
