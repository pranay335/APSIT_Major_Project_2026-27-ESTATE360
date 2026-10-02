"""Central Agent Runtime — first slice (Project_Plan_V1.md Sprint 5): a
mocked Qualification Agent whose Governance checkpoint is real. Mirrors
the test style of test_governance_service.py (in-memory Mongo double,
injected `now` for deterministic calling-hours checks).
"""
from datetime import date, datetime, timezone

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.schemas import CallOutcome, NBAAction
from app.services.agent_runtime.service import (
    LeadNotQualifiableError,
    decide_next_best_action,
    list_call_records,
    run_qualification_agent,
)
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.deal.service import get_deal_for_lead
from app.services.governance.schemas import Decision
from app.services.knowledge.schemas import Configuration, PropertyProjectCreate, PropertyUnitCreate
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadCreate, LeadStage, PreferencesUpdate
from app.services.lead.service import LeadNotFoundError, create_lead, get_lead, update_consent, update_preferences


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)


async def _make_lead(db, phone="9876543210"):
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
        ),
    )
    lead = await create_lead(
        db,
        LeadCreate(name="Ravi Sharma", phone=phone, campaign_id=child.id, channel="webform"),
    )
    return lead.id


def test_decide_next_best_action_is_qualify_for_a_new_lead():
    lead_doc = {"customer_state": {"stage": LeadStage.NEW.value}}
    assert decide_next_best_action(lead_doc) == NBAAction.QUALIFY


def test_decide_next_best_action_is_no_action_for_a_booked_lead():
    """Booked/Won/Lost leads are past qualification — this slice has
    no agent that acts on them, so it must say so honestly rather than
    re-qualifying a closed deal."""
    lead_doc = {"customer_state": {"stage": LeadStage.BOOKED.value}}
    assert decide_next_best_action(lead_doc) == NBAAction.NO_ACTION


async def test_qualification_blocked_without_consent(db):
    """A brand-new Lead has no consent granted by default — the
    Qualification Agent must be BLOCKED by governance, not silently
    proceed, and the Lead's stage must NOT advance."""
    lead_id = await _make_lead(db)

    record = await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    assert record.outcome == CallOutcome.BLOCKED_BY_GOVERNANCE
    assert record.governance_decision == Decision.BLOCKED.value
    assert record.disclosure_confirmed is False

    lead_doc = await get_lead(db, lead_id)
    assert lead_doc["customer_state"]["stage"] == LeadStage.NEW.value


async def test_qualification_completes_and_advances_stage_when_consented(db):
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))

    record = await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    assert record.outcome == CallOutcome.MOCK_QUALIFICATION_COMPLETED
    assert record.governance_decision == Decision.ALLOWED.value
    assert record.disclosure_confirmed is True
    assert record.mocked is True

    lead_doc = await get_lead(db, lead_id)
    assert lead_doc["customer_state"]["stage"] == LeadStage.CONTACT_ATTEMPTED.value


async def test_qualification_blocked_for_dnc_listed_number_even_with_consent(db):
    """FR-GOV-001 — no override path, same as the Governance Service tests."""
    lead_id = await _make_lead(db, phone="9999900001")  # in MOCK_DNC_REGISTRY (normalized to +91...)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))

    record = await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    assert record.outcome == CallOutcome.BLOCKED_BY_GOVERNANCE


async def test_qualification_raises_for_unknown_lead(db):
    with pytest.raises(LeadNotFoundError):
        await run_qualification_agent(db, "000000000000000000000000", now=WITHIN_HOURS)


async def test_qualification_raises_for_a_lead_not_in_a_qualifiable_stage(db):
    lead_id = await _make_lead(db)
    await db.leads.update_one({"phone": "+919876543210"}, {"$set": {"customer_state.stage": LeadStage.BOOKED.value}})

    with pytest.raises(LeadNotQualifiableError):
        await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)


async def test_every_qualification_run_writes_a_call_record(db):
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))

    await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    records = await list_call_records(db, lead_id)
    assert len(records) == 1
    assert records[0].lead_id == lead_id


async def test_completed_call_attaches_matched_units_when_lead_has_preferences(db):
    """PROPERTY_MATCH_CALL (Agent_Architecture_V1.md §3.2) fires within a
    completed Qualification Agent turn."""
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))
    await update_preferences(db, lead_id, PreferencesUpdate(budget_max=8500000, configuration_preference=Configuration.TWO_BHK))

    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )

    record = await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    assert len(record.matched_units) == 1
    assert record.matched_units[0].project_name == "Estate360 Heights"


async def test_blocked_call_never_attaches_matched_units(db):
    """A call blocked by governance never got a qualification conversation
    — matching must not run (and must not fabricate a shortlist)."""
    lead_id = await _make_lead(db)
    await update_preferences(db, lead_id, PreferencesUpdate(budget_max=8500000, configuration_preference=Configuration.TWO_BHK))
    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )

    record = await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)  # no consent granted -> blocked

    assert record.outcome == CallOutcome.BLOCKED_BY_GOVERNANCE
    assert record.matched_units == []


async def test_reaching_qualified_stage_auto_creates_a_deal_seeded_with_matched_units(db):
    """"Created when a Lead reaches Qualified" (Database_Design_V1.md
    §4.4) — three completed calls (New -> ContactAttempted -> Contacted ->
    Qualified) must produce exactly one Deal, seeded with whatever the
    Property Matching Agent shortlisted on the qualifying call."""
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))
    await update_preferences(db, lead_id, PreferencesUpdate(budget_max=8500000, configuration_preference=Configuration.TWO_BHK))
    project = await create_project(db, PropertyProjectCreate(name="Estate360 Heights", location="Thane West", rera_registration_number="P51700012345"))
    unit = await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )

    assert await get_deal_for_lead(db, lead_id) is None

    await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)  # New -> ContactAttempted
    assert await get_deal_for_lead(db, lead_id) is None

    await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)  # ContactAttempted -> Contacted
    assert await get_deal_for_lead(db, lead_id) is None

    await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)  # Contacted -> Qualified

    deal = await get_deal_for_lead(db, lead_id)
    assert deal is not None
    assert deal.stage == LeadStage.QUALIFIED
    assert deal.units_of_interest == [unit.id]

    lead_doc = await get_lead(db, lead_id)
    assert lead_doc["customer_state"]["stage"] == LeadStage.QUALIFIED.value


async def test_qualified_lead_with_no_matching_inventory_has_no_units_of_interest(db):
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))
    await update_preferences(db, lead_id, PreferencesUpdate(budget_max=1000000, configuration_preference=Configuration.THREE_BHK))

    for _ in range(3):
        await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    lead_doc = await get_lead(db, lead_id)
    assert lead_doc["customer_state"]["stage"] == LeadStage.QUALIFIED.value
    deal = await get_deal_for_lead(db, lead_id)
    assert deal.stage == LeadStage.QUALIFIED and deal.units_of_interest == []


async def test_stage_changes_by_the_agent_are_recorded_in_the_history(db):
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))
    await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    events = await db.lead_stage_events.find({"lead_id": ObjectId(lead_id)}).to_list(length=None)
    assert [(e["from_stage"], e["to_stage"]) for e in events] == [("New", "ContactAttempted")]
    assert events[0]["actor"] == "QualificationAgent"
