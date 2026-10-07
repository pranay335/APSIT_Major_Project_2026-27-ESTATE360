"""Tests for Property Recommendation Service and Domain Models.
Phase 11 — Verifies deterministic scoring, ranking algorithms, budget boundaries,
top-N limits, factuality validation, and empty-candidate handling.
"""
import pytest

from app.services.property_recommendation.models import (
    PropertyRecommendationResult,
    RecommendationRequest,
    RecommendedProperty,
)
from app.services.property_recommendation.service import (
    PropertyRecommendationService,
    score_candidate,
    validate_factual_integrity,
)
from app.services.property_search.models import PropertySummary


def _sample_property(
    property_id="p1",
    project_name="Estate360 Grandeur",
    location="Thane West",
    configuration="3BHK",
    price=18000000.0,
    status="Available",
    carpet_area=950.0,
    amenities=None,
) -> PropertySummary:
    return PropertySummary(
        property_id=property_id,
        unit_id=property_id,
        project_name=project_name,
        location=location,
        configuration=configuration,
        price=price,
        status=status,
        carpet_area=carpet_area,
        amenities=amenities or ["Gym", "Pool"],
    )


# ─── Model Validation Tests ──────────────────────────────────────────────────

def test_recommendation_request_limit_clamping():
    """Verify recommendation request limit is clamped to [1, 5] with default of 3."""
    req_default = RecommendationRequest()
    assert req_default.limit == 3

    req_high = RecommendationRequest(limit=20)
    assert req_high.limit == 5

    req_low = RecommendationRequest(limit=-2)
    assert req_low.limit == 1

    req_none = RecommendationRequest(limit=None)
    assert req_none.limit == 3


def test_recommended_property_serialization():
    """Verify RecommendedProperty models serialize correctly."""
    rec = RecommendedProperty(
        property_id="p1",
        project_name="Estate360 Grandeur",
        location="Thane",
        configuration="3BHK",
        price=18000000.0,
        score=95.0,
        score_breakdown={"configuration": 35.0, "budget": 35.0, "location": 20.0, "attributes": 5.0},
        match_reasons=["Matches 3BHK", "Within budget"],
    )
    data = rec.model_dump()
    assert data["property_id"] == "p1"
    assert data["score"] == 95.0
    assert data["score_breakdown"]["configuration"] == 35.0
    assert len(data["match_reasons"]) == 2


# ─── Deterministic Scoring Unit Tests ────────────────────────────────────────

def test_configuration_scoring_exact_match():
    """Verify exact configuration match gets maximum configuration points."""
    req = RecommendationRequest(configuration="3BHK")
    p_match = _sample_property(configuration="3BHK")
    p_diff = _sample_property(configuration="2BHK")

    score_match, breakdown_match, reasons_match = score_candidate(p_match, req)
    score_diff, breakdown_diff, reasons_diff = score_candidate(p_diff, req)

    assert breakdown_match["configuration"] == 35.0
    assert any("Matches your exact 3BHK" in r for r in reasons_match)
    assert breakdown_diff["configuration"] == 0.0


def test_budget_scoring_within_and_comfortable():
    """Verify properties comfortably within budget receive maximum points."""
    # Max budget: 2 Crore (20,000,000)
    req = RecommendationRequest(budget_max=20000000.0)

    # 1.6 Cr is comfortably below 2 Cr (<= 90%)
    p_comfortable = _sample_property(price=16000000.0)
    _, breakdown_comf, reasons_comf = score_candidate(p_comfortable, req)
    assert breakdown_comf["budget"] == 35.0
    assert any("Comfortably below your maximum budget" in r for r in reasons_comf)

    # 1.95 Cr is within max budget but tight
    p_tight = _sample_property(price=19500000.0)
    _, breakdown_tight, reasons_tight = score_candidate(p_tight, req)
    assert breakdown_tight["budget"] == 30.0

    # Over budget
    p_over = _sample_property(price=25000000.0)
    _, breakdown_over, _ = score_candidate(p_over, req)
    assert breakdown_over["budget"] == 0.0


def test_location_scoring_matches_preferred_area():
    """Verify exact and substring location matches receive location points."""
    req = RecommendationRequest(location="Thane")

    p_thane = _sample_property(location="Thane West")
    _, bd_thane, reasons_thane = score_candidate(p_thane, req)
    assert bd_thane["location"] == 20.0
    assert any("Located in your preferred area" in r for r in reasons_thane)

    p_powai = _sample_property(location="Powai, Mumbai")
    _, bd_powai, _ = score_candidate(p_powai, req)
    assert bd_powai["location"] == 0.0


def test_combined_scoring_is_bounded_and_explainable():
    """Verify total score is bounded to [0.0, 100.0] and reasons are populated."""
    req = RecommendationRequest(
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )
    p = _sample_property(
        configuration="3BHK",
        price=17000000.0,
        location="Thane West",
        carpet_area=1000.0,
        amenities=["Gym", "Pool", "Clubhouse"],
    )

    total_score, breakdown, reasons = score_candidate(p, req)
    assert 0.0 <= total_score <= 100.0
    assert breakdown["configuration"] == 35.0
    assert breakdown["budget"] == 35.0
    assert breakdown["location"] == 20.0
    assert breakdown["attributes"] > 0.0
    assert len(reasons) >= 3


