"""The journey view the CRM draws on a lead's page: shortlist emailed -> home chosen (and how) -> confirmation call ->
quotation -> site visit. Walks one lead through the real flow and checks every step's status as it advances."""
from datetime import datetime, timezone

from bson import ObjectId

from app.core.config import settings

from tests.test_quotation_agent import _confirm, client, db  # noqa: F401  (fixtures + helper)
from tests.test_quote_first_journey import _choose_home_from_email
from tests.test_visit_agent import _qualified, _tick

NOW = datetime(2026, 11, 5, 6, 30, tzinfo=timezone.utc)


async def _journey(client, lead_id) -> dict:
    r = await client.get(f"/api/v1/leads/{lead_id}/journey")
    assert r.status_code == 200, r.text
    body = r.json()
    return {"current": body["current"], **{s["key"]: s for s in body["steps"]}, "_raw": body}


async def test_an_unknown_or_malformed_lead_is_a_404(client):
    assert (await client.get(f"/api/v1/leads/{ObjectId()}/journey")).status_code == 404
    assert (await client.get("/api/v1/leads/not-an-id/journey")).status_code == 404


async def test_the_journey_advances_step_by_step_as_the_lead_moves(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="asha@example.com", units=2)

    j = await _journey(client, lead_id)
    assert [s["key"] for s in j["_raw"]["steps"]] == ["shortlist", "selection", "call", "quotation", "visit", "final"]
    assert j["shortlist"]["status"] == "done" and "2 homes" in j["shortlist"]["detail"] and "asha@example.com" in j["shortlist"]["detail"]
    assert j["selection"]["status"] == "waiting" and "email link or the confirmation call" in j["selection"]["detail"]
    assert j["quotation"]["status"] == "pending" and j["visit"]["status"] == "pending"
    assert j["current"] == "selection"

    await _choose_home_from_email(client, db, lead_id)
    j = await _journey(client, lead_id)
    assert j["selection"]["status"] == "done" and j["selection"]["source"] == "email"
    assert "chosen via the email link" in j["selection"]["detail"] and j["selection"]["project"] == "Sky Gardens"
    assert j["call"]["status"] == "skipped" and j["current"] == "quotation"

    await _tick(db)                                          # the quotation is drafted and held for a person
    j = await _journey(client, lead_id)
    assert j["quotation"]["status"] == "waiting" and "confirms it in the Inbox" in j["quotation"]["detail"]
    assert j["quotation"]["total"] and j["current"] == "quotation"

    assert (await _confirm(client, lead_id)).status_code == 200
    j = await _journey(client, lead_id)
    assert j["quotation"]["status"] == "done" and "waiting for the lead's approval" in j["quotation"]["detail"]
    assert j["visit"]["detail"] == "About to be offered" and j["current"] == "visit"

    await _tick(db)                                          # the visit options go out
    j = await _journey(client, lead_id)
    assert j["visit"]["status"] == "active" and "Time options sent" in j["visit"]["detail"]


async def test_a_lead_with_no_email_address_is_shown_as_skipped_not_stuck(client, db):
    lead_id, _ = await _qualified(client)                    # call + whatsapp consent only, no email on file
    j = await _journey(client, lead_id)
    assert j["shortlist"]["status"] == "skipped" and "No email address" in j["shortlist"]["detail"]


async def test_how_the_choice_was_made_is_recorded_for_a_call_and_for_a_person(client, db):
    from app.services.deal.service import select_unit

    lead_id, units = await _qualified(client, units=2)
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), units[0], actor="VoiceAgent")
    assert (await _journey(client, lead_id))["selection"]["source"] == "call"
    await select_unit(db, str(deal["_id"]), units[1], actor="Manual")
    j = await _journey(client, lead_id)
    assert j["selection"]["source"] == "manual" and "a team member" in j["selection"]["detail"]


async def test_the_call_step_reports_each_state_of_the_confirmation_call(client, db, monkeypatch):
    monkeypatch.setattr(settings, "estate360_property_call_enabled", True)
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="asha@example.com")
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    assert (await _journey(client, lead_id))["call"]["status"] == "pending"

    base = {"lead_id": ObjectId(lead_id), "deal_id": deal["_id"], "created_at": NOW, "last_call_at": NOW}
    doc = (await db.property_calls.insert_one({**base, "status": "calling", "attempts": 1, "last_status": "no-answer"})).inserted_id
    call = (await _journey(client, lead_id))["call"]
    assert call["status"] == "active" and call["detail"] == "Call 1 of 3 — no-answer" and call["max_attempts"] == 3

    await db.property_calls.update_one({"_id": doc}, {"$set": {"status": "fallback", "reason": "3 calls without a choice"}})
    assert (await _journey(client, lead_id))["call"]["status"] == "failed"

    await db.property_calls.update_one({"_id": doc}, {"$set": {"status": "done", "outcome": "selected"}})
    call = (await _journey(client, lead_id))["call"]
    assert call["status"] == "done" and "confirmed their home on the call" in call["detail"]
