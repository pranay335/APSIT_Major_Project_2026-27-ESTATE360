"""Lead lifecycle — the stage map, automatic progression from real events,
the stage-history log, and migration of data written under the old stage names."""
from datetime import date, datetime, timezone

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.service import attach_matched_units
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.schemas import ALLOWED_DEAL_STAGE_TRANSITIONS
from app.services.deal.service import get_deal, get_or_create_deal, update_deal_value
from app.services.knowledge.schemas import Configuration, PropertyProjectCreate, PropertyUnitCreate
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.lifecycle import (
    ALLOWED_STAGE_TRANSITIONS,
    PIPELINE_PATH,
    QUALIFIED_OR_BEYOND,
    can_transition,
    migrate_legacy_stages,
    set_lead_stage,
)
from app.services.lead.schemas import LeadCreate, LeadStage, PreferencesUpdate
from app.services.lead.service import create_lead, get_lead, update_preferences
from app.services.lead.stage_actions import InvalidStageTransitionError, change_lead_stage
from app.services.quotation.schemas import QuotationCreate
from app.services.quotation.service import QuotationNotSentError, accept_quotation, approve_quotation, create_quotation
from app.services.site_visit.schemas import VisitFeedback
from app.services.site_visit.service import book_site_visit, log_feedback, mark_attendance

WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)
_phone = 0


@pytest.fixture
def db():
    return AsyncMongoMockClient()["estate360_test"]


async def _lead(db):
    global _phone
    _phone += 1
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="P", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="C", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    return await create_lead(db, LeadCreate(name="Ravi", phone=f"98700000{_phone:02d}", campaign_id=child.id, channel="webform"))


async def _stage(db, lead_id):
    return (await get_lead(db, lead_id))["customer_state"]["stage"]


# --- the stage map ----------------------------------------------------------

def test_every_stage_has_a_defined_set_of_moves():
    assert set(ALLOWED_STAGE_TRANSITIONS) == set(LeadStage)


def test_won_and_lost_are_terminal():
    assert ALLOWED_STAGE_TRANSITIONS[LeadStage.WON] == set()
    assert ALLOWED_STAGE_TRANSITIONS[LeadStage.LOST] == set()


def test_each_step_of_the_happy_path_is_a_legal_move():
    for current, target in zip(PIPELINE_PATH, PIPELINE_PATH[1:]):
        assert can_transition(current, target), f"{current.value} -> {target.value}"


def test_stages_cannot_be_skipped_to_the_end():
    assert not can_transition(LeadStage.NEW, LeadStage.BOOKED)
    assert not can_transition(LeadStage.QUALIFIED, LeadStage.QUOTATION_APPROVED)
    assert not can_transition(LeadStage.QUALIFIED, LeadStage.BOOKED)


def test_a_home_can_be_quoted_before_the_visit_and_the_visit_booked_after():
    """Quotation-first journey: Qualified -> Quotation Sent -> Site Visit Scheduled -> Completed -> Approved."""
    for current, target in [
        (LeadStage.QUALIFIED, LeadStage.QUOTATION_SENT),
        (LeadStage.QUOTATION_SENT, LeadStage.SITE_VISIT_SCHEDULED),
        (LeadStage.SITE_VISIT_SCHEDULED, LeadStage.SITE_VISIT_COMPLETED),
        (LeadStage.SITE_VISIT_COMPLETED, LeadStage.QUOTATION_APPROVED),
    ]:
        assert can_transition(current, target), f"{current.value} -> {target.value}"


def test_every_open_stage_can_end_as_lost():
    for stage in LeadStage:
        if stage not in (LeadStage.WON, LeadStage.LOST):
            assert can_transition(stage, LeadStage.LOST), stage


def test_a_nurturing_lead_can_be_re_engaged():
    assert can_transition(LeadStage.NURTURING, LeadStage.CONTACTED)
    assert can_transition(LeadStage.NURTURING, LeadStage.QUALIFIED)


def test_the_deal_pipeline_is_derived_from_the_lead_lifecycle():
    assert LeadStage.SITE_VISIT_SCHEDULED in ALLOWED_DEAL_STAGE_TRANSITIONS[LeadStage.QUALIFIED]
    # A parked deal resumes at Qualified; it can't fall back to pre-qualification.
    assert ALLOWED_DEAL_STAGE_TRANSITIONS[LeadStage.NURTURING] == {LeadStage.QUALIFIED, LeadStage.LOST}


