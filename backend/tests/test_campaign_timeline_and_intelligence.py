"""Feature 7/8 (timeline) and Feature 10 (deterministic intelligence) —
no fabricated activity entries, no LLM claims, insights only from real data."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, SourceType
from app.services.campaign.service import (
    approve_campaign,
    create_campaign,
    get_campaign_intelligence,
    get_campaign_timeline,
    submit_for_approval,
    transition_status,
)
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def test_timeline_shows_only_real_events_for_a_fresh_draft(db):
    campaign = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    timeline = await get_campaign_timeline(db, campaign.id)
    assert len(timeline.events) == 1
    assert timeline.events[0].event == "Created"
    assert timeline.events[0].status_after == CampaignStatus.DRAFT


async def test_timeline_grows_as_campaign_progresses(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    # A child can only enter approval once its parent has been approved.
    await submit_for_approval(db, parent.id, actor="Rahul")
    await approve_campaign(db, parent.id, actor="Manager", comment="ok")
    await submit_for_approval(db, child.id, actor="Rahul")
    await approve_campaign(db, child.id, actor="Manager", comment="ok")
    await transition_status(db, child.id, CampaignStatus.ACTIVE)

    timeline = await get_campaign_timeline(db, child.id)
    event_names = [e.event for e in timeline.events]

    assert "Created" in event_names
    assert "Submitted for Approval" in event_names
    assert "Approved" in event_names
    assert "Active" in event_names
    # Chronological order.
    assert timeline.events == sorted(timeline.events, key=lambda e: e.occurred_at or "")


async def test_timeline_events_never_have_fabricated_actor(db):
    campaign = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    timeline = await get_campaign_timeline(db, campaign.id)
    # created_by was never supplied to create_campaign -> must be None, not invented.
    assert timeline.events[0].actor is None


async def test_intelligence_empty_when_no_data_to_compare(db):
    campaign = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    intelligence = await get_campaign_intelligence(db, campaign.id)
    assert intelligence.ai_available is False
    assert intelligence.insights == []


async def test_intelligence_flags_highest_lead_volume_channel(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    google = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Google Search", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    for i in range(5):
        await create_lead(db, LeadCreate(name=f"IG{i}", phone=f"911111100{i}", campaign_id=instagram.id, channel="webform"))
    await create_lead(db, LeadCreate(name="G0", phone="9222222000", campaign_id=google.id, channel="webform"))

    intelligence = await get_campaign_intelligence(db, parent.id)
    codes = [i.code for i in intelligence.insights]
    assert "highest_lead_volume" in codes
    volume_insight = next(i for i in intelligence.insights if i.code == "highest_lead_volume")
    assert "Instagram Ads" in volume_insight.message


async def test_intelligence_never_mentions_revenue_or_roi_when_unavailable(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))

    intelligence = await get_campaign_intelligence(db, parent.id)
    for insight in intelligence.insights:
        assert "revenue" not in insight.message.lower()
        assert "roi" not in insight.message.lower()
