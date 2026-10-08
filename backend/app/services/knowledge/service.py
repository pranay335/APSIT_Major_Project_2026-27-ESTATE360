"""Property Inventory Service — Database_Design_V1.md §4.5,
FR-INV-001 through FR-INV-006. The Knowledge Layer's MongoDB half
(shared reference data, per Agent_Architecture_V1.md §6) — Qdrant
embedding sync is a follow-up once an embedding provider is configured.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.knowledge.schemas import (
    PropertyProjectCreate,
    PropertyProjectOut,
    PropertyUnitCreate,
    PropertyUnitOut,
)


class ProjectNotFoundError(ValueError):
    """Raised when project_id does not reference an existing PropertyProject."""


class UnitNotFoundError(ValueError):
    """Raised when unit_id does not reference an existing PropertyUnit."""


async def create_project(db: AsyncIOMotorDatabase, payload: PropertyProjectCreate) -> PropertyProjectOut:
    now = datetime.now(timezone.utc)
    doc = {
        "name": payload.name,
        "location": payload.location,
        "rera_registration_number": payload.rera_registration_number,
        "rera_disclosure": (payload.rera_disclosure or "").strip() or None,
        "possession_date": payload.possession_date.isoformat() if payload.possession_date else None,
        "created_at": now,
    }
    result = await db.property_projects.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _project_to_out(doc)


async def list_projects(db: AsyncIOMotorDatabase) -> list[PropertyProjectOut]:
    cursor = db.property_projects.find({}).sort("created_at", -1)
    return [_project_to_out(doc) async for doc in cursor]


async def create_unit(db: AsyncIOMotorDatabase, payload: PropertyUnitCreate) -> PropertyUnitOut:
    project = await db.property_projects.find_one({"_id": ObjectId(payload.project_id)})
    if not project:
        raise ProjectNotFoundError(f"project_id {payload.project_id!r} does not reference an existing PropertyProject")

    now = datetime.now(timezone.utc)
    doc = {
        "project_id": ObjectId(payload.project_id),
        "tower": payload.tower,
        "floor": payload.floor,
        "unit_number": payload.unit_number,
        "carpet_area": payload.carpet_area,
        "facing": payload.facing,
        "configuration": payload.configuration.value,
        "base_price": payload.base_price,
        # FR-INV-004: price changes append to priceHistory, never overwrite
        # — this is the initial entry, seeded at creation.
        "price_history": [{"price": payload.base_price, "effective_from": now, "effective_to": None}],
        "availability_status": payload.availability_status.value,
        "amenities": payload.amenities,
        "updated_at": now,
    }
    result = await db.property_units.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _unit_to_out(doc, project["name"], project["location"])


async def get_unit(db: AsyncIOMotorDatabase, unit_id: str) -> PropertyUnitOut:
    doc = await db.property_units.find_one({"_id": ObjectId(unit_id)})
    if not doc:
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")
    project = await db.property_projects.find_one({"_id": doc["project_id"]})
    return _unit_to_out(doc, project.get("name", "Unknown Project") if project else "Unknown Project", project.get("location", "Unknown Location") if project else "Unknown Location")


async def update_unit_price(db: AsyncIOMotorDatabase, unit_id: str, new_price: float) -> PropertyUnitOut:
    """FR-INV-004 — price changes append to price_history with real
    effective-date ranges; the prior entry's effective_to is closed out,
    never overwritten or discarded."""
    doc = await db.property_units.find_one({"_id": ObjectId(unit_id)})
    if not doc:
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")

    now = datetime.now(timezone.utc)
    price_history = doc.get("price_history", [])
    if price_history:
        price_history[-1]["effective_to"] = now
    price_history.append({"price": new_price, "effective_from": now, "effective_to": None})

    await db.property_units.update_one(
        {"_id": ObjectId(unit_id)},
        {"$set": {"base_price": new_price, "price_history": price_history, "updated_at": now}},
    )
    return await get_unit(db, unit_id)


async def update_unit_availability(db: AsyncIOMotorDatabase, unit_id: str, availability_status) -> PropertyUnitOut:
    """FR-INV-002/003 — a manual staff correction. The automatic case (a
    Deal reaching Booked) already happens internally via deal/service.py
    and booking/service.py; this is for the exceptions — e.g. a unit
    pulled from listing, or a booking reversed."""
    if not await db.property_units.find_one({"_id": ObjectId(unit_id)}):
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")

    now = datetime.now(timezone.utc)
    status_value = availability_status.value if hasattr(availability_status, "value") else availability_status
    await db.property_units.update_one(
        {"_id": ObjectId(unit_id)}, {"$set": {"availability_status": status_value, "updated_at": now}}
    )
    return await get_unit(db, unit_id)


async def list_units(
    db: AsyncIOMotorDatabase,
    *,
    project_id: str | None = None,
    configuration: str | None = None,
    availability_status: str | None = None,
) -> list[PropertyUnitOut]:
    query: dict = {}
    if project_id:
        query["project_id"] = ObjectId(project_id)
    if configuration:
        query["configuration"] = configuration
    if availability_status:
        query["availability_status"] = availability_status

    cursor = db.property_units.find(query).sort("updated_at", -1)
    units = [doc async for doc in cursor]
    if not units:
        return []

    project_ids = list({doc["project_id"] for doc in units})
    projects = {p["_id"]: p async for p in db.property_projects.find({"_id": {"$in": project_ids}})}
    return [
        _unit_to_out(
            doc,
            projects.get(doc["project_id"], {}).get("name", "Unknown Project"),
            projects.get(doc["project_id"], {}).get("location", "Unknown Location"),
        )
        for doc in units
    ]


def _project_to_out(doc: dict) -> PropertyProjectOut:
    return PropertyProjectOut(
        id=str(doc["_id"]),
        name=doc["name"],
        location=doc["location"],
        rera_registration_number=doc["rera_registration_number"],
        rera_disclosure=doc.get("rera_disclosure"),
        possession_date=doc.get("possession_date"),
        created_at=doc["created_at"],
    )


def _unit_to_out(doc: dict, project_name: str, project_location: str) -> PropertyUnitOut:
    return PropertyUnitOut(
        id=str(doc["_id"]),
        project_id=str(doc["project_id"]),
        project_name=project_name,
        project_location=project_location,
        tower=doc.get("tower"),
        floor=doc.get("floor"),
        unit_number=doc["unit_number"],
        carpet_area=doc["carpet_area"],
        facing=doc.get("facing"),
        configuration=doc["configuration"],
        base_price=doc["base_price"],
        price_history=doc["price_history"],
        availability_status=doc["availability_status"],
        amenities=doc.get("amenities", []),
        updated_at=doc["updated_at"],
    )
