"""'Call again': placing an AI call from the inbox, and Twilio's status webhook for calls that never connect."""
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.inbox.call_items import raise_call_failed
from app.services.voice import outbound
from app.services.voice.security import compute_twilio_signature

UTC = timezone.utc
NOON_IST = datetime(2026, 10, 8, 6, 30, tzinfo=UTC)
LATE_IST = datetime(2026, 10, 8, 18, 0, tzinfo=UTC)  # 23:30 IST
TOKEN = "test-auth-token"


@pytest.fixture
async def client(monkeypatch):
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    monkeypatch.setattr(mongo, "get_db", lambda: test_db)  # for code that looks it up directly (webhooks)
    for name, value in {
        "estate360_telephony_account_sid": "ACtest", "estate360_telephony_auth_token": TOKEN,
        "estate360_twilio_from_number": "+15550001111", "estate360_public_url": "https://voice.example.com/",
        "estate360_call_again_cooldown_seconds": 60,
        "estate360_governance_calling_hour_start": 0, "estate360_governance_calling_hour_end": 24,
        "estate360_app_env": "dev",
    }.items():
        monkeypatch.setattr(settings, name, value)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


@pytest.fixture
def twilio(monkeypatch):
    calls: list[dict] = []

    async def fake(data):
        calls.append(data)
        return {"sid": f"CAnew{len(calls)}"}

    monkeypatch.setattr(outbound, "_twilio_create_call", fake)
    return calls


async def _lead(db, *, consent=True, stage="New") -> str:
    doc = {"name": "Asha Rao", "phone": "+919876543210", "created_at": NOON_IST,
           "customer_state": {"stage": stage},
           "consent": {"call": {"granted": True}} if consent else {}}
    return str((await db.leads.insert_one(doc)).inserted_id)


async def _failed_item(db, lead_id):
    item, _ = await raise_call_failed(db, call_ref="CAold", lead_id=lead_id, phone=None, detail="boom")
    return item


def _resolve(client, item, decision="call_again"):
    return client.post(f"/api/v1/inbox/{item.id}/resolve", json={"decision": decision, "actor": "Manager"})


# --- the button ----------------------------------------------------------------------------------

async def test_a_failed_call_item_for_a_known_lead_offers_call_again_first(db):
    item = await _failed_item(db, await _lead(db))
    assert [o.key for o in item.options] == ["call_again", "called_back", "not_needed"]
    assert item.options[0].style == "primary"


async def test_an_item_with_no_known_lead_has_no_call_again(db):
    item, _ = await raise_call_failed(db, call_ref="CAx", lead_id=None, phone="+919000000000", detail="boom")
    ghost, _ = await raise_call_failed(db, call_ref="CAy", lead_id=str(ObjectId()), phone=None, detail="boom")
    assert "call_again" not in [o.key for o in item.options]
    assert "call_again" not in [o.key for o in ghost.options]  # the lead record is gone


async def test_call_again_dials_the_lead_with_callbacks_and_closes_the_item(client, db, twilio):
    lead_id = await _lead(db)
    item = await _failed_item(db, lead_id)
    r = await _resolve(client, item)
    assert r.status_code == 200 and r.json()["status"] == "resolved"
    assert "CAnew1" in r.json()["resolution"]
    (sent,) = twilio
    assert sent["To"] == "+919876543210" and sent["From"] == "+15550001111"
    assert sent["Url"] == f"https://voice.example.com/api/v1/voice/twiml?lead_id={lead_id}"
    assert sent["StatusCallback"] == f"https://voice.example.com/api/v1/voice/status?lead_id={lead_id}"
    assert await db.call_attempts.count_documents({"lead_id": ObjectId(lead_id)}) == 1


async def test_a_lead_without_call_consent_is_blocked_and_the_item_stays_open(client, db, twilio):
    item = await _failed_item(db, await _lead(db, consent=False))
    r = await _resolve(client, item)
    assert r.status_code == 423 and r.json()["detail"]["error"]["code"] == "governance_blocked"
    assert "consent" in r.json()["detail"]["error"]["message"].lower()
    assert twilio == []
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 1}


async def test_calls_are_refused_outside_calling_hours(db, twilio, monkeypatch):
    monkeypatch.setattr(settings, "estate360_governance_calling_hour_start", 9)
    monkeypatch.setattr(settings, "estate360_governance_calling_hour_end", 21)
    with pytest.raises(outbound.CallBlockedError, match="outside"):
        await outbound.place_ai_call(db, await _lead(db), now=LATE_IST)
    assert twilio == []


