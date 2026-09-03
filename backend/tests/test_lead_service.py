"""Integration-style test for the Lead Service against an in-memory Mongo
double (mongomock-motor) — verifies FR-LEAD-001/002/003 end-to-end without
requiring a real MongoDB instance, per Testing_Strategy_V1.md §4 pattern
(external/infra dependencies mocked for fast, deterministic tests)."""
import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead, list_leads


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["nexus_test"]


async def test_create_lead_creates_new_lead_and_pre_lead(db):
    payload = LeadCreate(
        name="Ravi Sharma",
        phone="9876543210",
        email="ravi@example.com",
        campaign_id="camp-instagram-ads",
        channel="webform",
        raw_inquiry="Looking for a 2BHK under 80L in Andheri",
    )

    result = await create_lead(db, payload)

    assert result.deduplicated is False
    assert result.phone == "+919876543210"
    assert result.customer_state.stage.value == "New"

    lead_count = await db.leads.count_documents({})
    pre_lead_count = await db.pre_leads.count_documents({})
    assert lead_count == 1
    assert pre_lead_count == 1


async def test_create_lead_dedupes_on_repeat_contact_same_phone(db):
    first = LeadCreate(
        name="Ravi Sharma",
        phone="9876543210",
        campaign_id="camp-instagram-ads",
        channel="webform",
    )
    await create_lead(db, first)

    # Same phone, different channel/campaign — VD's own worked example
    # (Ravi contacts via Instagram, then again via 99acres).
    second = LeadCreate(
        name="Ravi Sharma",
        phone="+91 98765 43210",
        campaign_id="camp-99acres",
        channel="portal",
    )
    result = await create_lead(db, second)

    assert result.deduplicated is True

    lead_count = await db.leads.count_documents({})
    pre_lead_count = await db.pre_leads.count_documents({})
    assert lead_count == 1, "must not create a duplicate Lead (FR-LEAD-001)"
    assert pre_lead_count == 2, "must create a second Pre-Lead touchpoint (FR-LEAD-003)"


async def test_list_leads_returns_all_created_leads(db):
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id="c1", channel="webform"))
    await create_lead(db, LeadCreate(name="B", phone="9222222222", campaign_id="c1", channel="webform"))

    docs = await list_leads(db)

    assert {d["name"] for d in docs} == {"A", "B"}


async def test_list_leads_filters_by_stage(db):
    await create_lead(db, LeadCreate(name="A", phone="9111111111", campaign_id="c1", channel="webform"))

    matching = await list_leads(db, stage="New")
    non_matching = await list_leads(db, stage="Booked")

    assert len(matching) == 1
    assert len(non_matching) == 0
