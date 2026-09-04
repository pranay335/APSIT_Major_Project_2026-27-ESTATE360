"""Feature 7 (re-approval on critical-field edit) and Feature 3 (no double
counting when a Parent rolls up Child Campaign leads)."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import (
    approve_campaign,
    create_campaign,
    get_campaign,
    get_campaign_performance,
    submit_for_approval,
    transition_status,
    update_campaign,
)
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_and_approve_child(db, **overrides):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    defaults = dict(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=1000)
    defaults.update(overrides)
    child = await create_campaign(db, CampaignCreate(**defaults))
    await submit_for_approval(db, child.id, actor="Rahul")
    await approve_campaign(db, child.id, actor="Manager", comment="ok")
    return parent, child


async def test_editing_budget_after_approval_reverts_to_draft(db):
    parent, child = await _make_and_approve_child(db)
    await update_campaign(db, child.id, CampaignUpdate(budget=2000))
    doc = await get_campaign(db, child.id)
    assert doc["status"] == CampaignStatus.DRAFT.value
    assert doc["approved_by"] is None
    assert doc["approved_at"] is None


async def test_editing_non_critical_field_after_approval_does_not_revert(db):
    parent, child = await _make_and_approve_child(db)
    await update_campaign(db, child.id, CampaignUpdate(description="Updated copy"))
    doc = await get_campaign(db, child.id)
    assert doc["status"] == CampaignStatus.APPROVED.value
    assert doc["approved_by"] is not None


async def test_editing_before_approval_does_not_need_reapproval_logic(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=1000),
    )
    await update_campaign(db, child.id, CampaignUpdate(budget=2000))
    doc = await get_campaign(db, child.id)
    assert doc["status"] == CampaignStatus.DRAFT.value  # unchanged, was already Draft


async def test_active_campaign_editing_budget_reverts_and_must_reapprove_before_reactivating(db):
    parent, child = await _make_and_approve_child(db)
    await transition_status(db, child.id, CampaignStatus.ACTIVE)
    await update_campaign(db, child.id, CampaignUpdate(budget=5000))

    doc = await get_campaign(db, child.id)
    assert doc["status"] == CampaignStatus.DRAFT.value

    from app.services.campaign.service import InvalidStatusTransitionError
    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, child.id, CampaignStatus.ACTIVE)


async def test_parent_rollup_does_not_double_count_leads_across_children(db):
    """Each Lead has exactly one campaign_id (a specific Child), so summing
    disjoint child id sets can never double-count — verified explicitly."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    google = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Google Search", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )

    for i in range(3):
        await create_lead(db, LeadCreate(name=f"IG{i}", phone=f"911111100{i}", campaign_id=instagram.id, channel="webform"))
    for i in range(2):
        await create_lead(db, LeadCreate(name=f"G{i}", phone=f"922222200{i}", campaign_id=google.id, channel="webform"))

    parent_perf = await get_campaign_performance(db, parent.id)
    instagram_perf = await get_campaign_performance(db, instagram.id)
    google_perf = await get_campaign_performance(db, google.id)

    assert instagram_perf.leads_generated == 3
    assert google_perf.leads_generated == 2
    assert parent_perf.leads_generated == 5  # sum of disjoint children, not more
