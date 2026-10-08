"""The automated qualification call must ask Twilio to report its final status, so a call nobody
answers reaches the inbox (the status webhook itself is covered in test_call_again.py)."""
from datetime import date, datetime, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.services.agent_runtime.schemas import CallOutcome
from app.services.agent_runtime.service import run_qualification_agent
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadCreate
from app.services.lead.service import create_lead, get_lead, update_consent

WITHIN_HOURS = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)


@pytest.fixture
def db():
    return AsyncMongoMockClient()["estate360_test"]


async def _consented_lead(db) -> str:
    parent = await create_campaign(db, CampaignCreate(type=CampaignType.PARENT, name="P", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)))
    child = await create_campaign(db, CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="C", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)))
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=child.id, channel="webform"))
    await update_consent(db, lead.id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=True))
    return lead.id


async def test_the_automated_call_carries_a_status_callback_for_the_lead(db, monkeypatch):
    for name, value in {
        "estate360_public_url": "https://voice.example.com/", "estate360_telephony_account_sid": "ACtest",
        "estate360_telephony_auth_token": "tok", "estate360_twilio_from_number": "+15550001111",
    }.items():
        monkeypatch.setattr(settings, name, value)
    sent: dict = {}

    class FakeCalls:
        def create(self, **kwargs):
            sent.update(kwargs)
            return object()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.calls = FakeCalls()

    monkeypatch.setattr("twilio.rest.Client", FakeClient)
    lead_id = await _consented_lead(db)

    record = await run_qualification_agent(db, lead_id, now=WITHIN_HOURS)

    assert record.outcome == CallOutcome.IN_PROGRESS
    # the call is out, so the new lead is now "Contact Attempted" on the lead map
    assert (await get_lead(db, lead_id))["customer_state"]["stage"] == "ContactAttempted"
    assert sent["url"] == f"https://voice.example.com/api/v1/voice/twiml?lead_id={lead_id}"
    assert sent["status_callback"] == f"https://voice.example.com/api/v1/voice/status?lead_id={lead_id}"
    assert sent["status_callback_event"] == ["completed"]
