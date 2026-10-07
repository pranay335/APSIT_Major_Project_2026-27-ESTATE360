"""Property Recommendation Module.
Phase 11 — Framework-independent property recommendation service and domain models.
"""
from app.services.property_recommendation.models import (
    PropertyRecommendationResult,
    RecommendationRequest,
    RecommendedProperty,
)
from app.services.property_recommendation.service import PropertyRecommendationService

__all__ = [
    "PropertyRecommendationResult",
    "RecommendationRequest",
    "RecommendedProperty",
    "PropertyRecommendationService",
]
