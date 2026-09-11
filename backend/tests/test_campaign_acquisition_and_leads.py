"""Feature 6 (acquisition breakdown) and Feature 2 (leads generated) —
unique-Lead counting, no double counting, no Pre-Lead-as-Lead confusion."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import (
    create_campaign,
    get_acquisition_breakdown,
    get_campaign_performance,
    get_leads_for_campaign,
)
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead, add_manual_pre_lead
from app.services.lead.schemas import PreLeadCreate


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child(db, name, parent_id, **overrides) -> str:
    defaults = dict(type=CampaignType.CHILD, parent_id=parent_id, name=name, source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    defaults.update(overrides)
    child = await create_campaign(db, CampaignCreate(**defaults))
    return child.id


async def test_acquisition_breakdown_counts_unique_leads_not_pre_leads(db):
    """A lead with 3 Pre-Leads across sources must count once total, split
    across the sources it actually touched — not 3 separate leads."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id, source="Instagram")
    portal = await _make_child(db, "99acres", parent.id, source="99acres")

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))
    await create_lead(db, LeadCreate(name="Priya", phone="9111111111", campaign_id=instagram, channel="webform"))

    breakdown = await get_acquisition_breakdown(db, parent.id)

    assert breakdown.total_leads == 2  # Rahul once, Priya once — never 3
    by_source = {r.source: r.lead_count for r in breakdown.by_source}
    assert by_source["Instagram"] == 2  # both Rahul's first touch and Priya
    assert by_source.get("99acres", 0) == 0  # Rahul's first touch stays Instagram


async def test_acquisition_breakdown_percentages_sum_to_roughly_100(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id, source="Instagram")
    for i in range(4):
        await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=instagram, channel="webform"))

    breakdown = await get_acquisition_breakdown(db, parent.id)
    assert breakdown.by_source[0].pct == 100.0


async def test_leads_for_campaign_returns_unique_leads_with_touchpoint_counts(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    portal = await _make_child(db, "99acres", parent.id)

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=portal, channel="portal"))

    leads = await get_leads_for_campaign(db, parent.id)

    assert len(leads) == 1  # one Lead, not two
    assert leads[0].touchpoint_count == 2
    assert leads[0].original_campaign_name == "Instagram Ads"
    assert leads[0].latest_campaign_name == "99acres"


async def test_leads_for_child_campaign_only_includes_its_own_leads(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id)
    google = await _make_child(db, "Google Search", parent.id)

    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram, channel="webform"))
    await create_lead(db, LeadCreate(name="Priya", phone="9111111111", campaign_id=google, channel="webform"))

    instagram_leads = await get_leads_for_campaign(db, instagram)
    assert len(instagram_leads) == 1
    assert instagram_leads[0].name == "Rahul"


async def test_acquisition_total_matches_performance_and_leads_endpoints(db):
    """Regression test for the 5-vs-7 discrepancy: acquisition, leads, and
    performance must all agree on "how many leads for this campaign" even
    when a manually-logged Pre-Lead points at a DIFFERENT campaign than the
    Lead's own campaign_id — a scenario the old Pre-Lead-driven acquisition
    pipeline miscounted because it derived totals purely from db.pre_leads
    instead of unique Leads."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await _make_child(db, "Instagram Ads", parent.id, source="Instagram")
    portal = await _make_child(db, "99acres", parent.id, source="99acres")

    for i in range(5):
        lead = await create_lead(
            db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=instagram, channel="webform")
        )
        # Manually log 1-2 extra touchpoints against a DIFFERENT campaign for
        # some leads — these are touchpoints, not new leads, and must not
        # inflate any of the three "leads for this campaign" counts.
        if i < 2:
            await add_manual_pre_lead(
                db, lead.id, PreLeadCreate(channel="portal", campaign_id=portal)
            )

    acquisition = await get_acquisition_breakdown(db, instagram)
    leads = await get_leads_for_campaign(db, instagram)
    performance = await get_campaign_performance(db, instagram)

    assert acquisition.total_leads == 5
    assert len(leads) == 5
    assert performance.leads_generated == 5
    # performance.pre_leads is scoped to this campaign_id, same as leads —
    # the 2 manually-logged touchpoints belong to the OTHER campaign
    # (portal) and correctly don't count here.
    assert performance.pre_leads == 5
    assert sum(l.touchpoint_count for l in leads) == 7  # 5 initial + 2 manual, across all of this lead's touchpoints
    assert sum(r.lead_count for r in acquisition.by_source) == 5
