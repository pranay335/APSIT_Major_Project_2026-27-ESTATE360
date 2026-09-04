"""Dynamic Campaign Attribution — spec §17: every Pre-Lead retains its OWN
touchpoint attribution (portal/offline/referral, not just UTM), multiple
Pre-Leads for one Lead preserve independent attribution, and first/latest
touch semantics are unaffected by the new fields."""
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


async def _make_child(db, name, source_type, parent_source_type=None) -> str:
    parent = await create_campaign(
        db, CampaignCreate(
            type=CampaignType.PARENT, name=f"{name} Parent",
            source_type=parent_source_type or source_type, start_date=date(2026, 1, 1),
        ),
    )
    child = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name=name, source_type=source_type, start_date=date(2026, 1, 1)),
    )
    return child.id


async def test_lead_created_with_portal_attribution_persists_on_pre_lead(db):
    portal = await _make_child(db, "99acres", SourceType.PORTAL)
    lead = await create_lead(db, LeadCreate(
        name="Rahul", phone="9876543210", campaign_id=portal, channel="portal",
        portal_listing_id="99A-THN-23891", portal_campaign_id="CAMP-01",
    ))
    pre_leads = await list_pre_leads(db, lead.id)
    assert pre_leads[0]["portal_listing_id"] == "99A-THN-23891"
    assert pre_leads[0]["utm_source"] is None  # not fabricated for a non-digital touchpoint


async def test_lead_created_with_offline_attribution_persists(db):
    offline = await _make_child(db, "Hoarding THN-W-01", SourceType.OFFLINE)
    lead = await create_lead(db, LeadCreate(
        name="Priya", phone="9111111111", campaign_id=offline, channel="walkin",
        offline_location="Thane West", hoarding_code="THN-W-01",
    ))
    pre_leads = await list_pre_leads(db, lead.id)
    assert pre_leads[0]["offline_location"] == "Thane West"
    assert pre_leads[0]["hoarding_code"] == "THN-W-01"


async def test_lead_created_with_referral_attribution_persists(db):
    referral = await _make_child(db, "Customer Referral", SourceType.REFERRAL)
    lead = await create_lead(db, LeadCreate(
        name="Arjun", phone="9222222222", campaign_id=referral, channel="cp_referral",
        referrer_id="lead-abc123", referral_type="customer_referral", referral_code="REF-9001",
    ))
    pre_leads = await list_pre_leads(db, lead.id)
    assert pre_leads[0]["referrer_id"] == "lead-abc123"
    assert pre_leads[0]["referral_type"] == "customer_referral"


async def test_multiple_pre_leads_preserve_independent_attribution(db):
    """Spec §17's worked example: Instagram (UTM) -> 99acres (portal) ->
    Customer Referral — each Pre-Lead keeps its OWN attribution metadata,
    remaining ONE Lead with THREE distinct touchpoints."""
    instagram = await _make_child(db, "Instagram Ads", SourceType.DIGITAL)
    portal = await _make_child(db, "99acres", SourceType.PORTAL)
    referral = await _make_child(db, "Customer Referral", SourceType.REFERRAL)

    lead1 = await create_lead(db, LeadCreate(
        name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform",
        utm_source="instagram", utm_campaign="thane_2bhk",
    ))
    await create_lead(db, LeadCreate(
        name="Rahul", phone="9876543210", campaign_id=portal, channel="portal",
        portal_listing_id="99A-23891",
    ))
    await create_lead(db, LeadCreate(
        name="Rahul", phone="9876543210", campaign_id=referral, channel="cp_referral",
        referral_type="customer_referral",
    ))

    pre_leads = await list_pre_leads(db, lead1.id)
    assert len(pre_leads) == 3  # one Lead, three touchpoints — never three Leads

    by_campaign = {pl["campaign_id"]: pl for pl in pre_leads}
    assert by_campaign[instagram]["utm_source"] == "instagram"
    assert by_campaign[instagram]["portal_listing_id"] is None
    assert by_campaign[portal]["portal_listing_id"] == "99A-23891"
    assert by_campaign[portal]["utm_source"] is None
    assert by_campaign[referral]["referral_type"] == "customer_referral"


async def test_first_touch_immutable_across_attribution_types(db):
    """Switching acquisition TYPE (digital -> portal) on the second
    touchpoint must not rewrite first-touch, same as before this feature."""
    instagram = await _make_child(db, "Instagram Ads", SourceType.DIGITAL)
    portal = await _make_child(db, "99acres", SourceType.PORTAL)

    first = await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    second = await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))

    assert second.original_campaign_id == instagram
    assert second.latest_campaign_id == portal
    assert second.id == first.id
