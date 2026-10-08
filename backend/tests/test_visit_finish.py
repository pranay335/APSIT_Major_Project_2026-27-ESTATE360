"""Finishing a site visit by hand: re-ask the lead for feedback, enter it for them, decide without it,
and settle a lukewarm or disagreeing visit — the manual twins of the lead's link and the Inbox."""
import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm

from tests.test_visit_agent import _booked_visit, _review, _stage


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


async def _visit(client, visit_id):
    return (await client.get(f"/api/v1/site-visits/{visit_id}")).json()


async def test_the_feedback_request_can_be_sent_again_and_needs_the_site_head_review_first(client, db):
    lead_id, _, visit_id, _ = await _booked_visit(client, db)
    early = await client.post(f"/api/v1/site-visits/{visit_id}/request-feedback")
    assert early.status_code == 409 and "site head's review first" in early.json()["detail"]["error"]["message"]

    await _review(client, visit_id)
    before = len(await _links(client, lead_id))
    again = await client.post(f"/api/v1/site-visits/{visit_id}/request-feedback")
    assert again.status_code == 200 and again.json() == {"sent": True}
    assert len(await _links(client, lead_id)) == before + 1


async def _links(client, lead_id):
    return [m for m in (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json() if "/p/" in m["body"] and "feedback" in m["body"]]


async def test_staff_can_enter_the_leads_feedback_and_the_visit_completes(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "loved", unit=units[0])

    r = await client.post(f"/api/v1/site-visits/{visit_id}/lead-feedback", json={"rating": 5, "intent": "yes", "liked_unit_id": units[0], "comments": "Told us on the phone"})

    assert r.status_code == 201 and r.json()["status"] == "completed"
    assert r.json()["lead_feedback"]["comments"] == "Told us on the phone"
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    again = await client.post(f"/api/v1/site-visits/{visit_id}/lead-feedback", json={"rating": 3, "intent": "no"})
    assert again.status_code == 409  # only once


async def test_lead_feedback_is_validated(client, db):
    _, _, visit_id, _ = await _booked_visit(client, db)
    assert (await client.post(f"/api/v1/site-visits/{visit_id}/lead-feedback", json={"rating": 9, "intent": "yes"})).status_code == 422
    assert (await client.post(f"/api/v1/site-visits/{visit_id}/lead-feedback", json={"rating": 4, "intent": "perhaps"})).status_code == 422


async def test_a_person_can_stop_waiting_and_decide_on_the_site_heads_review_alone(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "loved", unit=units[0])
    assert (await _visit(client, visit_id))["status"] == "awaiting_lead"

    r = await client.post(f"/api/v1/site-visits/{visit_id}/decide-now")

    assert r.status_code == 200 and r.json()["status"] == "completed" and r.json()["evaluation"]["method"] == "site_head_only"
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    assert (await client.post(f"/api/v1/site-visits/{visit_id}/decide-now")).status_code in (200, 409)


async def test_deciding_early_needs_a_review_first(client, db):
    _, _, visit_id, _ = await _booked_visit(client, db)
    r = await client.post(f"/api/v1/site-visits/{visit_id}/decide-now")
    assert r.status_code == 409


async def test_a_lukewarm_visit_is_settled_from_the_panel_and_the_inbox_item_closes(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "neutral", unit=units[0])
    await client.post(f"/api/v1/site-visits/{visit_id}/lead-feedback", json={"rating": 3, "intent": "maybe", "liked_unit_id": units[0]})
    assert (await _visit(client, visit_id))["status"] == "needs_decision"
    assert [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "visit_reviews_conflict"]

    r = await client.post(f"/api/v1/site-visits/{visit_id}/decide", json={"decision": "positive"})

    assert r.status_code == 200
    assert (await _visit(client, visit_id))["status"] == "completed"
    assert not [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == "visit_reviews_conflict"]
    assert await _stage(client, lead_id) == "SiteVisitCompleted"


async def test_deciding_a_visit_that_is_not_waiting_is_refused(client, db):
    _, _, visit_id, _ = await _booked_visit(client, db)
    r = await client.post(f"/api/v1/site-visits/{visit_id}/decide", json={"decision": "positive"})
    assert r.status_code == 409
