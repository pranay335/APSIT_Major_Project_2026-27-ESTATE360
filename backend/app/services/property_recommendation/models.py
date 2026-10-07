"""Property Recommendation Domain Models.
Phase 11 — Framework-independent recommendation request, result, and ranked candidate contracts.
"""
from typing import Any
from pydantic import BaseModel, Field, field_validator

from app.services.property_search.models import PropertySummary


class RecommendationRequest(BaseModel):
    """Structured request envelope containing customer preferences and candidate properties."""
    configuration: str | None = None
    budget_min: float | None = None
    budget_max: float | None = None
    location: str | None = None
    timeline: str | None = None
    properties: list[PropertySummary] = Field(default_factory=list)
    limit: int = Field(default=3, ge=1, le=5)

    @field_validator("limit", mode="before")
    @classmethod
    def clamp_limit(cls, v: Any) -> int:
        if v is None:
            return 3
        try:
            val = int(v)
            return min(max(1, val), 5)
        except (ValueError, TypeError):
            return 3


class RecommendedProperty(BaseModel):
    """A scored, ranked, and factually validated property recommendation."""
    property_id: str
    unit_id: str | None = None
    unit_number: str | None = None
    project_id: str | None = None
    project_name: str
    location: str
    configuration: str
    price: float
    status: str = "Available"
    carpet_area: float | None = None
    amenities: list[str] = Field(default_factory=list)
    score: float = 0.0
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    match_reasons: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PropertyRecommendationResult(BaseModel):
    """Deterministic structured result returned by PropertyRecommendationService."""
    type: str = "PROPERTY_RECOMMENDATION_RESULT"
    count: int = 0
    recommendations: list[RecommendedProperty] = Field(default_factory=list)
    reason: str | None = None