def test_qualified_or_beyond_covers_the_whole_post_qualification_pipeline():
    assert {"QuotationSent", "QuotationApproved", "Won"} <= QUALIFIED_OR_BEYOND
    assert "Contacted" not in QUALIFIED_OR_BEYOND and "Nurturing" not in QUALIFIED_OR_BEYOND


# --- old stage names --------------------------------------------------------

def test_old_stage_names_are_still_understood():
    assert LeadStage("AttemptedContact") == LeadStage.CONTACT_ATTEMPTED
    assert LeadStage("Connected") == LeadStage.CONTACTED
    assert LeadStage("SiteVisitDone") == LeadStage.SITE_VISIT_COMPLETED
    assert LeadStage("Registered") == LeadStage.WON


async def test_migration_rewrites_old_names_in_leads_and_deals(db):
    await db.leads.insert_many(
        [
            {"customer_state": {"stage": "AttemptedContact"}},
            {"customer_state": {"stage": "Connected"}},
            {"customer_state": {"stage": "SiteVisitDone"}},
            {"customer_state": {"stage": "Registered"}},
            {"customer_state": {"stage": "Qualified"}},
        ]
    )
    await db.deals.insert_many([{"stage": "SiteVisitDone"}, {"stage": "Registered"}, {"stage": "Booked"}])

    counts = await migrate_legacy_stages(db)

    assert counts == {"leads": 4, "deals": 2}
    stages = sorted([d["customer_state"]["stage"] async for d in db.leads.find()])
    assert stages == ["ContactAttempted", "Contacted", "Qualified", "SiteVisitCompleted", "Won"]
    assert sorted([d["stage"] async for d in db.deals.find()]) == ["Booked", "SiteVisitCompleted", "Won"]


async def test_migration_is_idempotent(db):
    await db.leads.insert_one({"customer_state": {"stage": "Connected"}})
    await migrate_legacy_stages(db)
    assert await migrate_legacy_stages(db) == {"leads": 0, "deals": 0}


# --- stage writes and history ----------------------------------------------

async def test_set_lead_stage_records_the_change(db):
    lead = await _lead(db)
    changed = await set_lead_stage(db, lead.id, LeadStage.CONTACTED, reason="Spoke to the buyer", actor="Priya")
    assert changed is True
    assert await _stage(db, lead.id) == "Contacted"
    event = await db.lead_stage_events.find_one({"lead_id": ObjectId(lead.id)})
    assert (event["from_stage"], event["to_stage"], event["reason"], event["actor"]) == (
        "New", "Contacted", "Spoke to the buyer", "Priya",
    )


async def test_setting_the_same_stage_changes_nothing_and_logs_nothing(db):
    lead = await _lead(db)
    assert await set_lead_stage(db, lead.id, LeadStage.NEW, reason="no-op") is False
    assert await db.lead_stage_events.count_documents({}) == 0


# --- manual moves -----------------------------------------------------------

async def test_a_lead_without_a_deal_can_be_moved_to_nurturing_and_back(db):
    lead = await _lead(db)
    await change_lead_stage(db, lead.id, LeadStage.NURTURING)
    assert await _stage(db, lead.id) == "Nurturing"
    await change_lead_stage(db, lead.id, LeadStage.CONTACTED)
    assert await _stage(db, lead.id) == "Contacted"


async def test_an_illegal_manual_move_is_rejected(db):
    lead = await _lead(db)
    with pytest.raises(InvalidStageTransitionError):
        await change_lead_stage(db, lead.id, LeadStage.BOOKED)
    assert await _stage(db, lead.id) == "New"


async def test_a_lead_with_a_deal_moves_through_the_deal(db):
    lead = await _lead(db)
    deal = await get_or_create_deal(db, lead.id)
    await change_lead_stage(db, lead.id, LeadStage.NURTURING)
    assert (await get_deal(db, deal.id)).stage == LeadStage.NURTURING
    assert await _stage(db, lead.id) == "Nurturing"

    await change_lead_stage(db, lead.id, LeadStage.QUALIFIED)  # a parked deal resumes at Qualified
    assert (await get_deal(db, deal.id)).stage == LeadStage.QUALIFIED
    assert await _stage(db, lead.id) == "Qualified"




# --- automatic progression ---------------------------------------------------

async def _inventory(db, price=7500000):
    project = await create_project(
        db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345")
    )
    return await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=price)
    )


