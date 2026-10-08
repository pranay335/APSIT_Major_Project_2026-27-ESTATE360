"""PropertyProject / PropertyUnit — Database_Design_V1.md §4.5, FR-INV-001
through FR-INV-006.

Vector search (`vectorId` against Qdrant) is part of the designed Property
Matching pipeline (Agent_Architecture_V1.md §7, RAG Pipeline Design) but
requires an embedding model; no LLM/embedding provider key is configured
yet (app/core/config.py). `vectorId` is therefore omitted here rather than
faked — matching in this first slice is a deterministic structured-
attribute filter (see agent_runtime/matching.py), not semantic search.
"""
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class Configuration(str, Enum):
    ONE_BHK = "1BHK"
    TWO_BHK = "2BHK"
    THREE_BHK = "3BHK"
    VILLA = "Villa"
    STUDIO = "Studio"


class AvailabilityStatus(str, Enum):
    AVAILABLE = "Available"
    BOOKED = "Booked"
    RESERVED = "Reserved"
    ON_HOLD = "OnHold"


class PropertyProjectCreate(BaseModel):
    name: str
    location: str
    rera_registration_number: str
    # Optional wording for the RERA disclosure added to buyer messages; the default sentence is used if empty.
    rera_disclosure: str | None = None
    possession_date: date | None = None
    # Link to the site on a map (e.g. a Google Maps share link). Sent in site-visit emails; if empty, a map search for the name and location is used.
    map_url: str | None = None


class PropertyProjectOut(BaseModel):
    id: str
    name: str
    location: str
    rera_registration_number: str
    rera_disclosure: str | None = None
    possession_date: date | None = None
    map_url: str | None = None
    created_at: datetime


class PropertyProjectUpdate(BaseModel):
    """Edit a project. Only the fields sent change; the registration number cannot be blanked
    (a project without one cannot be messaged about)."""

    name: str | None = Field(default=None, min_length=1)
    location: str | None = Field(default=None, min_length=1)
    rera_registration_number: str | None = Field(default=None, min_length=1)
    rera_disclosure: str | None = None  # "" clears the custom wording
    possession_date: date | None = None
    map_url: str | None = None  # "" clears it


class PropertyUnitDetailsUpdate(BaseModel):
    """FR-INV-001 — edit a unit's descriptive fields. Price and availability have their own endpoints
    (price changes append to the history, FR-INV-004)."""

    tower: str | None = None
    floor: int | None = None
    unit_number: str | None = Field(default=None, min_length=1)
    carpet_area: float | None = Field(default=None, gt=0)
    facing: str | None = None
    configuration: Configuration | None = None
    amenities: list[str] | None = None


class PropertyUnitPriceUpdate(BaseModel):
    """FR-INV-004 — appends to price_history, never overwrites."""

    new_price: float


class PropertyUnitAvailabilityUpdate(BaseModel):
    """FR-INV-002/003 — a manual staff override; the automatic case (a
    Deal reaching Booked) is already handled internally by deal/service.py
    and booking/service.py."""

    availability_status: AvailabilityStatus


class PropertyUnitCreate(BaseModel):
    project_id: str
    tower: str | None = None
    floor: int | None = None
    unit_number: str
    carpet_area: float
    facing: str | None = None
    configuration: Configuration
    base_price: float
    availability_status: AvailabilityStatus = AvailabilityStatus.AVAILABLE
    amenities: list[str] = Field(default_factory=list)


class PriceHistoryEntry(BaseModel):
    price: float
    effective_from: datetime
    effective_to: datetime | None = None


class PropertyUnitOut(BaseModel):
    id: str
    project_id: str
    project_name: str
    project_location: str
    tower: str | None = None
    floor: int | None = None
    unit_number: str
    carpet_area: float
    facing: str | None = None
    configuration: Configuration
    base_price: float
    price_history: list[PriceHistoryEntry]
    availability_status: AvailabilityStatus
    amenities: list[str]
    updated_at: datetime
