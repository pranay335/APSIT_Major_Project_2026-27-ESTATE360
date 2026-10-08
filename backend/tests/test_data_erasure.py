"""NFR-COMP-004: an erasure request anonymises the lead's personal data, withdraws consent, stops all
outreach, keeps the commercial record, and leaves an audit entry that holds no personal data."""
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.channels.schemas import MessageChannel
from app.services.channels.service import ChannelBlockedError, send_message

NOW = datetime(2026, 10, 8, 6, 30, tzinfo=timezone.utc)
NAME, PHONE, EMAIL = "Asha Rao", "+919876543210", "asha.rao@example.com"


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


async def _lead_with_history(db) -> ObjectId:
    lead = await db.leads.insert_one({
        "name": NAME, "phone": PHONE, "email": EMAIL, "raw_inquiry": "Looking for 2BHK near my office at Acme Corp",
        "created_at": NOW, "deleted_at": None,
        "consent": {"call": {"granted": True}, "whatsapp": {"granted": True}, "email": {"granted": True}},
        "customer_state": {"stage": "Qualified", "memory_summary": "Asha works at Acme and has two kids", "objections": ["price"]},
    })
    oid = lead.inserted_id
    await db.pre_leads.insert_one({"lead_id": oid, "name": NAME, "phone": PHONE, "email": EMAIL, "raw_inquiry": "hello", "created_at": NOW})
    await db.conversations.insert_one({"lead_id": oid, "turns": [{"role": "lead", "text": "my number is 9876543210"}], "summary": "Asha", "extracted": {"budget": 1}, "status": "completed"})
    await db.call_records.insert_one({"lead_id": oid, "phone": PHONE, "transcript": [{"role": "user", "text": "I live in Powai"}], "outcome": "completed"})
    await db.outbox.insert_one({"lead_id": oid, "channel": "email", "to": EMAIL, "subject": "Hello Asha", "body": "Hi Asha Rao", "status": "sent", "created_at": NOW})
    await db.escalations.insert_one({"lead_id": oid, "type": "call_failed", "title": f"The call with {NAME} broke down", "reason": "x", "status": "open"})
    await db.call_attempts.insert_one({"lead_id": oid, "to": PHONE, "placed_at": NOW})
    await db.portal_links.insert_one({"lead_id": oid, "token_hash": "h", "purpose": "payment_report"})
    await db.deals.insert_one({"lead_id": oid, "stage": "Qualified", "deal_value": 7_500_000, "units_of_interest": []})
    await db.bookings.insert_one({"lead_id": oid, "total_amount": 7_950_000})
    return oid


async def test_erasing_a_lead_anonymises_identity_and_removes_what_was_said(client, db):
    oid = await _lead_with_history(db)

    r = await client.post(f"/api/v1/leads/{oid}/erase")

    assert r.status_code == 200 and r.json()["already_erased"] is False
    lead = await db.leads.find_one({"_id": oid})
    assert lead["name"] == "Erased lead" and lead["email"] is None and lead["raw_inquiry"] is None
    assert lead["phone"] == f"erased-{oid}" and lead["customer_state"]["memory_summary"] is None
    assert lead["erased_at"] is not None and lead["deleted_at"] is not None
    assert (await db.pre_leads.find_one({"lead_id": oid}))["email"] is None
    conv = await db.conversations.find_one({"lead_id": oid})
    assert conv["turns"] == [] and conv["summary"] is None and conv["extracted"] == {}
    call = await db.call_records.find_one({"lead_id": oid})
    assert call["transcript"] == [] and call["phone"] is None
    mail = await db.outbox.find_one({"lead_id": oid})
    assert mail["body"] == "[erased]" and mail["to"] is None and mail["subject"] is None and mail["status"] == "sent"
    assert NAME not in (await db.escalations.find_one({"lead_id": oid}))["title"]
    assert (await db.call_attempts.find_one({"lead_id": oid}))["to"] is None
    assert await db.portal_links.count_documents({"lead_id": oid}) == 0


async def test_no_trace_of_the_person_is_left_in_any_collection_that_holds_their_data(client, db):
    oid = await _lead_with_history(db)
    await client.post(f"/api/v1/leads/{oid}/erase")
    for collection in ("leads", "pre_leads", "conversations", "call_records", "outbox", "escalations", "call_attempts"):
        text = " ".join(str(d) for d in await db[collection].find({}).to_list(length=None))
        for secret in (NAME, "Asha", EMAIL, PHONE, "9876543210", "Acme", "Powai"):
            assert secret not in text, f"{secret!r} still in {collection}"


async def test_the_commercial_record_is_kept(client, db):
    oid = await _lead_with_history(db)
    await client.post(f"/api/v1/leads/{oid}/erase")
    assert (await db.deals.find_one({"lead_id": oid}))["deal_value"] == 7_500_000
    assert (await db.bookings.find_one({"lead_id": oid}))["total_amount"] == 7_950_000
    assert (await db.leads.find_one({"_id": oid}))["customer_state"]["stage"] == "Qualified"


async def test_consent_is_withdrawn_so_no_message_can_be_sent_afterwards(client, db):
    oid = await _lead_with_history(db)
    await client.post(f"/api/v1/leads/{oid}/erase")
    lead = await db.leads.find_one({"_id": oid})
    assert all(lead["consent"][ch]["granted"] is False for ch in ("call", "whatsapp", "email"))
    with pytest.raises(ChannelBlockedError):
        await send_message(db, str(oid), MessageChannel.EMAIL, subject="Hi", body="Hi", now=NOW)


async def test_an_erased_lead_is_left_alone_by_the_scheduler(client, db):
    oid = await _lead_with_history(db)
    await client.post(f"/api/v1/leads/{oid}/erase")
    live = await db.leads.find({"customer_state.stage": {"$nin": ["Won", "Lost"]}, "deleted_at": None}).to_list(length=None)
    assert oid not in [d["_id"] for d in live]  # the scheduler's own lead query


async def test_the_audit_log_records_the_erasure_without_any_personal_data(client, db):
    oid = await _lead_with_history(db)
    await client.post(f"/api/v1/leads/{oid}/erase")
    entry = await db.governance_audit_log.find_one({"action_type": "data_erasure"})
    assert entry["subject_lead_id"] == str(oid) and entry["decision"] == "Allowed"
    assert NAME not in str(entry) and EMAIL not in str(entry)


async def test_erasing_twice_is_harmless(client, db):
    oid = await _lead_with_history(db)
    first = await client.post(f"/api/v1/leads/{oid}/erase")
    again = await client.post(f"/api/v1/leads/{oid}/erase")
    assert again.status_code == 200 and again.json()["already_erased"] is True
    assert await db.governance_audit_log.count_documents({"action_type": "data_erasure"}) == 1
    assert first.json()["erased_at"] == again.json()["erased_at"]


async def test_a_missing_or_malformed_lead_is_a_404(client):
    for bad in (str(ObjectId()), "not-an-id"):
        r = await client.post(f"/api/v1/leads/{bad}/erase")
        assert r.status_code == 404 and r.json()["detail"]["error"]["code"] == "not_found"
