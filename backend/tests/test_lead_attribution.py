"""First-touch / latest-touch attribution (spec §9) and UTM-on-Pre-Lead
(spec §10): original_campaign_id must never change; latest_campaign_id
tracks the most recent touchpoint's campaign."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead, list_pre_leads


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child_campaign(db, name="Instagram Ads") -> str:
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name=name, source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    return child.id


async def test_new_lead_has_matching_original_and_latest_campaign(db):
    instagram = await _make_child_campaign(db, "Instagram Ads")
    lead = await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))

    assert lead.original_campaign_id == instagram
    assert lead.latest_campaign_id == instagram


async def test_second_touchpoint_updates_latest_but_not_original(db):
    instagram = await _make_child_campaign(db, "Instagram Ads")
    portal = await _make_child_campaign(db, "99acres")

    first = await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    second = await create_lead(db, LeadCreate(name="Rahul", phone="+91 98765 43210", campaign_id=portal, channel="portal"))

    assert second.deduplicated is True
    assert second.id == first.id
    assert second.original_campaign_id == instagram, "first-touch must never be overwritten"
    assert second.latest_campaign_id == portal, "latest-touch reflects the newest campaign"


async def test_third_touchpoint_continues_to_preserve_original(db):
    instagram = await _make_child_campaign(db, "Instagram Ads")
    portal = await _make_child_campaign(db, "99acres")
    referral = await _make_child_campaign(db, "Customer Referral")

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))
    third = await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=referral, channel="cp_referral"))

    assert third.original_campaign_id == instagram
    assert third.latest_campaign_id == referral


async def test_utm_params_persisted_on_pre_lead(db):
    instagram = await _make_child_campaign(db, "Instagram Ads")
    lead = await create_lead(db, LeadCreate(
        name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform",
        utm_source="instagram", utm_medium="paid_social", utm_campaign="thane_2bhk_sep", utm_content="video_ad_01",
    ))

    pre_leads = await list_pre_leads(db, lead.id)

    assert pre_leads[0]["utm_source"] == "instagram"
    assert pre_leads[0]["utm_campaign"] == "thane_2bhk_sep"


async def test_dedup_still_produces_one_lead_two_pre_leads_with_attribution(db):
    """Deduplication (spec §8) must keep working exactly as before while
    attribution is layered on top: same customer, two sources -> 1 Lead,
    2 Pre-Leads, not two Leads."""
    instagram = await _make_child_campaign(db, "Instagram Ads")
    portal = await _make_child_campaign(db, "99acres")

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    lead2 = await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))

    pre_leads = await list_pre_leads(db, lead2.id)
    assert len(pre_leads) == 2