async def test_missing_setup_is_reported_not_attempted(client, db, twilio, monkeypatch):
    monkeypatch.setattr(settings, "estate360_public_url", "")
    item = await _failed_item(db, await _lead(db))
    r = await _resolve(client, item)
    assert r.status_code == 503 and r.json()["detail"]["error"]["code"] == "voice_not_configured"
    assert "ESTATE360_PUBLIC_URL" in r.json()["detail"]["error"]["message"]
    assert twilio == [] and (await client.get("/api/v1/inbox/count")).json() == {"open": 1}


async def test_a_second_call_inside_the_cooldown_is_refused(db, twilio):
    lead_id = await _lead(db)
    await outbound.place_ai_call(db, lead_id, now=NOON_IST)
    with pytest.raises(outbound.CallTooSoonError):
        await outbound.place_ai_call(db, lead_id, now=NOON_IST + timedelta(seconds=30))
    await outbound.place_ai_call(db, lead_id, now=NOON_IST + timedelta(seconds=61))
    assert len(twilio) == 2


async def test_a_twilio_refusal_is_shown_and_keeps_the_item_open(client, db, monkeypatch):
    async def refuse(data):
        raise outbound.TwilioRejectedError("Twilio refused the call: The number is unverified")

    monkeypatch.setattr(outbound, "_twilio_create_call", refuse)
    item = await _failed_item(db, await _lead(db))
    r = await _resolve(client, item)
    assert r.status_code == 502 and "unverified" in r.json()["detail"]["error"]["message"]
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 1}
    assert await db.call_attempts.count_documents({}) == 0  # a refused call is not an attempt


# --- a placed call moves a new lead to "Contact Attempted" --------------------------------------------

async def _stage(db, lead_id):
    return (await db.leads.find_one({"_id": ObjectId(lead_id)}))["customer_state"]["stage"]


async def test_placing_a_call_moves_a_new_lead_to_contact_attempted_and_records_it(db, twilio):
    lead_id = await _lead(db, stage="New")
    await outbound.place_ai_call(db, lead_id, actor="Manager", now=NOON_IST)
    assert await _stage(db, lead_id) == "ContactAttempted"
    (event,) = await db.lead_stage_events.find({"lead_id": ObjectId(lead_id)}).to_list(length=None)
    assert event["to_stage"] == "ContactAttempted" and event["actor"] == "Manager"


@pytest.mark.parametrize("stage", ["Contacted", "Qualified", "Nurturing"])
async def test_a_lead_further_along_keeps_its_stage_when_called_again(db, twilio, stage):
    lead_id = await _lead(db, stage=stage)
    await outbound.place_ai_call(db, lead_id, now=NOON_IST)
    assert await _stage(db, lead_id) == stage


async def test_a_blocked_call_leaves_the_lead_in_new(client, db, twilio):
    lead_id = await _lead(db, consent=False, stage="New")
    assert (await client.post(f"/api/v1/voice/leads/{lead_id}/call")).status_code == 423
    assert await _stage(db, lead_id) == "New"


