"""Explainable Lead Score / Win Probability: hidden until first contact, the
factor lists sum to the stored scores, and conversation intent feeds both."""
import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.lead.schemas import LeadStage
from app.services.lead.scoring import (
    compute_lead_score,
    compute_win_probability,
    lead_score_factors,
    scores_unlocked,
    win_probability_factors,
)


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _lead(client) -> str:
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01",
    })
    lead = await client.post("/api/v1/leads", json={"name": "Asha", "phone": "9876543210", "campaign_id": c.json()["id"], "channel": "webform"})
    return lead.json()["id"]


# --- pure functions -------------------------------------------------------

@pytest.mark.parametrize("stage", list(LeadStage))
def test_factor_lists_sum_to_the_computed_scores(stage):
    kw = dict(has_any_consent=True, has_any_preference=True, pre_lead_count=3, intent="interested")
    assert max(0, min(100, sum(f["points"] for f in lead_score_factors(stage, **kw)))) == compute_lead_score(stage, **kw)
    assert max(0, min(100, sum(f["points"] for f in win_probability_factors(stage, "high", "interested")))) == compute_win_probability(
        stage, "high", "interested"
    )


def test_scores_are_locked_only_before_first_contact():
    locked = {s for s in LeadStage if not scores_unlocked(s)}
    assert locked == {LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED}


def test_conversation_intent_moves_both_scores():
    kw = dict(has_any_consent=True, has_any_preference=True, pre_lead_count=1)
    stage = LeadStage.CONTACTED
    assert compute_lead_score(stage, intent="interested", **kw) > compute_lead_score(stage, intent=None, **kw)
    assert compute_win_probability(stage, None, "interested") > compute_win_probability(stage)
    assert compute_win_probability(stage, None, "not_interested") < compute_win_probability(stage)


def test_lost_is_always_zero_even_with_positive_signals():
    assert compute_lead_score(LeadStage.LOST, has_any_consent=True, has_any_preference=True, pre_lead_count=9, intent="interested") == 0
    assert compute_win_probability(LeadStage.LOST, "high", "interested") == 0


# --- API ------------------------------------------------------------------

async def test_breakdown_is_hidden_for_a_brand_new_lead(client):
    lead_id = await _lead(client)
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["scores_unlocked"] is False
    body = (await client.get(f"/api/v1/leads/{lead_id}/score-breakdown")).json()
    assert body["unlocked"] is False and body["lead_score"] is None and body["win_probability"] is None
    assert body["lead_factors"] == [] and "first contact" in body["hidden_reason"]


async def test_breakdown_unlocks_after_contact_and_matches_stored_scores(client):
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": True})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"location_preference": "Thane"})
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Contacted", "actor": "t"})

    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    body = (await client.get(f"/api/v1/leads/{lead_id}/score-breakdown")).json()
    assert lead["scores_unlocked"] is True and body["unlocked"] is True
    assert sum(f["points"] for f in body["lead_factors"]) == body["lead_score"]
    assert sum(f["points"] for f in body["win_factors"]) == body["win_probability"]
    by_key = {f["key"]: f for f in body["lead_factors"]}
    assert by_key["stage"]["points"] == 30
    assert by_key["consent"]["points"] == 10 and by_key["preferences"]["points"] == 10
    assert all(f["detail"] for f in body["lead_factors"] + body["win_factors"])


async def test_unknown_lead_breakdown_is_404(client):
    assert (await client.get("/api/v1/leads/64b000000000000000000000/score-breakdown")).status_code == 404


async def test_site_visit_interest_survives_later_recomputes(client):
    """The interest adjustment used to vanish on the next recompute."""
    from app.services.lead.service import recompute_scores

    lead_id = await _lead(client)
    db = app.dependency_overrides[mongo.get_db]()
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Contacted", "actor": "t"})
    await recompute_scores(db, lead_id, feedback_interest_level="high")
    with_interest = (await db.leads.find_one({}))["win_probability"]
    await recompute_scores(db, lead_id)  # no feedback passed this time
    assert (await db.leads.find_one({}))["win_probability"] == with_interest
