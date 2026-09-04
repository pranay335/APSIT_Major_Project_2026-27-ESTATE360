"""Pre-Lead read/manual-log tests — Database_Design_V1.md §4.3,
API_Specification_V1.md §4 (GET/POST /leads/{leadId}/pre-leads)."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.lead.schemas import Channel, Disposition, LeadCreate, PreLeadCreate
from app.services.lead.service import (
    InvalidCampaignError,
    LeadNotFoundError,
    add_manual_pre_lead,
    create_lead,
    list_pre_leads,
)


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child_campaign(db, name="Instagram Ads") -> str:
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name=name, source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    return child.id


async def test_list_pre_leads_returns_the_initial_touchpoint(db):
    """Every Lead creation writes exactly one initial Pre-Lead — confirm
    it's actually readable back, not just written (the original gap)."""
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(
        db,
        LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform", raw_inquiry="2BHK inquiry"),
    )

    pre_leads = await list_pre_leads(db, lead.id)

    assert len(pre_leads) == 1
    assert pre_leads[0]["disposition"] == "first_contact"
    assert pre_leads[0]["channel"] == "webform"
    assert pre_leads[0]["raw_inquiry"] == "2BHK inquiry"


async def test_list_pre_leads_reflects_repeat_contact_touchpoint(db):
    """VD's worked example: same Lead contacted via a second channel should
    show up as a second Pre-Lead when listed, ordered most-recent-first."""
    instagram = await _make_child_campaign(db, "Instagram Ads")
    portal = await _make_child_campaign(db, "99acres")

    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Ravi Sharma", phone="+91 98765 43210", campaign_id=portal, channel="portal"))

    pre_leads = await list_pre_leads(db, lead.id)

    assert len(pre_leads) == 2
    assert pre_leads[0]["disposition"] == "repeat_contact", "most recent (repeat contact) should be first"
    assert pre_leads[1]["disposition"] == "first_contact"


async def test_add_manual_pre_lead_for_walkin(db):
    """FR: staff can manually log a touchpoint (e.g. a walk-in) against an
    existing Lead via POST /leads/{leadId}/pre-leads."""
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))

    result = await add_manual_pre_lead(
        db,
        lead.id,
        PreLeadCreate(channel=Channel.WALKIN, campaign_id=campaign_id, raw_inquiry="Walked into site office", disposition=Disposition.REENGAGEMENT),
    )

    assert result.lead_id == lead.id
    assert result.channel == Channel.WALKIN

    pre_leads = await list_pre_leads(db, lead.id)
    assert len(pre_leads) == 2


async def test_add_manual_pre_lead_rejects_unknown_lead(db):
    campaign_id = await _make_child_campaign(db)
    with pytest.raises(LeadNotFoundError):
        await add_manual_pre_lead(
            db,
            "000000000000000000000000",
            PreLeadCreate(channel=Channel.WALKIN, campaign_id=campaign_id),
        )


async def test_add_manual_pre_lead_rejects_unknown_campaign(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))

    with pytest.raises(InvalidCampaignError):
        await add_manual_pre_lead(
            db,
            lead.id,
            PreLeadCreate(channel=Channel.WALKIN, campaign_id="does-not-exist"),
        )
