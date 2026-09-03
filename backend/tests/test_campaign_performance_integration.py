"""Cross-service test: Campaign performance aggregation reflects real Lead
data — FR-CAM-006. Kept separate from test_campaign_service.py since it
depends on the Lead service too, not just Campaign in isolation."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign, get_campaign_performance
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["nexus_test"]


async def test_campaign_performance_counts_leads_and_computes_cost_per_lead(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD,
            parent_id=parent.id,
            name="Instagram Ads",
            source_type=SourceType.DIGITAL,
            start_date=date(2026, 1, 1),
            budget=1000,
        ),
    )

    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id=child.id, channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id=child.id, channel="webform"))

    perf = await get_campaign_performance(db, child.id)

    assert perf.leads_generated == 2
    assert perf.cost_per_lead == 500  # budget 1000 / 2 leads
    assert perf.qualification_rate == 0  # both leads still stage=New
