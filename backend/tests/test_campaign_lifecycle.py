"""Campaign status lifecycle tests — Feature 7/14: Draft -> Pending
Approval -> Approved/Rejected -> Scheduled -> Active -> Paused -> Completed
-> Archived, with Scheduled/Active unreachable without a governed approval."""
from datetime import date

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, SourceType
from app.services.campaign.service import (
    ApprovalRequiredError,
    InvalidStatusTransitionError,
    ParentNotApprovedError,
    approve_campaign,
    create_campaign,
    get_campaign,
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


async def _make_child(db, parent_id, name="Instagram Ads"):
    return await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent_id, name=name,
            source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1),
        ),
    )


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


# --- Business rule: a Child's approval is gated on its Parent's approval ---

async def test_child_cannot_submit_for_approval_before_parent_is_approved(db):
    parent = await _make_campaign(db)
    child = await _make_child(db, parent.id)
    with pytest.raises(ParentNotApprovedError):
        await submit_for_approval(db, child.id, actor="Rahul")


async def test_child_cannot_submit_while_parent_is_only_pending_approval(db):
    parent = await _make_campaign(db)
    await submit_for_approval(db, parent.id, actor="Rahul")  # submitted, not yet approved
    child = await _make_child(db, parent.id)
    with pytest.raises(ParentNotApprovedError):
        await submit_for_approval(db, child.id, actor="Rahul")


async def test_child_can_submit_once_parent_is_approved(db):
    parent = await _make_and_approve(db)
    child = await _make_child(db, parent.id)
    doc = await submit_for_approval(db, child.id, actor="Rahul")
    assert doc["status"] == CampaignStatus.PENDING_APPROVAL.value


async def test_child_gate_also_applies_to_the_generic_status_transition(db):
    """Same rule through the /status path, not just submit-for-approval —
    a raw API call must not be a way around the gate."""
    parent = await _make_campaign(db)
    child = await _make_child(db, parent.id)
    with pytest.raises(ParentNotApprovedError):
        await transition_status(db, child.id, CampaignStatus.PENDING_APPROVAL)


async def test_child_stays_gated_after_parent_is_rejected_and_reset_to_draft(db):
    parent = await _make_campaign(db)
    await submit_for_approval(db, parent.id, actor="Rahul")
    await reject_campaign(db, parent.id, actor="Marketing Manager", comment="Not now")
    await transition_status(db, parent.id, CampaignStatus.DRAFT)
    child = await _make_child(db, parent.id)  # created after the reset, so it isn't archived
    with pytest.raises(ParentNotApprovedError):
        await submit_for_approval(db, child.id, actor="Rahul")


async def test_parent_campaigns_are_not_gated(db):
    parent = await _make_campaign(db)
    doc = await submit_for_approval(db, parent.id, actor="Rahul")
    assert doc["status"] == CampaignStatus.PENDING_APPROVAL.value


# --- Business rule: rejecting a Parent archives all of its Children -------

async def test_rejecting_a_parent_archives_its_draft_children(db):
    parent = await _make_campaign(db)
    await submit_for_approval(db, parent.id, actor="Rahul")
    child_a, child_b = await _make_child(db, parent.id, "A"), await _make_child(db, parent.id, "B")
    await reject_campaign(db, parent.id, actor="Marketing Manager", comment="Scope cut")
    for child in (child_a, child_b):
        assert (await get_campaign(db, child.id))["status"] == CampaignStatus.ARCHIVED.value


async def test_rejecting_a_parent_archives_children_whatever_their_status(db):
    parent = await _make_and_approve(db)
    pending = await _make_child(db, parent.id, "Pending")
    await submit_for_approval(db, pending.id, actor="Rahul")
    active = await _make_child(db, parent.id, "Active")
    await submit_for_approval(db, active.id, actor="Rahul")
    await approve_campaign(db, active.id, actor="Manager", comment="ok")
    await transition_status(db, active.id, CampaignStatus.ACTIVE)

    # Put the parent back into a pending state it can legitimately be rejected from.
    await db.campaigns.update_one(
        {"_id": ObjectId(parent.id)}, {"$set": {"status": CampaignStatus.PENDING_APPROVAL.value}}
    )
    await reject_campaign(db, parent.id, actor="Marketing Manager", comment="Cancelled")

    for child in (pending, active):
        assert (await get_campaign(db, child.id))["status"] == CampaignStatus.ARCHIVED.value


async def test_archived_children_cannot_be_revived(db):
    parent = await _make_campaign(db)
    await submit_for_approval(db, parent.id, actor="Rahul")
    child = await _make_child(db, parent.id)
    await reject_campaign(db, parent.id, actor="Marketing Manager", comment="No")
    with pytest.raises(InvalidStatusTransitionError):
        await transition_status(db, child.id, CampaignStatus.DRAFT)


async def test_rejecting_a_child_does_not_affect_its_siblings_or_parent(db):
    parent = await _make_and_approve(db)
    sibling, child = await _make_child(db, parent.id, "Sibling"), await _make_child(db, parent.id, "Child")
    await submit_for_approval(db, child.id, actor="Rahul")
    await reject_campaign(db, child.id, actor="Marketing Manager", comment="Wrong channel")
    assert (await get_campaign(db, sibling.id))["status"] == CampaignStatus.DRAFT.value
    assert (await get_campaign(db, parent.id))["status"] == CampaignStatus.APPROVED.value


async def test_cascade_leaves_an_already_archived_child_alone(db):
    parent = await _make_campaign(db)
    await submit_for_approval(db, parent.id, actor="Rahul")
    child = await _make_child(db, parent.id)
    await db.campaigns.update_one({"_id": ObjectId(child.id)}, {"$set": {"status": CampaignStatus.ARCHIVED.value}})
    await reject_campaign(db, parent.id, actor="Marketing Manager", comment="No")
    assert (await get_campaign(db, child.id))["status"] == CampaignStatus.ARCHIVED.value


async def test_cascade_is_written_to_the_audit_log(db):
    parent = await _make_campaign(db)
    await submit_for_approval(db, parent.id, actor="Rahul")
    child = await _make_child(db, parent.id)
    await reject_campaign(db, parent.id, actor="Marketing Manager", comment="No")
    entry = await db.governance_audit_log.find_one({"subject_campaign_id": child.id})
    assert entry is not None
    assert "parent campaign rejected" in entry["approval_decision"]
