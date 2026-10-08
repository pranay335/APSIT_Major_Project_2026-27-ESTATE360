"""Inbox: phone-call items, the optional decision note, and tolerance of non-inbox documents."""
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.inbox.call_items import raise_call_failed, raise_human_requested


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


async def _lead(db, name="Asha Rao") -> str:
    now = datetime.now(timezone.utc)
    return str((await db.leads.insert_one({"name": name, "phone": "+919876543210", "created_at": now})).inserted_id)


async def test_human_request_names_the_lead_and_is_raised_once_per_call(db):
    lead_id = await _lead(db)
    kwargs = dict(call_ref="CA1", lead_id=lead_id, phone="+919876543210", reason="explicit_request",
                  priority="high", last_words="get me a person")
    item, created = await raise_human_requested(db, **kwargs)
    again, created_again = await raise_human_requested(db, **kwargs)
    assert created is True and created_again is False and again.id == item.id
    assert "Asha Rao" in item.title and item.lead_name == "Asha Rao"
    assert item.type == "call_human_requested" and item.ref_type == "call" and item.ref_id == "CA1"
    assert await db.escalations.count_documents({}) == 1


async def test_unknown_caller_is_shown_by_phone_number_and_a_bad_lead_id_is_ignored(db):
    item, _ = await raise_human_requested(
        db, call_ref="CA2", lead_id="not-an-id", phone="+919000000000", reason="explicit_request",
        priority="normal", last_words=None,
    )
    assert "+919000000000" in item.title and item.lead_id is None
    anon, _ = await raise_call_failed(db, call_ref="ws-1", lead_id=None, phone=None, detail="boom")
    assert anon.title.startswith("The call with A caller") and "boom" in anon.reason


async def test_resolving_a_callback_item_stores_who_and_the_note(client, db):
    item, _ = await raise_call_failed(db, call_ref="CA3", lead_id=None, phone="+919000000000", detail="x")
    r = await client.post(
        f"/api/v1/inbox/{item.id}/resolve", json={"decision": "called_back", "actor": "Manager", "note": "  Left a voicemail  "}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "resolved" and body["resolved_by"] == "Manager"
    assert "called back by Manager" in body["resolution"]
    assert body["resolution_note"] == "Left a voicemail"
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 0}


async def test_a_blank_note_is_not_stored_and_not_needed_closes_the_item(client, db):
    item, _ = await raise_call_failed(db, call_ref="CA4", lead_id=None, phone=None, detail="x")
    r = await client.post(f"/api/v1/inbox/{item.id}/resolve", json={"decision": "not_needed", "note": "   "})
    assert r.status_code == 200 and r.json()["resolution_note"] is None
    assert "no call needed" in r.json()["resolution"].lower()


async def test_an_unknown_decision_is_rejected(client, db):
    item, _ = await raise_call_failed(db, call_ref="CA5", lead_id=None, phone=None, detail="x")
    r = await client.post(f"/api/v1/inbox/{item.id}/resolve", json={"decision": "mark_lost"})
    assert r.status_code == 400


async def test_a_record_that_is_not_an_inbox_item_cannot_break_the_listing_or_the_count(client, db):
    # The voice human-escalation service writes a different shape into the same collection.
    await db.escalations.insert_one({
        "reason": "explicit_request", "status": "transfer_requested", "lead_id": ObjectId(),
        "created_at": datetime.now(timezone.utc),
    })
    await raise_call_failed(db, call_ref="CA6", lead_id=None, phone=None, detail="x")
    listing = await client.get("/api/v1/inbox", params={"status": "all"})
    assert listing.status_code == 200 and [i["type"] for i in listing.json()] == ["call_failed"]
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 1}
