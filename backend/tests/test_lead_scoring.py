"""Lead Score (FR-LEAD-006) / Win Probability (FR-LEAD-007) — pure
function tests for the deterministic scoring table.
"""
from app.services.lead.schemas import LeadStage
from app.services.lead.scoring import compute_lead_score, compute_win_probability


def test_win_probability_increases_monotonically_through_the_pipeline():
    stages_in_order = [
        LeadStage.NEW, LeadStage.ATTEMPTED_CONTACT, LeadStage.CONNECTED, LeadStage.QUALIFIED,
        LeadStage.SITE_VISIT_SCHEDULED, LeadStage.SITE_VISIT_DONE, LeadStage.NEGOTIATION,
        LeadStage.BOOKED, LeadStage.REGISTERED,
    ]
    values = [compute_win_probability(s) for s in stages_in_order]
    assert values == sorted(values)
    assert values[-1] == 100


def test_win_probability_is_zero_for_lost_regardless_of_feedback():
    assert compute_win_probability(LeadStage.LOST, feedback_interest_level="high") == 0


def test_win_probability_adjusts_for_site_visit_feedback():
    base = compute_win_probability(LeadStage.SITE_VISIT_DONE)
    high = compute_win_probability(LeadStage.SITE_VISIT_DONE, feedback_interest_level="high")
    low = compute_win_probability(LeadStage.SITE_VISIT_DONE, feedback_interest_level="low")
    assert high > base > low
    assert 0 <= low and high <= 100


def test_lead_score_is_zero_for_lost():
    assert compute_lead_score(LeadStage.LOST, has_any_consent=True, has_any_preference=True, pre_lead_count=50) == 0


def test_lead_score_rewards_consent_preferences_and_touchpoints():
    bare = compute_lead_score(LeadStage.CONNECTED, has_any_consent=False, has_any_preference=False, pre_lead_count=0)
    enriched = compute_lead_score(LeadStage.CONNECTED, has_any_consent=True, has_any_preference=True, pre_lead_count=5)
    assert enriched > bare
    assert enriched <= 100


def test_lead_score_never_exceeds_100():
    score = compute_lead_score(LeadStage.REGISTERED, has_any_consent=True, has_any_preference=True, pre_lead_count=100)
    assert score == 100
