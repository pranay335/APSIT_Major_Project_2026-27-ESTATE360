"""Quotation Service — Database_Design_V1.md §4.7, FR-QUO-001..003.
Against an in-memory Mongo double, per Testing_Strategy_V1.md §4.
"""
from datetime import date

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.service import get_deal, get_or_create_deal, update_deal_stage
from app.services.deal.schemas import DealStageUpdate
from app.services.knowledge.schemas import Configuration, PropertyProjectCreate, PropertyUnitCreate
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import LeadCreate, LeadStage
from app.services.lead.service import LeadNotFoundError, create_lead
from app.services.quotation.schemas import Charges, QuotationCreate, QuotationStatus
from app.services.quotation.service import (
    QuotationDispatchBlockedError,
    QuotationNotFoundError,
    QuotationNotPendingApprovalError,
    approve_quotation,
    create_quotation,
    dispatch_quotation,
    get_quotation,
    list_quotations,
)


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


_phone_counter = 0


async def _make_deal_at_site_visit_done(db):
    """Quotations are meaningful once a visit has happened — advances a
    fresh Deal from Qualified through SiteVisitCompleted."""
    global _phone_counter
    _phone_counter += 1
    phone = f"91765432{_phone_counter:02d}"

    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone=phone, campaign_id=child.id, channel="webform"))
    deal = await get_or_create_deal(db, lead.id)
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED))
    await update_deal_stage(db, deal.id, DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED))

    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    unit = await create_unit(db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000))

    return lead.id, deal.id, unit.id


async def test_zero_discount_quotation_is_auto_dispatched_and_advances_deal(db):
    """FR-QUO-004 — "a quotation with zero discount shall be dispatched
    automatically without requiring manager approval." """
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)

    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000)
    )

    assert quotation.human_approval_required is False
    assert quotation.approval_ref is None
    assert quotation.status == QuotationStatus.SENT
    assert quotation.sent_at is not None
    assert quotation.version == 1

    deal = await get_deal(db, deal_id)
    assert deal.stage == LeadStage.QUOTATION_SENT


async def test_discount_within_threshold_is_not_escalated(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)

    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000, discount_pct=3)
    )

    assert quotation.human_approval_required is False


async def test_discount_above_threshold_is_escalated_with_a_real_approval_ref(db):
    """FR-GOV-007 — real wiring of check_discount_threshold, which had no
    live caller until now."""
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)

    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000, discount_pct=8)
    )

    assert quotation.human_approval_required is True
    assert quotation.approval_ref is not None
    assert quotation.approved is False

    entry = await db.governance_audit_log.find_one({"_id": ObjectId(quotation.approval_ref)})
    assert entry is not None
    assert entry["decision"] == "Escalated"


async def test_totals_are_computed_from_real_inputs(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)

    quotation = await create_quotation(
        db,
        QuotationCreate(
            deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000, discount_pct=10,
            charges=Charges(gst=375000, registration=75000, parking=200000, amenity=100000),
        ),
    )

    assert quotation.discount_applied_amount == 750000
    # 7500000 - 750000 + 375000 + 75000 + 200000 + 100000
    assert quotation.total_amount == 7500000


async def test_dispatch_is_blocked_while_a_discount_awaits_approval(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000, discount_pct=8)
    )

    with pytest.raises(QuotationDispatchBlockedError):
        await dispatch_quotation(db, quotation.id)

    unchanged = await get_quotation(db, quotation.id)
    assert unchanged.status == QuotationStatus.DRAFT


async def test_approving_auto_dispatches_without_a_separate_call(db):
    """Symmetric with FR-QUO-004: once cleared — by approval here, or no
    discount at creation — dispatch is automatic, not another manual step."""
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000, discount_pct=8)
    )

    approved = await approve_quotation(db, quotation.id, approver_id="Manager")

    assert approved.approved is True
    assert approved.status == QuotationStatus.SENT
    assert approved.sent_at is not None


async def test_dispatch_after_approval_is_idempotent(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000, discount_pct=8)
    )
    approved = await approve_quotation(db, quotation.id, approver_id="Manager")

    dispatched = await dispatch_quotation(db, quotation.id)

    assert dispatched.status == QuotationStatus.SENT
    assert dispatched.sent_at == approved.sent_at  # unchanged, not re-stamped


async def test_dispatch_without_discount_succeeds_immediately(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000)
    )

    dispatched = await dispatch_quotation(db, quotation.id)
    assert dispatched.status == QuotationStatus.SENT


async def test_approving_a_non_escalated_quotation_raises(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    quotation = await create_quotation(
        db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000)
    )

    with pytest.raises(QuotationNotPendingApprovalError):
        await approve_quotation(db, quotation.id, approver_id="Manager")


async def test_re_quoting_the_same_deal_increments_version(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    first = await create_quotation(db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000))
    second = await create_quotation(db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7400000))

    assert first.version == 1
    assert second.version == 2


async def test_create_quotation_raises_for_unknown_lead(db):
    _, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    with pytest.raises(LeadNotFoundError):
        await create_quotation(
            db, QuotationCreate(deal_id=deal_id, lead_id="000000000000000000000000", unit_id=unit_id, base_price=7500000)
        )


async def test_get_quotation_raises_for_unknown_id(db):
    with pytest.raises(QuotationNotFoundError):
        await get_quotation(db, "000000000000000000000000")


async def test_list_quotations_filters_by_deal_and_status(db):
    lead_id, deal_id, unit_id = await _make_deal_at_site_visit_done(db)
    quotation = await create_quotation(db, QuotationCreate(deal_id=deal_id, lead_id=lead_id, unit_id=unit_id, base_price=7500000))
    await dispatch_quotation(db, quotation.id)

    by_deal = await list_quotations(db, deal_id=deal_id)
    assert len(by_deal) == 1

    sent_only = await list_quotations(db, status="Sent")
    assert len(sent_only) == 1
    assert sent_only[0].id == quotation.id

