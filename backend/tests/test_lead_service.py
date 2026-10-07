"""Integration-style test for the Lead Service against an in-memory Mongo
double (mongomock-motor) — verifies FR-LEAD-001/002/003 end-to-end without
requiring a real MongoDB instance, per Testing_Strategy_V1.md §4 pattern
(external/infra dependencies mocked for fast, deterministic tests)."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import InvalidCampaignError, create_lead, list_leads


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child_campaign(db, name="Instagram Ads") -> str:
    """FR-CAM-003: a Lead's campaign_id must reference a real Child
    Campaign, so every Lead test needs one to exist first."""
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD,
            parent_id=parent.id,
            name=name,
            source_type=SourceType.DIGITAL,
            start_date=date(2026, 1, 1),
        ),
    )
    return child.id


async def test_create_lead_creates_new_lead_and_pre_lead(db):
    campaign_id = await _make_child_campaign(db)
    payload = LeadCreate(
        name="Ravi Sharma",
        phone="9876543210",
        email="ravi@example.com",
        campaign_id=campaign_id,
        channel="webform",
        raw_inquiry="Looking for a 2BHK under 80L in Andheri",
    )

    result = await create_lead(db, payload)

    assert result.deduplicated is False
    assert result.phone == "+919876543210"
    assert result.customer_state.stage.value == "New"

    lead_count = await db.leads.count_documents({})
    pre_lead_count = await db.pre_leads.count_documents({})
    assert lead_count == 1
    assert pre_lead_count == 1


async def test_create_lead_rejects_unknown_campaign_id():
    """FR-CAM-003: creation must fail validation if the campaign reference
    does not resolve to a real campaign."""
    client = AsyncMongoMockClient()
    db = client["estate360_test_no_campaign"]
    payload = LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id="does-not-exist", channel="webform")

    with pytest.raises(InvalidCampaignError):
        await create_lead(db, payload)


async def test_create_lead_dedupes_on_repeat_contact_same_phone(db):
    # VD's own worked example: Ravi contacts via Instagram, then again via
    # 99acres — same Lead, two Pre-Leads, two different Child Campaigns.
    instagram_campaign = await _make_child_campaign(db, name="Instagram Ads")
    portal_campaign = await _make_child_campaign(db, name="99acres")

    first = LeadCreate(
        name="Ravi Sharma",
        phone="9876543210",
        campaign_id=instagram_campaign,
        channel="webform",
    )
    await create_lead(db, first)

    second = LeadCreate(
        name="Ravi Sharma",
        phone="+91 98765 43210",
        campaign_id=portal_campaign,
        channel="portal",
    )
    result = await create_lead(db, second)

    assert result.deduplicated is True

    lead_count = await db.leads.count_documents({})
    pre_lead_count = await db.pre_leads.count_documents({})
    assert lead_count == 1, "must not create a duplicate Lead (FR-LEAD-001)"
    assert pre_lead_count == 2, "must create a second Pre-Lead touchpoint (FR-LEAD-003)"


async def test_list_leads_returns_all_created_leads(db):
    campaign_id = await _make_child_campaign(db)
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=campaign_id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=campaign_id, channel="webform"))

    docs = await list_leads(db)

    assert {d["name"] for d in docs} == {"A", "B"}


async def test_list_leads_filters_by_stage(db):
    campaign_id = await _make_child_campaign(db)
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=campaign_id, channel="webform"))

    matching = await list_leads(db, stage="New")
    non_matching = await list_leads(db, stage="Booked")

    assert len(matching) == 1
    assert len(non_matching) == 0


async def test_list_leads_filters_by_child_campaign_id(db):
    instagram = await _make_child_campaign(db, name="Instagram Ads")
    google = await _make_child_campaign(db, name="Google Search")
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=google, channel="webform"))

    docs = await list_leads(db, campaign_id=instagram)

    assert len(docs) == 1
    assert docs[0]["name"] == "A"


async def test_list_leads_filters_by_parent_campaign_id_resolves_to_children(db):
    """Regression test: Campaign Detail's "View All Leads" link for a
    Parent Campaign passes the PARENT's id as campaign_id — a Lead's
    campaign_id is always a Child's id (a Parent has no Leads of its own),
    so this must resolve to the Parent's children, the same way every
    other Parent rollup query does. Previously this filtered on the raw
    parent id and always returned zero leads."""
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    facebook = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Facebook Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    other_parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Property Portals", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1)),
    )
    ninety9acres = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=other_parent.id, name="99acres", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1)),
    )

    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=instagram.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=facebook.id, channel="webform"))
    await create_lead(db, LeadCreate(name="C", phone="9333333333", campaign_id=ninety9acres.id, channel="portal"))

    docs = await list_leads(db, campaign_id=parent.id)

    assert {d["name"] for d in docs} == {"A", "B"}  # not C, which belongs to a different Parent
