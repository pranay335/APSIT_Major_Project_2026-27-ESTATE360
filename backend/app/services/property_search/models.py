"""Property Search Domain Models.
Phase 10 — Framework-independent property search contracts and data structures.
"""
from typing import Any
from pydantic import BaseModel, Field, field_validator


class PropertySearchRequest(BaseModel):
    """Structured search parameters converted from conversational state."""
    configuration: str | None = None
    budget_min: float | None = None
    budget_max: float | None = None
    location: str | None = None
    timeline: str | None = None
    limit: int = Field(default=5, ge=1, le=10)

    @field_validator("limit", mode="before")
    @classmethod
    def clamp_limit(cls, v: Any) -> int:
        if v is None:
            return 5
        try:
            val = int(v)
            return min(max(1, val), 10)
        except (ValueError, TypeError):
            return 5


class PropertySummary(BaseModel):
    """Structured candidate property summary for downstream recommendation reasoning."""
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
    metadata: dict[str, Any] = Field(default_factory=dict)


class PropertySearchResult(BaseModel):
    """Deterministic structured result returned by PropertySearchService."""
    type: str = "PROPERTY_SEARCH_RESULT"
    count: int = 0
    properties: list[PropertySummary] = Field(default_factory=list)
    reason: str | None = None
