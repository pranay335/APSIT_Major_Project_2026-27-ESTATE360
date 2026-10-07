"""Property Recommendation Service.
Phase 11 — Deterministic scoring and ranking service for property inventory candidates.
Ranks search results without direct database queries, ensuring explainable match scores,
budget enforcement, and strict factual integrity.
"""
import logging
from typing import Any

from app.services.property_recommendation.models import (
    PropertyRecommendationResult,
    RecommendationRequest,
    RecommendedProperty,
)
from app.services.property_search.models import PropertySummary

logger = logging.getLogger(__name__)

# Scoring weights (100-point bounded model)
WEIGHT_CONFIGURATION = 35.0
WEIGHT_BUDGET = 35.0
WEIGHT_LOCATION = 20.0
WEIGHT_ATTRIBUTES = 10.0


def score_candidate(
    candidate: PropertySummary,
    request: RecommendationRequest,
) -> tuple[float, dict[str, float], list[str]]:
    """Deterministically scores an individual property candidate against customer requirements.

    Returns:
        (total_score, score_breakdown, match_reasons)
    """
    breakdown: dict[str, float] = {}
    reasons: list[str] = []

    # 1. Configuration Score (Max 35.0)
    cfg_score = 0.0
    if request.configuration and request.configuration.strip():
        req_cfg = request.configuration.strip().lower()
        prop_cfg = (candidate.configuration or "").strip().lower()
        if req_cfg == prop_cfg:
            cfg_score = WEIGHT_CONFIGURATION
            reasons.append(f"Matches your exact {candidate.configuration} requirement")
        else:
            cfg_score = 0.0
    else:
        # Neutral baseline when configuration is unstated
        cfg_score = 25.0
    breakdown["configuration"] = cfg_score

    # 2. Budget Score (Max 35.0)
    budget_score = 0.0
    price = candidate.price
    if request.budget_max is not None:
        b_max = float(request.budget_max)
        if price > b_max:
            # Over-budget units should not be recommended
            budget_score = 0.0
        else:
            if request.budget_min is not None:
                b_min = float(request.budget_min)
                if b_min <= price <= b_max:
                    budget_score = WEIGHT_BUDGET
                    reasons.append(f"Comfortably within your stated budget of ₹{price:,.0f}")
                elif price < b_min:
                    budget_score = 25.0
                    reasons.append(f"Below your minimum budget bracket at ₹{price:,.0f}")
            else:
                # Comfortable buffer: price is comfortably below max budget
                if price <= b_max * 0.9:
                    budget_score = WEIGHT_BUDGET
                    reasons.append(f"Comfortably below your maximum budget (₹{price:,.0f})")
                else:
                    budget_score = 30.0
                    reasons.append(f"Within your maximum budget (₹{price:,.0f})")
    elif request.budget_min is not None:
        b_min = float(request.budget_min)
        if price >= b_min:
            budget_score = 30.0
            reasons.append(f"Meets your minimum budget requirement (₹{price:,.0f})")
        else:
            budget_score = 20.0
    else:
        # Neutral baseline when budget is unstated
        budget_score = 25.0
    breakdown["budget"] = budget_score

    # 3. Location Score (Max 20.0)
    loc_score = 0.0
    if request.location and request.location.strip():
        req_loc = request.location.strip().lower()
        prop_loc = (candidate.location or "").strip().lower()
        prop_name = (candidate.project_name or "").strip().lower()

        if req_loc in prop_loc or prop_loc in req_loc:
            loc_score = WEIGHT_LOCATION
            reasons.append(f"Located in your preferred area ({candidate.location})")
        elif req_loc in prop_name:
            loc_score = WEIGHT_LOCATION
            reasons.append(f"Located at {candidate.project_name} in {candidate.location}")
        elif any(part in prop_loc for part in req_loc.split()):
            loc_score = 15.0
            reasons.append(f"Located near your preferred area in {candidate.location}")
        else:
            loc_score = 0.0
    else:
        # Neutral baseline when location is unstated
        loc_score = 15.0
    breakdown["location"] = loc_score

    # 4. Property Attributes & Amenities Score (Max 10.0)
    attr_score = 0.0
    amenities = candidate.amenities or []
    if amenities:
        amenity_points = min(len(amenities) * 1.0, 5.0)
        attr_score += amenity_points
        reasons.append(f"Includes premium amenities ({', '.join(amenities[:3])})")

    if candidate.carpet_area and candidate.carpet_area > 0:
        area_points = min(candidate.carpet_area / 200.0, 5.0)
        attr_score += area_points
        reasons.append(f"Spacious layout with {candidate.carpet_area:.0f} sq.ft. carpet area")

    attr_score = min(attr_score, WEIGHT_ATTRIBUTES)
    breakdown["attributes"] = round(attr_score, 1)

    total_score = round(cfg_score + budget_score + loc_score + attr_score, 1)
    return total_score, breakdown, reasons


