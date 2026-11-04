"""The step between the shortlist email and the quotation: right after a qualification call the lead is emailed their
shortlist and then rung to say WHICH home they want. Three things that used to go wrong around it:

  * the end-of-call code dialled 5 minutes later whatever the feature flag, consent or kill switch said;
  * the end-of-call code booked a site visit from any weekday the caller mentioned - two days out, for a made-up
    property - and jumped the lead's stage past selection and quotation;
  * "send me the brochure" mailed a hard-coded demo brochure straight to the lead, or to a hard-coded Gmail address
    when the caller was unknown, with no consent check.
"""
import asyncio

from bson import ObjectId

from app.core.config import settings
from app.services.agent_runtime.schemas import CallOutcome
from app.services.voice import persistence as persistence_module
from app.services.voice.persistence import VoicePersistenceService
from app.services.voice.state import ConversationState

from tests.test_qualified_email import _add_matching_unit, _lead, client, db  # noqa: F401  (fixtures + helpers)


def _state(lead_id, **over):
    state = ConversationState(session_id="call-1", lead_id=lead_id)
    state.configuration, state.location, state.budget_max, state.timeline = "2BHK", "Thane", 9_500_000.0, "within 3 months"
    for key, value in over.items():
        setattr(state, key, value)
    return state


async def _end_call(db, lead_id, **over):
    persistence = VoicePersistenceService(db=db)
    await persistence.start_call(call_id="call-1", lead_id=lead_id, phone="+919872000001")
    await persistence.complete_call(call_id="call-1", state=_state(lead_id, **over), outcome=CallOutcome.COMPLETED)
    await asyncio.sleep(0.05)  # let the follow-up task the call end starts run


async def _stage(db, lead_id):
    return (await db.leads.find_one({"_id": ObjectId(lead_id)}))["customer_state"]["stage"]


# ─── the shortlist email, then a guarded call ───────────────────────────────────────────────────────────────

async def test_a_call_that_qualifies_the_lead_emails_the_shortlist_and_then_asks_the_call_service(client, db, monkeypatch):
    rang = []

    async def fake_run_autonomous(db_, lead_id, **kw):
        rang.append(lead_id)
        from app.services.property_call.service import Step
        return Step("property_call_placed", hold=True)

    monkeypatch.setattr("app.services.property_call.service.run_autonomous", fake_run_autonomous)
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    await _add_matching_unit(client)

    await _end_call(db, lead_id)

    assert await _stage(db, lead_id) == "Qualified"
    mail = await db.outbox.find_one({"lead_id": ObjectId(lead_id), "related.purpose": "qualified_matches"})
    assert mail, "the shortlist email goes out first"
    assert rang == [lead_id], "then, and only then, the call service decides whether to ring"


async def test_no_call_is_dialled_when_the_feature_is_off_even_right_after_a_qualification_call(client, db, monkeypatch):
    """The old timer dialled regardless. Now the property-call flag decides, with consent, DNC and hours behind it."""
    dialled = []

    async def fake_place(*a, **kw):
        dialled.append(kw)
        return {"call_sid": "CAx"}

    monkeypatch.setattr("app.services.voice.outbound.place_ai_call", fake_place)
    monkeypatch.setattr(settings, "estate360_property_call_enabled", False)
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    await _add_matching_unit(client)

    await _end_call(db, lead_id)

    assert await _stage(db, lead_id) == "Qualified" and dialled == []


async def test_the_follow_up_failing_never_breaks_the_end_of_the_call(client, db, monkeypatch):
    async def boom(*a, **kw):
        raise RuntimeError("telephony is down")

    monkeypatch.setattr("app.services.property_call.service.run_autonomous", boom)
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    await _add_matching_unit(client)
    await _end_call(db, lead_id)
    assert await _stage(db, lead_id) == "Qualified"
    assert await persistence_module._ring_about_shortlist(db, lead_id) is None  # swallowed, logged


# ─── a call never books a visit ─────────────────────────────────────────────────────────────────────────────

async def test_a_visit_day_mentioned_on_a_call_never_books_a_visit_or_moves_the_stage(client, db):
    """It used to insert a visit two days out for 'Estate360 Sea Breeze' and jump the lead to SiteVisitScheduled."""
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": "Qualified"}})

    await _end_call(db, lead_id, site_visit_date="Saturday", site_visit_time="11 AM", site_visit_status="booked", goal="site_visit")

    assert await db.site_visits.count_documents({}) == 0
    assert await _stage(db, lead_id) == "Qualified"


# ─── "send me the brochure" is governed ──────────────────────────────────────────────────────────────────────

async def test_the_voice_brochure_request_goes_through_the_governed_email_not_a_hardcoded_address():
    import inspect

    from app.api.v1 import voice

    source = inspect.getsource(voice)
    assert "send_brochure_collateral" not in source
    assert "estate360.connect@gmail.com" not in source
    assert "send_qualified_email" in source
