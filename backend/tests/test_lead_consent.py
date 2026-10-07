"""update_consent() — the real, non-simulated basis for the Governance
Engine's consent_check (FR-GOV-005). Against an in-memory Mongo double,
per Testing_Strategy_V1.md §4.
"""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadCreate
from app.services.lead.service import LeadNotFoundError, create_lead, update_consent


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
        LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=child.id, channel="webform"),
    )
    return lead.id


async def test_new_lead_has_no_consent_granted_by_default(db):
    lead_id = await _make_lead(db)
    doc = await db.leads.find_one({"phone": "+919876543210"})
    assert doc["consent"]["call"]["granted"] is False


async def test_granting_call_consent_sets_granted_and_captured_at(db):
    lead_id = await _make_lead(db)

    updated = await update_consent(
        db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True, method="ivr_opt_in")
    )

    assert updated.consent.call.granted is True
    assert updated.consent.call.captured_at is not None
    assert updated.consent.call.method == "ivr_opt_in"
    # Other channels remain untouched.
    assert updated.consent.whatsapp.granted is False


async def test_revoking_consent_clears_captured_at(db):
    lead_id = await _make_lead(db)
    await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))

    updated = await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=False))

    assert updated.consent.call.granted is False
    assert updated.consent.call.captured_at is None


async def test_update_consent_raises_for_unknown_lead(db):
    with pytest.raises(LeadNotFoundError):
        await update_consent(db, "000000000000000000000000", ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))
