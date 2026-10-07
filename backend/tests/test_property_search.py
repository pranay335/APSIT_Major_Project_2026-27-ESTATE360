"""Tests for Property Search Service and Domain Models.
Phase 10 — Verifies deterministic inventory filtering, budget constraints, availability checks,
limit clamping, and database error isolation.
"""
from datetime import date
from unittest.mock import MagicMock

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.knowledge.schemas import (
    AvailabilityStatus,
    Configuration,
    PropertyProjectCreate,
    PropertyUnitCreate,
)
from app.services.knowledge.service import create_project, create_unit
from app.services.property_search.models import (
    PropertySearchRequest,
    PropertySearchResult,
    PropertySummary,
)
from app.services.property_search.service import PropertySearchService


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _seed_inventory(db):
    """Seed multiple projects and units for deterministic search testing."""
    # Project 1: Thane
    p1 = await create_project(
        db,
        PropertyProjectCreate(
            name="Estate360 Thane Grand",
            location="Thane West",
            rera_registration_number="P51700011111",
            possession_date=date(2027, 12, 1),
        ),
    )
    # Project 2: Powai
    p2 = await create_project(
        db,
        PropertyProjectCreate(
            name="Estate360 Powai Heights",
            location="Powai, Mumbai",
            rera_registration_number="P51800022222",
            possession_date=date(2028, 6, 1),
        ),
    )

    # Unit 1: 2BHK in Thane, 80 Lakh, Available
    u1 = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=p1.id,
            unit_number="T-101",
            carpet_area=650.0,
            configuration=Configuration.TWO_BHK,
            base_price=8000000.0,
            availability_status=AvailabilityStatus.AVAILABLE,
            amenities=["Gym", "Pool"],
        ),
    )
    # Unit 2: 3BHK in Thane, 1.5 Cr, Available
    u2 = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=p1.id,
            unit_number="T-202",
            carpet_area=950.0,
            configuration=Configuration.THREE_BHK,
            base_price=15000000.0,
            availability_status=AvailabilityStatus.AVAILABLE,
            amenities=["Gym", "Clubhouse"],
        ),
    )
    # Unit 3: 3BHK in Thane, 1.8 Cr, Booked (Not Available)
    u3 = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=p1.id,
            unit_number="T-303",
            carpet_area=1100.0,
            configuration=Configuration.THREE_BHK,
            base_price=18000000.0,
            availability_status=AvailabilityStatus.BOOKED,
            amenities=["Gym", "Spa"],
        ),
    )
    # Unit 4: 1BHK in Powai, 95 Lakh, Available
    u4 = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=p2.id,
            unit_number="P-101",
            carpet_area=480.0,
            configuration=Configuration.ONE_BHK,
            base_price=9500000.0,
            availability_status=AvailabilityStatus.AVAILABLE,
            amenities=["Gym"],
        ),
    )
    # Unit 5: 3BHK in Powai, 2.5 Cr, Available
    u5 = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=p2.id,
            unit_number="P-505",
            carpet_area=1300.0,
            configuration=Configuration.THREE_BHK,
            base_price=25000000.0,
            availability_status=AvailabilityStatus.AVAILABLE,
            amenities=["Gym", "Pool", "Golf Simulator"],
        ),
    )

    return {
        "projects": {"thane": p1, "powai": p2},
        "units": {"u1": u1, "u2": u2, "u3": u3, "u4": u4, "u5": u5},
    }


# ─── Model Validation Tests ──────────────────────────────────────────────────

def test_property_search_request_limit_clamping():
    """Verify limit clamps to [1, 10] with default of 5."""
    req_default = PropertySearchRequest()
    assert req_default.limit == 5

    req_high = PropertySearchRequest(limit=50)
    assert req_high.limit == 10

    req_low = PropertySearchRequest(limit=-5)
    assert req_low.limit == 1

    req_none = PropertySearchRequest(limit=None)
    assert req_none.limit == 5


def test_property_summary_and_result_serialization():
    """Verify serialization structure matches the required domain contract."""
    summary = PropertySummary(
        property_id="prop-123",
        project_name="Thane Grand",
        location="Thane",
        configuration="3BHK",
        price=18500000.0,
        status="Available",
        carpet_area=950.0,
        amenities=["Gym"],
    )
    result = PropertySearchResult(
        type="PROPERTY_SEARCH_RESULT",
        count=1,
        properties=[summary],
    )
    data = result.model_dump()
    assert data["type"] == "PROPERTY_SEARCH_RESULT"
    assert data["count"] == 1
    assert data["properties"][0]["property_id"] == "prop-123"
    assert data["properties"][0]["price"] == 18500000.0