async def test_matching_inventory_is_attached_to_the_deal_without_changing_the_stage(db):
    lead = await _lead(db)
    deal = await get_or_create_deal(db, lead.id)  # nothing attached yet
    unit = await _inventory(db)
    await update_preferences(db, lead.id, PreferencesUpdate(budget_max=8500000, configuration_preference=Configuration.TWO_BHK))

    assert await attach_matched_units(db, lead.id) is True

    refreshed = await get_deal(db, deal.id)
    assert refreshed.units_of_interest == [unit.id]
    assert refreshed.stage == LeadStage.QUALIFIED  # matching is not a lifecycle stage


async def test_a_unit_already_chosen_is_never_overwritten(db):
    lead = await _lead(db)
    chosen = await _inventory(db)
    deal = await get_or_create_deal(db, lead.id, unit_ids=[chosen.id])
    await update_preferences(db, lead.id, PreferencesUpdate(configuration_preference=Configuration.TWO_BHK))
    assert await attach_matched_units(db, lead.id) is False
    assert (await get_deal(db, deal.id)).units_of_interest == [chosen.id]


async def test_no_matching_inventory_attaches_nothing(db):
    lead = await _lead(db)
    deal = await get_or_create_deal(db, lead.id)
    await update_preferences(db, lead.id, PreferencesUpdate(budget_max=1000000, configuration_preference=Configuration.THREE_BHK))
    assert await attach_matched_units(db, lead.id) is False
    assert (await get_deal(db, deal.id)).units_of_interest == []


async def test_a_lead_without_a_deal_has_nothing_to_attach_to(db):
    lead = await _lead(db)
    await _inventory(db)
    await update_preferences(db, lead.id, PreferencesUpdate(configuration_preference=Configuration.TWO_BHK))
    assert await attach_matched_units(db, lead.id) is False


async def _visited_deal(db):
    lead = await _lead(db)
    deal = await get_or_create_deal(db, lead.id)
    visit = await book_site_visit(db, lead_id=lead.id, deal_id=deal.id, unit_id=None, scheduled_at=WITHIN_HOURS)
    await mark_attendance(db, visit.id, True)
    unit = await _inventory(db)
    return lead, deal, unit


async def _quote(db, lead, deal, unit, discount=0):
    return await create_quotation(
        db, QuotationCreate(deal_id=deal.id, lead_id=lead.id, unit_id=unit.id, base_price=7500000, discount_pct=discount)
    )


async def test_attending_the_visit_completes_the_site_visit_stage(db):
    lead, deal, _ = await _visited_deal(db)
    assert (await get_deal(db, deal.id)).stage == LeadStage.SITE_VISIT_COMPLETED
    assert await _stage(db, lead.id) == "SiteVisitCompleted"


async def test_visit_feedback_does_not_change_the_stage(db):
    lead, deal, _ = await _visited_deal(db)
    visit = await db.site_visits.find_one({"lead_id": ObjectId(lead.id)})
    await log_feedback(db, str(visit["_id"]), VisitFeedback(sentiment="positive", interest_level="high"))
    assert (await get_deal(db, deal.id)).stage == LeadStage.SITE_VISIT_COMPLETED


async def test_sending_a_quotation_moves_the_deal_to_quotation_sent(db):
    lead, deal, unit = await _visited_deal(db)
    quotation = await _quote(db, lead, deal, unit)
    assert quotation.status.value == "Sent"
    assert (await get_deal(db, deal.id)).stage == LeadStage.QUOTATION_SENT
    assert await _stage(db, lead.id) == "QuotationSent"


async def test_a_quotation_waiting_on_a_manager_has_not_been_sent_yet(db):
    lead, deal, unit = await _visited_deal(db)
    quotation = await _quote(db, lead, deal, unit, discount=10)  # above the auto-approval threshold
    assert quotation.status.value == "Draft"
    assert (await get_deal(db, deal.id)).stage == LeadStage.SITE_VISIT_COMPLETED

    await approve_quotation(db, quotation.id, "Manager")  # approval sends it
    assert (await get_deal(db, deal.id)).stage == LeadStage.QUOTATION_SENT


async def test_the_buyer_approving_the_quotation_moves_the_deal_to_quotation_approved(db):
    lead, deal, unit = await _visited_deal(db)
    quotation = await _quote(db, lead, deal, unit)

    accepted = await accept_quotation(db, quotation.id)

    assert accepted.status.value == "Accepted" and accepted.buyer_response == "approved"
    assert (await get_deal(db, deal.id)).stage == LeadStage.QUOTATION_APPROVED
    assert await _stage(db, lead.id) == "QuotationApproved"


