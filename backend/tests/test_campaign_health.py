"""Campaign Health — deterministic, data-driven health status that must
never contradict Targets & Progress (regression: header said "On Track"
while Targets & Progress said "Behind Target")."""
from datetime import date, timedelta

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignHealthStatus, CampaignType, SourceType
from app.services.campaign.service import create_campaign, get_campaign_health
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_child(db, **overrides):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    defaults = dict(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    defaults.update(overrides)
    return await create_campaign(db, CampaignCreate(**defaults))


async def test_health_is_no_target_set_when_nothing_configured(db):
    child = await _make_child(db)  # no expected_* targets at all
    health = await get_campaign_health(db, child.id)
    assert health.status == CampaignHealthStatus.NO_TARGET_SET


async def test_health_is_on_track_when_all_set_targets_are_on_track_or_achieved(db):
    child = await _make_child(db, expected_leads_target=10)
    for i in range(8):
        await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=child.id, channel="webform"))
    health = await get_campaign_health(db, child.id)
    assert health.status == CampaignHealthStatus.ON_TRACK


async def test_health_is_behind_target_never_on_track_when_targets_report_behind(db):
    """Regression: the header must never show 'On Track' while any set
    target is behind — this was the exact contradiction being fixed."""
    child = await _make_child(db, expected_leads_target=100)
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    health = await get_campaign_health(db, child.id)
    assert health.status != CampaignHealthStatus.ON_TRACK
    assert health.status in (CampaignHealthStatus.BEHIND_TARGET, CampaignHealthStatus.AT_RISK)


async def test_health_is_at_risk_when_far_into_window_and_behind(db):
    today = date.today()
    child = await _make_child(
        db,
        expected_leads_target=100,
        start_date=today - timedelta(days=90),
        end_date=today - timedelta(days=1),  # 100% elapsed
    )
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    health = await get_campaign_health(db, child.id)
    assert health.status == CampaignHealthStatus.AT_RISK
    assert health.time_elapsed_pct == 100.0


async def test_health_is_ahead_of_target_when_leads_exceed_target(db):
    child = await _make_child(db, expected_leads_target=2)
    for i in range(5):
        await create_lead(db, LeadCreate(name=f"L{i}", phone=f"911111100{i}", campaign_id=child.id, channel="webform"))
    health = await get_campaign_health(db, child.id)
    assert health.status == CampaignHealthStatus.AHEAD_OF_TARGET