# ─── Service Ranking & Validation Tests ──────────────────────────────────────

def test_recommendation_service_ranks_highest_score_first():
    """Verify service returns candidates ranked by score descending."""
    service = PropertyRecommendationService()
    p1 = _sample_property(property_id="p1", configuration="3BHK", location="Thane West", price=16000000.0)  # Strong match
    p2 = _sample_property(property_id="p2", configuration="2BHK", location="Thane West", price=12000000.0)  # Config mismatch
    p3 = _sample_property(property_id="p3", configuration="3BHK", location="Powai", price=17000000.0)       # Location mismatch

    req = RecommendationRequest(
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
        properties=[p2, p1, p3],
    )

    res = service.recommend(req)
    assert res.count == 3
    assert res.recommendations[0].property_id == "p1"
    assert res.recommendations[0].score > res.recommendations[1].score


def test_recommendation_service_strictly_excludes_over_budget():
    """Verify properties strictly exceeding budget_max are excluded from recommendations."""
    service = PropertyRecommendationService()
    p_ok = _sample_property(property_id="p-ok", price=18000000.0)
    p_over = _sample_property(property_id="p-over", price=25000000.0)

    req = RecommendationRequest(
        budget_max=20000000.0,
        properties=[p_ok, p_over],
    )

    res = service.recommend(req)
    assert res.count == 1
    assert res.recommendations[0].property_id == "p-ok"


def test_recommendation_service_excludes_non_available_properties():
    """Verify booked, reserved, or on-hold units are never recommended."""
    service = PropertyRecommendationService()
    p_avail = _sample_property(property_id="p-avail", status="Available")
    p_booked = _sample_property(property_id="p-booked", status="Booked")

    req = RecommendationRequest(properties=[p_avail, p_booked])
    res = service.recommend(req)
    assert res.count == 1
    assert res.recommendations[0].property_id == "p-avail"


def test_recommendation_service_respects_top_limit():
    """Verify default limit is 3 and does not exceed available candidates."""
    service = PropertyRecommendationService()
    props = [_sample_property(property_id=f"p{i}", price=10000000.0 + i * 1000000.0) for i in range(6)]

    # Default limit: 3
    req_default = RecommendationRequest(properties=props)
    res_default = service.recommend(req_default)
    assert res_default.count == 3
    assert len(res_default.recommendations) == 3

    # Limit capped to 5
    req_high = RecommendationRequest(properties=props, limit=10)
    res_high = service.recommend(req_high)
    assert res_high.count == 5


def test_recommendation_service_empty_candidates_returns_structured_reason():
    """Verify empty input returns count=0 and reason='no_candidates' without crashing."""
    service = PropertyRecommendationService()
    req = RecommendationRequest(properties=[])
    res = service.recommend(req)

    assert res.count == 0
    assert res.recommendations == []
    assert res.reason == "no_candidates"


def test_recommendation_service_fewer_than_limit_candidates():
    """Verify that when candidate count is less than 3, exact count is returned without fabricating."""
    service = PropertyRecommendationService()
    props = [
        _sample_property(property_id="p1", price=15000000.0),
        _sample_property(property_id="p2", price=17000000.0),
    ]
    req = RecommendationRequest(properties=props, limit=3)
    res = service.recommend(req)

    assert res.count == 2
    assert len(res.recommendations) == 2


def test_recommendation_deterministic_idempotency():
    """Verify exact same inputs produce identical scores, ranking, and match reasons."""
    service = PropertyRecommendationService()
    props = [
        _sample_property(property_id="p1", configuration="3BHK", price=18000000.0),
        _sample_property(property_id="p2", configuration="2BHK", price=12000000.0),
    ]
    req = RecommendationRequest(configuration="3BHK", location="Thane", properties=props)

    res1 = service.recommend(req)
    res2 = service.recommend(req)

    assert res1.count == res2.count
    for r1, r2 in zip(res1.recommendations, res2.recommendations):
        assert r1.property_id == r2.property_id
        assert r1.score == r2.score
        assert r1.match_reasons == r2.match_reasons


def test_factual_integrity_validation():
    """Verify validation detects any tampered price, configuration, or location."""
    orig = _sample_property(property_id="p1", price=15000000.0, configuration="3BHK", location="Thane")
    valid_rec = RecommendedProperty(
        property_id="p1",
        project_name=orig.project_name,
        location=orig.location,
        configuration=orig.configuration,
        price=orig.price,
    )
    assert validate_factual_integrity(valid_rec, orig) is True

    # Tampered price
    tampered_price = RecommendedProperty(
        property_id="p1",
        project_name=orig.project_name,
        location=orig.location,
        configuration=orig.configuration,
        price=12000000.0,  # altered
    )
    assert validate_factual_integrity(tampered_price, orig) is False

    # Tampered configuration
    tampered_cfg = RecommendedProperty(
        property_id="p1",
        project_name=orig.project_name,
        location=orig.location,
        configuration="4BHK",  # altered
        price=orig.price,
    )
    assert validate_factual_integrity(tampered_cfg, orig) is False
