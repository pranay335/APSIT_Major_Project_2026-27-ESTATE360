"""Property Inventory endpoints — API_Specification_V1.md §9,
FR-INV-001 through FR-INV-006."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.knowledge.schemas import (
    PropertyProjectCreate,
    PropertyProjectOut,
    PropertyUnitAvailabilityUpdate,
    PropertyUnitCreate,
    PropertyUnitOut,
    PropertyUnitPriceUpdate,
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

router = APIRouter()


@router.post("/property-projects", response_model=PropertyProjectOut, status_code=201)
async def post_property_project(payload: PropertyProjectCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await create_project(db, payload)


@router.get("/property-projects", response_model=list[PropertyProjectOut])
async def get_property_projects(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_projects(db)


@router.post("/property-units", response_model=PropertyUnitOut, status_code=201)
async def post_property_unit(payload: PropertyUnitCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_unit(db, payload)
    except ProjectNotFoundError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_project", "message": str(e)}})


@router.get("/property-units", response_model=list[PropertyUnitOut])
async def get_property_units(
    project_id: str | None = None,
    configuration: str | None = None,
    availability_status: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    return await list_units(
        db, project_id=project_id, configuration=configuration, availability_status=availability_status
    )


@router.patch("/property-units/{unit_id}", response_model=PropertyUnitOut)
async def patch_property_unit_price(unit_id: str, payload: PropertyUnitPriceUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_unit_price(db, unit_id, payload.new_price)
    except UnitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.patch("/property-units/{unit_id}/availability", response_model=PropertyUnitOut)
async def patch_property_unit_availability(unit_id: str, payload: PropertyUnitAvailabilityUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_unit_availability(db, unit_id, payload.availability_status)
    except UnitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
