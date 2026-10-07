"""Property Inventory Service — Database_Design_V1.md §4.5, FR-INV-001
through FR-INV-006. Against an in-memory Mongo double."""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.knowledge.schemas import (
    AvailabilityStatus,
    Configuration,
    PropertyProjectCreate,
    PropertyUnitCreate,
)
from app.services.knowledge.service import (
    ProjectNotFoundError,
    UnitNotFoundError,
    create_project,
    create_unit,
    list_projects,
    list_units,
    update_unit_availability,
    update_unit_price,
)


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_project(db, name="Estate360 Heights", location="Thane West"):
    return await create_project(
        db,
        PropertyProjectCreate(name=name, location=location, rera_registration_number="P51700012345", possession_date=date(2027, 6, 1)),
    )


async def test_create_and_list_projects(db):
    await _make_project(db)
    projects = await list_projects(db)
    assert len(projects) == 1
    assert projects[0].name == "Estate360 Heights"


async def test_create_unit_requires_an_existing_project(db):
    with pytest.raises(ProjectNotFoundError):
        await create_unit(
            db,
            PropertyUnitCreate(
                project_id="000000000000000000000000",
                unit_number="A-101",
                carpet_area=650,
                configuration=Configuration.TWO_BHK,
                base_price=7500000,
            ),
        )


async def test_create_unit_seeds_price_history_and_defaults_to_available(db):
    project = await _make_project(db)
    unit = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=project.id,
            unit_number="A-101",
            carpet_area=650,
            configuration=Configuration.TWO_BHK,
            base_price=7500000,
        ),
    )

    assert unit.project_name == "Estate360 Heights"
    assert unit.project_location == "Thane West"
    assert unit.availability_status == AvailabilityStatus.AVAILABLE
    assert len(unit.price_history) == 1
    assert unit.price_history[0].price == 7500000


async def test_list_units_filters_by_configuration_and_project(db):
    project = await _make_project(db)
    other_project = await _make_project(db, name="Skyline Residency", location="Andheri West")
    await create_unit(
        db,
        PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000),
    )
    await create_unit(
        db,
        PropertyUnitCreate(project_id=project.id, unit_number="A-102", carpet_area=900, configuration=Configuration.THREE_BHK, base_price=11000000),
    )
    await create_unit(
        db,
        PropertyUnitCreate(project_id=other_project.id, unit_number="B-201", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=8200000),
    )

    two_bhk = await list_units(db, configuration=Configuration.TWO_BHK.value)
    assert len(two_bhk) == 2

    only_first_project = await list_units(db, project_id=project.id)
    assert len(only_first_project) == 2
    assert all(u.project_id == project.id for u in only_first_project)


async def test_update_unit_price_appends_to_history_and_closes_out_the_prior_entry(db):
    """FR-INV-004 — price changes are versioned, never overwritten."""
    project = await _make_project(db)
    unit = await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )

    updated = await update_unit_price(db, unit.id, 7800000)

    assert updated.base_price == 7800000
    assert len(updated.price_history) == 2
    assert updated.price_history[0].price == 7500000
    assert updated.price_history[0].effective_to is not None  # closed out
    assert updated.price_history[1].price == 7800000
    assert updated.price_history[1].effective_to is None  # current


async def test_update_unit_price_raises_for_unknown_unit(db):
    with pytest.raises(UnitNotFoundError):
        await update_unit_price(db, "000000000000000000000000", 1)


async def test_update_unit_availability_sets_a_manual_override(db):
    project = await _make_project(db)
    unit = await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )

    updated = await update_unit_availability(db, unit.id, AvailabilityStatus.ON_HOLD)

    assert updated.availability_status == AvailabilityStatus.ON_HOLD


async def test_update_unit_availability_raises_for_unknown_unit(db):
    with pytest.raises(UnitNotFoundError):
        await update_unit_availability(db, "000000000000000000000000", AvailabilityStatus.RESERVED)