async def test_a_quotation_that_was_never_sent_cannot_be_approved_by_the_buyer(db):
    lead, deal, unit = await _visited_deal(db)
    draft = await _quote(db, lead, deal, unit, discount=10)
    with pytest.raises(QuotationNotSentError):
        await accept_quotation(db, draft.id)
    assert (await get_deal(db, deal.id)).stage == LeadStage.SITE_VISIT_COMPLETED


async def test_approving_twice_is_harmless(db):
    lead, deal, unit = await _visited_deal(db)
    quotation = await _quote(db, lead, deal, unit)
    await accept_quotation(db, quotation.id)
    again = await accept_quotation(db, quotation.id)
    assert again.status.value == "Accepted"
    assert (await get_deal(db, deal.id)).stage == LeadStage.QUOTATION_APPROVED


async def test_a_revised_quotation_withdraws_the_earlier_approval(db):
    lead, deal, unit = await _visited_deal(db)
    first = await _quote(db, lead, deal, unit)
    await accept_quotation(db, first.id)
    await _quote(db, lead, deal, unit)  # a new version goes out
    assert (await get_deal(db, deal.id)).stage == LeadStage.QUOTATION_SENT


async def test_a_high_value_deal_is_held_at_the_gate_when_its_quotation_goes_out(db):
    lead, deal, unit = await _visited_deal(db)
    await update_deal_value(db, deal.id, 1_50_00_000)
    quotation = await _quote(db, lead, deal, unit)
    assert quotation.status.value == "Sent"  # the quotation itself still goes out
    assert (await get_deal(db, deal.id)).stage == LeadStage.SITE_VISIT_COMPLETED  # stage awaits manager review


async def test_stage_changes_are_written_to_the_history(db):
    lead, deal, unit = await _visited_deal(db)
    quotation = await _quote(db, lead, deal, unit)
    await accept_quotation(db, quotation.id)
    events = await db.lead_stage_events.find({"lead_id": ObjectId(lead.id)}).sort("at", 1).to_list(length=None)
    assert [e["to_stage"] for e in events] == [
        "SiteVisitScheduled", "SiteVisitCompleted", "QuotationSent", "QuotationApproved",
    ]


# --- migration of the retired stages ----------------------------------------

async def _legacy_deal(db, stage, quotation_statuses):
    lead = await _lead(db)
    deal_id = ObjectId((await get_or_create_deal(db, lead.id)).id)
    await db.deals.update_one({"_id": deal_id}, {"$set": {"stage": stage}})
    await db.leads.update_one({"_id": ObjectId(lead.id)}, {"$set": {"customer_state.stage": stage}})
    for status in quotation_statuses:
        await db.quotations.insert_one({"deal_id": deal_id, "status": status})
    return lead.id, deal_id


async def test_a_negotiation_deal_with_a_sent_quotation_becomes_quotation_sent(db):
    lead_id, deal_id = await _legacy_deal(db, "Negotiation", ["Sent"])
    await migrate_legacy_stages(db)
    assert (await db.deals.find_one({"_id": deal_id}))["stage"] == "QuotationSent"
    assert await _stage(db, lead_id) == "QuotationSent"


async def test_a_deal_with_an_accepted_quotation_becomes_quotation_approved(db):
    lead_id, deal_id = await _legacy_deal(db, "Quotation", ["Sent", "Accepted"])
    await migrate_legacy_stages(db)
    assert (await db.deals.find_one({"_id": deal_id}))["stage"] == "QuotationApproved"
    assert await _stage(db, lead_id) == "QuotationApproved"


async def test_a_deal_whose_quotation_never_went_out_goes_back_to_site_visit_completed(db):
    lead_id, deal_id = await _legacy_deal(db, "Negotiation", ["Draft"])
    await migrate_legacy_stages(db)
    assert (await db.deals.find_one({"_id": deal_id}))["stage"] == "SiteVisitCompleted"
    assert await _stage(db, lead_id) == "SiteVisitCompleted"


async def test_leftover_retired_stages_without_a_deal_are_renamed(db):
    await db.leads.insert_many(
        [
            {"customer_state": {"stage": "PropertyMatched"}},
            {"customer_state": {"stage": "Negotiation"}},
            {"customer_state": {"stage": "Quotation"}},
        ]
    )
    await migrate_legacy_stages(db)
    stages = sorted([d["customer_state"]["stage"] async for d in db.leads.find()])
    assert stages == ["Qualified", "QuotationSent", "SiteVisitCompleted"]
