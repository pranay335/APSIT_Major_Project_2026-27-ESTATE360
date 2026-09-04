"""Campaign status lifecycle tests — Feature 7/14: Draft -> Pending
Approval -> Approved/Rejected -> Scheduled -> Active -> Paused -> Completed
-> Archived, with Scheduled/Active unreachable without a governed approval."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, SourceType
from app.services.campaign.service import (
    ApprovalRequiredError,
    InvalidStatusTransitionError,
    approve_campaign,
    create_campaign,
    reject_campaign,
    submit_for_approval,
    transition_status,
)


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_campaign(db):
    return await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Launch", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )


async def _make_and_approve(db, actor="Marketing Manager"):
    campaign = await _make_campaign(db)
    await submit_for_approval(db, campaign.id, actor="Rahul")
    await approve_campaign(db, campaign.id, actor=actor, comment="Looks good")
    return campaign


async def test_new_campaign_starts_in_draft(db):
    campaign = await _make_campaign(db)
    assert campaign.status == CampaignStatus.DRAFT


async def test_cannot_activate_directly_from_draft(db):
    """Feature 14: activation must not happen merely because an API call
    asked for it — Draft must go through the approval workflow first."""
    campaign = await _make_campaign(db)
    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, campaign.id, CampaignStatus.ACTIVE)


async def test_submit_for_approval_sets_pending_and_metadata(db):
    campaign = await _make_campaign(db)
    doc = await submit_for_approval(db, campaign.id, actor="Rahul")
    assert doc["status"] == CampaignStatus.PENDING_APPROVAL.value
    assert doc["submitted_by"] == "Rahul"
    assert doc["submitted_at"] is not None


async def test_approve_sets_metadata_and_does_not_itself_activate(db):
    campaign = await _make_campaign(db)
    await submit_for_approval(db, campaign.id, actor="Rahul")
    doc = await approve_campaign(db, campaign.id, actor="Marketing Manager", comment="Go ahead")
    assert doc["status"] == CampaignStatus.APPROVED.value
    assert doc["approved_by"] == "Marketing Manager"
    assert doc["approval_comment"] == "Go ahead"


async def test_approving_a_non_pending_campaign_is_rejected(db):
    campaign = await _make_campaign(db)
    with pytest.raises(ApprovalRequiredError):
        await approve_campaign(db, campaign.id, actor="Marketing Manager", comment=None)


async def test_reject_sets_metadata_and_campaign_cannot_activate(db):
    campaign = await _make_campaign(db)
    await submit_for_approval(db, campaign.id, actor="Rahul")
    doc = await reject_campaign(db, campaign.id, actor="Marketing Manager", comment="Budget too high")
    assert doc["status"] == CampaignStatus.REJECTED.value
    assert doc["rejected_by"] == "Marketing Manager"

    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, campaign.id, CampaignStatus.ACTIVE)


async def test_rejected_campaign_can_return_to_draft_for_resubmission(db):
    campaign = await _make_campaign(db)
    await submit_for_approval(db, campaign.id, actor="Rahul")
    await reject_campaign(db, campaign.id, actor="Marketing Manager", comment="Needs changes")
    doc = await transition_status(db, campaign.id, CampaignStatus.DRAFT)
    assert doc["status"] == CampaignStatus.DRAFT.value


async def test_approved_campaign_can_activate(db):
    campaign = await _make_and_approve(db)
    doc = await transition_status(db, campaign.id, CampaignStatus.ACTIVE)
    assert doc["status"] == CampaignStatus.ACTIVE.value


async def test_approved_campaign_can_go_through_scheduled(db):
    campaign = await _make_and_approve(db)
    doc = await transition_status(db, campaign.id, CampaignStatus.SCHEDULED)
    assert doc["status"] == CampaignStatus.SCHEDULED.value
    doc = await transition_status(db, campaign.id, CampaignStatus.ACTIVE)
    assert doc["status"] == CampaignStatus.ACTIVE.value


async def test_valid_transition_active_to_paused_to_active(db):
    campaign = await _make_and_approve(db)
    await transition_status(db, campaign.id, CampaignStatus.ACTIVE)
    doc = await transition_status(db, campaign.id, CampaignStatus.PAUSED)
    assert doc["status"] == CampaignStatus.PAUSED.value
    doc = await transition_status(db, campaign.id, CampaignStatus.ACTIVE)
    assert doc["status"] == CampaignStatus.ACTIVE.value


async def test_invalid_transition_draft_to_completed_rejected(db):
    campaign = await _make_campaign(db)
    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, campaign.id, CampaignStatus.COMPLETED)


async def test_invalid_transition_archived_to_active_rejected(db):
    campaign = await _make_and_approve(db)
    await transition_status(db, campaign.id, CampaignStatus.ACTIVE)
    await transition_status(db, campaign.id, CampaignStatus.COMPLETED)
    await transition_status(db, campaign.id, CampaignStatus.ARCHIVED)
    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, campaign.id, CampaignStatus.ACTIVE)


async def test_transition_to_same_status_is_a_noop(db):
    campaign = await _make_campaign(db)
    doc = await transition_status(db, campaign.id, CampaignStatus.DRAFT)
    assert doc["status"] == CampaignStatus.DRAFT.value


async def test_transition_on_unknown_campaign_raises(db):
    with pytest.raises(ValueError):
        await transition_status(db, "000000000000000000000000", CampaignStatus.ACTIVE)


async def test_scheduled_also_requires_approval(db):
    campaign = await _make_campaign(db)
    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, campaign.id, CampaignStatus.SCHEDULED)
