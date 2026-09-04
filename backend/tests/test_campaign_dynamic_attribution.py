"""Dynamic Campaign Attribution — spec §9/§19: attribution fields must
match the campaign's Source Type. UTM for Digital, portal fields for
Property Portals, offline fields for Offline, referral fields for Referrals.
Existing records/combinations without any attribution must remain valid."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import create_campaign, update_campaign


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _parent(db):
    return await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )


async def test_valid_digital_attribution_accepted(db):
    parent = await _parent(db)
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads",
        source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1),
        utm_source="instagram", utm_medium="paid_social", utm_campaign="thane_2bhk_sep",
    ))
    assert child.utm_source == "instagram"


async def test_valid_portal_attribution_accepted(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Portals", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="99acres",
        source_type=SourceType.PORTAL, start_date=date(2026, 1, 1),
        portal_listing_id="99A-THN-23891", portal_campaign_id="CAMP-001",
    ))
    assert child.portal_listing_id == "99A-THN-23891"


async def test_valid_offline_attribution_accepted(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Offline", source_type=SourceType.OFFLINE, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="Hoarding THN-W-01",
        source_type=SourceType.OFFLINE, start_date=date(2026, 1, 1),
        offline_location="Thane West", hoarding_code="THN-W-01", offline_reference="THANE_2BHK_HOARDING",
    ))
    assert child.hoarding_code == "THN-W-01"


async def test_valid_referral_attribution_accepted(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Referrals", source_type=SourceType.REFERRAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="Customer Referral",
        source_type=SourceType.REFERRAL, start_date=date(2026, 1, 1),
        referral_type="customer_referral", referral_code="REF-001",
    ))
    assert child.referral_type == "customer_referral"


async def test_portal_campaign_with_digital_utm_rejected(db):
    """Spec §9's headline example: Property Portal campaign + Instagram UTM
    attribution must not be silently accepted."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Portals", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1)),
    )
    with pytest.raises(ValueError):
        await create_campaign(db, CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent.id, name="99acres",
            source_type=SourceType.PORTAL, start_date=date(2026, 1, 1),
            utm_source="instagram", utm_medium="paid_social",
        ))


async def test_digital_campaign_with_portal_fields_rejected(db):
    parent = await _parent(db)
    with pytest.raises(ValueError):
        await create_campaign(db, CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads",
            source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1),
            portal_listing_id="99A-123",
        ))


async def test_offline_campaign_with_referral_fields_rejected(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Offline", source_type=SourceType.OFFLINE, start_date=date(2026, 1, 1)),
    )
    with pytest.raises(ValueError):
        await create_campaign(db, CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent.id, name="Hoarding",
            source_type=SourceType.OFFLINE, start_date=date(2026, 1, 1),
            referral_type="customer_referral",
        ))


async def test_campaign_with_no_attribution_fields_at_all_is_valid(db):
    """Every attribution field stays optional — a campaign need not set any."""
    parent = await _parent(db)
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads",
        source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1),
    ))
    assert child.utm_source is None


async def test_update_rejects_mismatched_attribution_against_existing_source_type(db):
    """PATCH must re-validate against the campaign's own (immutable)
    source_type since source_type itself isn't part of CampaignUpdate."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Portals", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="99acres",
        source_type=SourceType.PORTAL, start_date=date(2026, 1, 1),
    ))
    with pytest.raises(ValueError):
        await update_campaign(db, child.id, CampaignUpdate(utm_source="instagram"))


async def test_update_accepts_matching_attribution(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Portals", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=parent.id, name="99acres",
        source_type=SourceType.PORTAL, start_date=date(2026, 1, 1),
    ))
    updated = await update_campaign(db, child.id, CampaignUpdate(portal_listing_id="99A-NEW-001"))
    assert updated["portal_listing_id"] == "99A-NEW-001"
