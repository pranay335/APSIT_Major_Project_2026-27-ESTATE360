"""Deal Service — Database_Design_V1.md §4.4, FR-GOV-008 high-value gate.
Against an in-memory Mongo double, per Testing_Strategy_V1.md §4.
"""
from datetime import date

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.schemas import DealStageUpdate, DealValueUpdate
from app.services.deal.service import (
    DealNotFoundError,
    DealStageBlockedByGovernanceError,
    InvalidDealStageTransitionError,
    get_deal,
    get_deal_for_lead,
    get_or_create_deal,
    list_deals,
    update_deal_stage,
    update_deal_value,
)
from app.services.knowledge.schemas import AvailabilityStatus, Configuration, PropertyProjectCreate, PropertyUnitCreate
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import LeadCreate, LeadStage
from app.services.lead.service import create_lead


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_lead(db):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=child.id, channel="webform"))
    return lead.id


async def test_get_or_create_deal_is_idempotent(db):
    lead_id = await _make_lead(db)

    first = await get_or_create_deal(db, lead_id, unit_ids=["unit-1"])
    second = await get_or_create_deal(db, lead_id, unit_ids=["unit-2"])

    assert first.id == second.id
    assert second.units_of_interest == ["unit-1"]  # second call didn't overwrite it
    count = await db.deals.count_documents({})
    assert count == 1


async def test_a_lead_gets_a_fresh_deal_after_the_first_one_is_lost(db):
    """Database_Design_V1.md's relationship diagram models Lead:Deal as
    1-to-many ("Lead 1───* Deal") — a Lost Deal must never be resurrected
    for a re-engaging Lead."""
    lead_id = await _make_lead(db)
    first = await get_or_create_deal(db, lead_id)
    await update_deal_stage(db, first.id, DealStageUpdate(stage=LeadStage.LOST))

    second = await get_or_create_deal(db, lead_id)

    assert second.id != first.id
    assert second.stage == LeadStage.QUALIFIED

    all_deals = await list_deals(db, lead_id=lead_id)
    assert len(all_deals) == 2


async def test_a_lead_gets_a_fresh_deal_after_the_first_one_is_registered(db):
    lead_id = await _make_lead(db)
    first = await get_or_create_deal(db, lead_id)
    for stage in (LeadStage.SITE_VISIT_SCHEDULED, LeadStage.SITE_VISIT_COMPLETED, LeadStage.QUOTATION_SENT, LeadStage.QUOTATION_APPROVED, LeadStage.BOOKED, LeadStage.WON):
        await update_deal_stage(db, first.id, DealStageUpdate(stage=stage))

    second = await get_or_create_deal(db, lead_id)

    assert second.id != first.id


async def test_get_deal_for_lead_prefers_the_open_deal_over_a_closed_one(db):
    lead_id = await _make_lead(db)
    first = await get_or_create_deal(db, lead_id)
    await update_deal_stage(db, first.id, DealStageUpdate(stage=LeadStage.LOST))
    second = await get_or_create_deal(db, lead_id)

    current = await get_deal_for_lead(db, lead_id)
    assert current.id == second.id


async def test_get_or_create_deal_still_reuses_an_open_deal(db):
    lead_id = await _make_lead(db)
    first = await get_or_create_deal(db, lead_id)
    second = await get_or_create_deal(db, lead_id)
    assert first.id == second.id


async def test_new_deal_starts_at_qualified_stage(db):
    lead_id = await _make_lead(db)
    deal = await get_or_create_deal(db, lead_id)
    assert deal.stage == LeadStage.QUALIFIED
    assert deal.deal_value is None


async def test_valid_stage_transition_succeeds(db):
    lead_id = await _make_lead(db)
    deal = await get_or_create_deal(db, lead_id)

    updated = await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED, actor="Agent"))

    assert updated.stage == LeadStage.SITE_VISIT_SCHEDULED


