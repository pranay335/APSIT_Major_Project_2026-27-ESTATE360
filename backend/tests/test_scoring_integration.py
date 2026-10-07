"""Integration coverage for where FR-LEAD-006/007 scoring is actually
wired in: Lead creation, a new touchpoint, a Qualification Agent run, a
Site Visit outcome, and a Deal stage transition. Against an in-memory
Mongo double, per Testing_Strategy_V1.md §4.
"""
from datetime import date, datetime, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.service import run_qualification_agent
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.service import get_deal, get_or_create_deal, update_deal_stage
from app.services.deal.schemas import DealStageUpdate
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadCreate, LeadStage, PreLeadCreate
from app.services.lead.service import add_manual_pre_lead, create_lead, get_lead, update_consent
from app.services.site_visit.schemas import VisitFeedback
from app.services.site_visit.service import book_site_visit, log_feedback, mark_attendance


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)


async def _make_child_campaign(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    return child.id


async def test_new_lead_has_a_real_nonzero_score_not_a_placeholder(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))

    assert lead.lead_score > 0  # New + 1 touchpoint, not a hardcoded 0
    assert lead.win_probability == 5  # STAGE_WIN_PROBABILITY[New]


async def test_a_repeat_touchpoint_recomputes_the_score(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))
    first_score = lead.lead_score

    repeat = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="call"))

    assert repeat.deduplicated is True
    assert repeat.lead_score >= first_score  # more touchpoints, never fewer


async def test_manual_pre_lead_recomputes_the_score(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))

    await add_manual_pre_lead(db, lead.id, PreLeadCreate(channel="walkin", campaign_id=campaign_id))

    updated = await get_lead(db, lead.id)
    assert updated["lead_score"] >= lead.lead_score


async def test_qualification_run_recomputes_win_probability_on_stage_advance(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))
    await update_consent(db, lead.id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))

    await run_qualification_agent(db, lead.id, now=WITHIN_HOURS)  # New -> ContactAttempted

    updated = await get_lead(db, lead.id)
    assert updated["win_probability"] == 8  # STAGE_WIN_PROBABILITY[ContactAttempted]


async def test_site_visit_feedback_adjusts_lead_win_probability(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))
    deal = await get_or_create_deal(db, lead.id)
    visit = await book_site_visit(db, lead_id=lead.id, deal_id=deal.id, unit_id=None, scheduled_at=WITHIN_HOURS)
    await mark_attendance(db, visit.id, True)

    await log_feedback(db, visit.id, VisitFeedback(sentiment="positive", interest_level="high"))

    updated = await get_lead(db, lead.id)
    # SiteVisitCompleted base (45) + high-interest adjustment (+15)
    assert updated["win_probability"] == 60


async def test_deal_win_probability_updates_on_stage_transition(db):
    campaign_id = await _make_child_campaign(db)
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=campaign_id, channel="webform"))
    deal = await get_or_create_deal(db, lead.id)
    assert deal.win_probability == 25  # STAGE_WIN_PROBABILITY[Qualified]

    updated = await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED))
    assert updated.win_probability == 35
