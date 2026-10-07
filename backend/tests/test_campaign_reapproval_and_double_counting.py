"""Feature 7 (re-approval on critical-field edit) and Feature 3 (no double
counting when a Parent rolls up Child Campaign leads)."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, CampaignUpdate, SourceType
from app.services.campaign.service import (
    approve_campaign,
    create_campaign,
    get_acquisition_breakdown,
    get_campaign,
    get_campaign_performance,
    get_leads_for_campaign,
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
    # A child can only enter approval once its parent has been approved.
    await submit_for_approval(db, parent.id, actor="Rahul")
    await approve_campaign(db, parent.id, actor="Manager", comment="ok")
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


async def test_parent_unique_leads_not_inflated_by_overlapping_customer_across_children(db):
    """A single customer with touchpoints on two different Child Campaigns
    is still ONE unique Lead at the Parent level — the Lead's own
    campaign_id (set once, at creation) determines which single child it
    counts under; a later touchpoint elsewhere does not create a second
    Lead nor get double-counted at the Parent."""
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    instagram = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), source="Instagram"),
    )
    magicbricks = await create_campaign(
        db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="MagicBricks", source_type=SourceType.PORTAL, start_date=date(2026, 1, 1), source="MagicBricks"),
    )

    # Same customer (phone) touches Instagram first, then MagicBricks —
    # dedup path fires, no second Lead is created.
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=instagram.id, channel="webform"))
    await create_lead(db, LeadCreate(name="Rahul", phone="9876543210", campaign_id=magicbricks.id, channel="portal"))
    # A genuinely separate customer on the other child.
    await create_lead(db, LeadCreate(name="Priya", phone="9111111111", campaign_id=magicbricks.id, channel="portal"))

    parent_perf = await get_campaign_performance(db, parent.id)
    parent_leads = await get_leads_for_campaign(db, parent.id)
    parent_acquisition = await get_acquisition_breakdown(db, parent.id)

    assert parent_perf.leads_generated == 2  # Rahul once, Priya once — never 3
    assert len(parent_leads) == 2
    assert parent_acquisition.total_leads == 2
    rahul = next(l for l in parent_leads if l.name == "Rahul")
    assert rahul.touchpoint_count == 2
    assert rahul.original_campaign_name == "Instagram Ads"
    assert rahul.latest_campaign_name == "MagicBricks"