async def test_deal_stage_change_mirrors_onto_the_leads_own_stage(db):
    """Database_Design_V1.md §4.4: "Deal.stage mirrors Lead.customerState.stage
    from Qualified onward" — without this, a Lead's badge on Lead List/
    Detail would freeze at Qualified forever even as its Deal progresses."""
    lead_id = await _make_lead(db)
    deal = await get_or_create_deal(db, lead_id)

    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED))
    lead_doc = await db.leads.find_one({"_id": ObjectId(lead_id)})
    assert lead_doc["customer_state"]["stage"] == LeadStage.SITE_VISIT_SCHEDULED.value

    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_SENT))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_APPROVED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.BOOKED))
    lead_doc = await db.leads.find_one({"_id": ObjectId(lead_id)})
    assert lead_doc["customer_state"]["stage"] == LeadStage.BOOKED.value


async def test_invalid_stage_transition_is_rejected(db):
    """Cannot skip straight from Qualified to Quotation Approved — same
    forward-only pipeline discipline as Campaign status transitions."""
    lead_id = await _make_lead(db)
    deal = await get_or_create_deal(db, lead_id)

    with pytest.raises(InvalidDealStageTransitionError):
        await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_APPROVED))


async def test_high_value_deal_moving_to_quotation_sent_is_governance_blocked(db):
    """FR-GOV-008 — a >₹1Cr deal requires manager review before it may
    receive a quotation. Real wiring of the already-tested
    check_high_value_deal rule."""
    lead_id = await _make_lead(db)
    deal = await get_or_create_deal(db, lead_id)
    await update_deal_value(db, deal.id, 1_50_00_000)
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED))

    with pytest.raises(DealStageBlockedByGovernanceError):
        await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_SENT))

    # The stage must NOT have advanced — it's still SiteVisitCompleted.
    unchanged = await get_deal(db, deal.id)
    assert unchanged.stage == LeadStage.SITE_VISIT_COMPLETED


async def test_low_value_deal_moves_to_quotation_sent_without_governance_block(db):
    lead_id = await _make_lead(db)
    deal = await get_or_create_deal(db, lead_id)
    await update_deal_value(db, deal.id, 50_00_000)
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED))

    updated = await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.QUOTATION_SENT))
    assert updated.stage == LeadStage.QUOTATION_SENT


async def test_booking_a_deal_marks_its_units_unavailable(db):
    """FR-INV-003 — auto-invoked side effect, not a separate manual step."""
    lead_id = await _make_lead(db)
    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    unit = await create_unit(db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000))

    deal = await get_or_create_deal(db, lead_id, unit_ids=[unit.id])
    for stage in (LeadStage.SITE_VISIT_SCHEDULED, LeadStage.SITE_VISIT_COMPLETED, LeadStage.QUOTATION_SENT, LeadStage.QUOTATION_APPROVED, LeadStage.BOOKED):
        await update_deal_stage(db, deal.id, DealStageUpdate(stage=stage))

    booked_unit = await db.property_units.find_one({"_id": ObjectId(unit.id)})
    assert booked_unit["availability_status"] == AvailabilityStatus.BOOKED.value


async def test_update_deal_stage_raises_for_unknown_deal(db):
    with pytest.raises(DealNotFoundError):
        await update_deal_stage(db, "000000000000000000000000", DealStageUpdate(stage=LeadStage.LOST))


async def test_list_deals_filters_by_stage_and_min_value(db):
    lead_a = await _make_lead(db)
    deal_a = await get_or_create_deal(db, lead_a)
    await update_deal_value(db, deal_a.id, 30_00_000)

    lead_b_campaign = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Referral", source_type=SourceType.REFERRAL, start_date=date(2026, 1, 1)),
    )
    child_b = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=lead_b_campaign.id, name="Friends & Family", source_type=SourceType.REFERRAL, start_date=date(2026, 1, 1)),
    )
    lead_b = await create_lead(db, LeadCreate(name="Meera Iyer", phone="9876500000", campaign_id=child_b.id, channel="webform"))
    deal_b = await get_or_create_deal(db, lead_b.id)
    await update_deal_value(db, deal_b.id, 1_20_00_000)

    high_value = await list_deals(db, min_value=1_00_00_000)
    assert len(high_value) == 1
    assert high_value[0].id == deal_b.id

    qualified_only = await list_deals(db, stage=LeadStage.QUALIFIED.value)
    assert len(qualified_only) == 2

    only_lead_a = await list_deals(db, lead_id=lead_a)
    assert len(only_lead_a) == 1
    assert only_lead_a[0].id == deal_a.id