# ─── Search Service Tests ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_search_exact_configuration_match(db):
    """Verify exact case-insensitive configuration filtering."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    # Search 3BHK (case insensitive)
    result = await service.search(PropertySearchRequest(configuration="3bhk"))
    assert result.count == 2  # u2 in Thane, u5 in Powai (u3 is booked)
    for prop in result.properties:
        assert prop.configuration.upper() == "3BHK"
        assert prop.status == "Available"


@pytest.mark.asyncio
async def test_search_budget_maximum_filtering(db):
    """Verify properties exceeding budget_max are excluded."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    # Max budget: 1 Crore (10,000,000)
    result = await service.search(PropertySearchRequest(budget_max=10000000.0))
    # Available under 1 Cr: u1 (80L), u4 (95L)
    assert result.count == 2
    for prop in result.properties:
        assert prop.price <= 10000000.0


@pytest.mark.asyncio
async def test_search_budget_minimum_filtering(db):
    """Verify properties below budget_min are excluded."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    # Min budget: 1.2 Crore (12,000,000)
    result = await service.search(PropertySearchRequest(budget_min=12000000.0))
    # Available >= 1.2 Cr: u2 (1.5 Cr), u5 (2.5 Cr)
    assert result.count == 2
    for prop in result.properties:
        assert prop.price >= 12000000.0


@pytest.mark.asyncio
async def test_search_location_filtering(db):
    """Verify location filters to matching project location or name."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    result = await service.search(PropertySearchRequest(location="Thane"))
    # Available in Thane: u1 (2BHK, 80L), u2 (3BHK, 1.5 Cr)
    assert result.count == 2
    for prop in result.properties:
        assert "Thane" in prop.location


@pytest.mark.asyncio
async def test_search_available_only_filtering(db):
    """Verify booked, reserved, or on-hold properties are strictly excluded."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    # 3BHK in Thane has two units: u2 (Available) and u3 (Booked)
    result = await service.search(PropertySearchRequest(configuration="3BHK", location="Thane"))
    assert result.count == 1
    assert result.properties[0].unit_number == "T-202" or result.properties[0].price == 15000000.0
    assert result.properties[0].status == "Available"


@pytest.mark.asyncio
async def test_search_combined_configuration_budget_location(db):
    """Verify simultaneous multi-criteria filtering."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    req = PropertySearchRequest(
        configuration="3BHK",
        location="Powai",
        budget_min=20000000.0,
        budget_max=30000000.0,
    )
    result = await service.search(req)
    assert result.count == 1
    prop = result.properties[0]
    assert prop.project_name == "Estate360 Powai Heights"
    assert prop.configuration == "3BHK"
    assert prop.price == 25000000.0


@pytest.mark.asyncio
async def test_search_empty_result_returns_structured_reason(db):
    """Verify empty search returns count=0 and reason='no_matching_properties'."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    req = PropertySearchRequest(
        configuration="4BHK",  # None exist
        location="Thane",
    )
    result = await service.search(req)
    assert result.count == 0
    assert result.properties == []
    assert result.reason == "no_matching_properties"


@pytest.mark.asyncio
async def test_search_nonexistent_location_returns_empty(db):
    """Verify searching for an unrepresented location returns empty without failing."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    req = PropertySearchRequest(location="Kolkata")
    result = await service.search(req)
    assert result.count == 0
    assert result.properties == []
    assert result.reason == "no_matching_properties"


@pytest.mark.asyncio
async def test_search_result_limit_enforced(db):
    """Verify that result limit controls maximum returned units."""
    await _seed_inventory(db)
    service = PropertySearchService(db=db)

    req = PropertySearchRequest(limit=1)
    result = await service.search(req)
    assert result.count == 1
    assert len(result.properties) == 1


@pytest.mark.asyncio
async def test_search_database_failure_handling():
    """Verify that database errors are caught safely without raising unhandled exceptions."""
    mock_db = MagicMock()
    mock_db.property_projects.find.side_effect = RuntimeError("MongoDB connection timeout")

    service = PropertySearchService(db=mock_db)
    req = PropertySearchRequest(location="Thane")
    result = await service.search(req)

    assert result.count == 0
    assert result.properties == []
    assert result.reason is not None
    assert "database_error" in result.reason