async def test_a_stage_problem_after_the_call_is_out_does_not_fail_the_call(db, twilio, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("db hiccup")

    monkeypatch.setattr(outbound, "set_lead_stage", boom)
    placed = await outbound.place_ai_call(db, await _lead(db), now=NOON_IST)
    assert placed["call_sid"] == "CAnew1"


# --- the lead page's button -------------------------------------------------------------------------

async def test_the_lead_page_button_places_the_same_governed_call(client, db, twilio):
    lead_id = await _lead(db)
    r = await client.post(f"/api/v1/voice/leads/{lead_id}/call")
    assert r.status_code == 200
    assert r.json() == {"call_sid": "CAnew1", "to": "+919876543210"}
    (sent,) = twilio
    assert sent["StatusCallback"] == f"https://voice.example.com/api/v1/voice/status?lead_id={lead_id}"
    assert await db.call_attempts.count_documents({"lead_id": ObjectId(lead_id)}) == 1


async def test_the_lead_page_button_reports_why_a_call_is_blocked(client, db, twilio):
    r = await client.post(f"/api/v1/voice/leads/{await _lead(db, consent=False)}/call")
    assert r.status_code == 423
    assert r.json()["detail"]["error"]["code"] == "governance_blocked"
    assert "consent" in r.json()["detail"]["error"]["message"].lower() and twilio == []


async def test_the_lead_page_button_refuses_a_second_click_inside_the_cooldown(client, db, twilio):
    lead_id = await _lead(db)
    assert (await client.post(f"/api/v1/voice/leads/{lead_id}/call")).status_code == 200
    again = await client.post(f"/api/v1/voice/leads/{lead_id}/call")
    assert again.status_code == 429 and again.json()["detail"]["error"]["code"] == "call_too_soon"
    assert len(twilio) == 1


async def test_the_lead_page_button_handles_a_missing_lead_and_missing_setup(client, db, twilio, monkeypatch):
    gone = await client.post(f"/api/v1/voice/leads/{ObjectId()}/call")
    assert gone.status_code == 400 and gone.json()["detail"]["error"]["code"] == "lead_not_callable"
    monkeypatch.setattr(settings, "estate360_public_url", "")
    unset = await client.post(f"/api/v1/voice/leads/{await _lead(db)}/call")
    assert unset.status_code == 503 and "ESTATE360_PUBLIC_URL" in unset.json()["detail"]["error"]["message"]


# --- Twilio's status webhook -----------------------------------------------------------------------

async def _status(client, lead_id, form, *, sign=True):
    url = f"http://test/api/v1/voice/status?lead_id={lead_id}"
    headers = {"X-Twilio-Signature": compute_twilio_signature(url, form, TOKEN)} if sign else {"X-Twilio-Signature": "bad"}
    return await client.post(url, data=form, headers=headers)


async def test_a_call_nobody_answered_becomes_an_inbox_item_naming_the_lead(client, db):
    lead_id = await _lead(db)
    form = {"CallSid": "CA900", "CallStatus": "no-answer", "To": "+919876543210"}
    assert (await _status(client, lead_id, form)).status_code == 204
    (item,) = (await client.get("/api/v1/inbox")).json()
    assert item["type"] == "call_failed" and item["lead_id"] == lead_id and item["ref_id"] == "CA900"
    assert item["title"] == "The call with Asha Rao was not answered"
    assert "no-answer" in item["reason"] and item["options"][0]["key"] == "call_again"
    await _status(client, lead_id, form)  # Twilio retries webhooks
    assert len((await client.get("/api/v1/inbox")).json()) == 1


async def test_a_failed_call_shows_twilios_error_code_and_message(client, db):
    lead_id = await _lead(db)
    form = {"CallSid": "CA901", "CallStatus": "failed", "To": "+919876543210",
            "ErrorCode": "30003", "ErrorMessage": "Unreachable destination handset"}
    await _status(client, lead_id, form)
    (item,) = (await client.get("/api/v1/inbox")).json()
    assert "30003" in item["reason"] and "Unreachable destination handset" in item["reason"]


async def test_a_call_that_connects_for_a_few_seconds_is_treated_as_not_answered(client, db):
    # Carrier voicemail answers at once, so Twilio calls it "completed", not "no-answer".
    lead_id = await _lead(db)
    form = {"CallSid": "CA910", "CallStatus": "completed", "CallDuration": "14", "To": "+919876543210"}
    assert (await _status(client, lead_id, form)).status_code == 204
    (item,) = (await client.get("/api/v1/inbox")).json()
    assert "probably not answered" in item["title"] and "lasted 14s" in item["reason"]
    assert item["lead_id"] == lead_id and item["options"][0]["key"] == "call_again"


async def test_a_real_conversation_is_not_flagged(client, db):
    lead_id = await _lead(db)
    await _status(client, lead_id, {"CallSid": "CA911", "CallStatus": "completed", "CallDuration": "95", "To": "+919876543210"})
    await _status(client, lead_id, {"CallSid": "CA912", "CallStatus": "completed", "To": "+919876543210"})  # no duration given
    assert (await client.get("/api/v1/inbox")).json() == []


@pytest.mark.parametrize("status", ["completed", "ringing", "in-progress"])
async def test_calls_that_connected_or_are_still_going_raise_nothing(client, db, status):
    lead_id = await _lead(db)
    await _status(client, lead_id, {"CallSid": "CA902", "CallStatus": status, "To": "+919876543210"})
    assert (await client.get("/api/v1/inbox")).json() == []


async def test_a_forged_status_callback_is_rejected(client, db):
    lead_id = await _lead(db)
    r = await _status(client, lead_id, {"CallSid": "CA903", "CallStatus": "failed"}, sign=False)
    assert r.status_code == 403
    assert (await client.get("/api/v1/inbox")).json() == []