def validate_factual_integrity(
    recommended: RecommendedProperty,
    original: PropertySummary,
) -> bool:
    """Strict factuality verification: confirms recommended property data matches original search candidate."""
    if recommended.property_id != original.property_id:
        return False
    if recommended.price != original.price:
        return False
    if (recommended.configuration or "").strip().lower() != (original.configuration or "").strip().lower():
        return False
    if (recommended.location or "").strip().lower() != (original.location or "").strip().lower():
        return False
    return True


class PropertyRecommendationService:
    """Deterministic, explainable recommendation ranking service.
    Operates strictly on candidate properties without performing database operations.
    """

    def recommend(self, request: RecommendationRequest) -> PropertyRecommendationResult:
        """Ranks search candidates based on objective matching factors and returns top recommendations."""
        if not request.properties:
            return PropertyRecommendationResult(
                type="PROPERTY_RECOMMENDATION_RESULT",
                count=0,
                recommendations=[],
                reason="no_candidates",
            )

        orig_map: dict[str, PropertySummary] = {p.property_id: p for p in request.properties}
        scored_candidates: list[RecommendedProperty] = []

        for candidate in request.properties:
            # Availability gate: Only Available units can be recommended
            status = (candidate.status or "Available").strip().lower()
            if status != "available":
                continue

            # Hard budget gate: Discard properties exceeding customer budget_max
            if request.budget_max is not None and candidate.price > float(request.budget_max):
                continue

            score, breakdown, reasons = score_candidate(candidate, request)

            rec = RecommendedProperty(
                property_id=candidate.property_id,
                unit_id=candidate.unit_id or candidate.property_id,
                unit_number=candidate.unit_number,
                project_id=candidate.project_id,
                project_name=candidate.project_name,
                location=candidate.location,
                configuration=candidate.configuration,
                price=candidate.price,
                status=candidate.status,
                carpet_area=candidate.carpet_area,
                amenities=candidate.amenities,
                score=score,
                score_breakdown=breakdown,
                match_reasons=reasons,
                metadata=candidate.metadata,
            )

            # Factuality check: ensure recommended data matches original candidate
            if validate_factual_integrity(rec, orig_map[candidate.property_id]):
                scored_candidates.append(rec)

        if not scored_candidates:
            return PropertyRecommendationResult(
                type="PROPERTY_RECOMMENDATION_RESULT",
                count=0,
                recommendations=[],
                reason="no_candidates",
            )

        # Deterministic sorting: Highest score first, tie-break by lowest price (better value)
        scored_candidates.sort(key=lambda r: (-r.score, r.price))

        # Enforce recommendation limits: default 3, max 5, bounded by candidate count
        effective_limit = min(request.limit or 3, len(scored_candidates), 5)
        top_recommendations = scored_candidates[:effective_limit]

        return PropertyRecommendationResult(
            type="PROPERTY_RECOMMENDATION_RESULT",
            count=len(top_recommendations),
            recommendations=top_recommendations,
            reason=None,
        )
