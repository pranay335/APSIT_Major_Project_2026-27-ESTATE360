"""Central Agent Runtime — first slice (Project_Plan_V1.md Sprint 5): a
mocked Qualification Agent whose Governance checkpoint is real. Mirrors
the test style of test_governance_service.py (in-memory Mongo double,
injected `now` for deterministic calling-hours checks).
"""
from datetime import date, datetime, timezone

import pytest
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
from app.services.governance.schemas import Decision
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadCreate, LeadStage
from app.services.lead.service import LeadNotFoundError, create_lead, get_lead, update_consent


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
    """Booked/Registered/Lost leads are past qualification — this slice has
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
    assert lead_doc["customer_state"]["stage"] == LeadStage.ATTEMPTED_CONTACT.value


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
