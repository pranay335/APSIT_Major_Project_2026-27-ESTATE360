"""Property Inventory Service — Database_Design_V1.md §4.5,
FR-INV-001 through FR-INV-006. The Knowledge Layer's MongoDB half
(shared reference data, per Agent_Architecture_V1.md §6) — Qdrant
embedding sync integrated for live RAG and conversational retrieval.
"""
import logging
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.knowledge.rag_service import (
    format_project_chunk,
    format_unit_chunk,
    search_knowledge,
    upsert_knowledge_points,
)
from app.services.knowledge.schemas import (
    PropertyProjectCreate,
    PropertyProjectOut,
    PropertyUnitCreate,
    PropertyUnitOut,
)

logger = logging.getLogger(__name__)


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
        "map_url": (payload.map_url or "").strip() or None,
        "created_at": now,
    }
    result = await db.property_projects.insert_one(doc)
    doc["_id"] = result.inserted_id

    # Sync to Qdrant Vector DB
    try:
        upsert_knowledge_points([{
            "id": f"proj-{doc['_id']}",
            "category": "project",
            "text": format_project_chunk(doc),
            "metadata": {
                "project_id": str(doc["_id"]),
                "project_name": doc.get("name"),
                "location": doc.get("location"),
                "rera": doc.get("rera_registration_number"),
            },
        }])
        logger.info("Indexed project %r into Qdrant", doc.get("name"))
    except Exception as e:
        logger.warning("Vector sync for project %r failed: %s", doc.get("name"), e)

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
        "price_history": [{"price": payload.base_price, "effective_from": now, "effective_to": None}],
        "availability_status": payload.availability_status.value,
        "amenities": payload.amenities,
        "updated_at": now,
    }
    result = await db.property_units.insert_one(doc)
    doc["_id"] = result.inserted_id

    # Sync to Qdrant Vector DB
    try:
        p_name = project.get("name", "Residential Project")
        p_loc = project.get("location", "Mumbai Region")
        upsert_knowledge_points([{
            "id": f"unit-{doc['_id']}",
            "category": "unit_inventory",
            "text": format_unit_chunk(doc, p_name, p_loc),
            "metadata": {
                "unit_id": str(doc["_id"]),
                "project_id": str(payload.project_id),
                "project_name": p_name,
                "configuration": doc.get("configuration"),
                "price": doc.get("base_price"),
                "status": doc.get("availability_status"),
                "location": p_loc,
            },
        }])
        logger.info("Indexed unit %r into Qdrant", doc.get("unit_number"))
    except Exception as e:
        logger.warning("Vector sync for unit %r failed: %s", doc.get("unit_number"), e)

    return _unit_to_out(doc, project["name"], project["location"])


async def get_unit(db: AsyncIOMotorDatabase, unit_id: str) -> PropertyUnitOut:
    doc = await db.property_units.find_one({"_id": ObjectId(unit_id)})
    if not doc:
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")
    project = await db.property_projects.find_one({"_id": doc["project_id"]})
    return _unit_to_out(doc, project.get("name", "Unknown Project") if project else "Unknown Project", project.get("location", "Unknown Location") if project else "Unknown Location")


async def update_unit_price(db: AsyncIOMotorDatabase, unit_id: str, new_price: float) -> PropertyUnitOut:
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
    if not await db.property_units.find_one({"_id": ObjectId(unit_id)}):
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")

    now = datetime.now(timezone.utc)
    status_value = availability_status.value if hasattr(availability_status, "value") else availability_status
    await db.property_units.update_one(
        {"_id": ObjectId(unit_id)}, {"$set": {"availability_status": status_value, "updated_at": now}}
    )
    return await get_unit(db, unit_id)


class NothingToChangeError(ValueError):
    """The update named no field."""


class UnitInUseError(ValueError):
    """The unit is part of a deal, quotation, booking or site visit and cannot be deleted."""


def _oid(value: str) -> ObjectId:
    return ObjectId(value) if ObjectId.is_valid(value or "") else ObjectId("0" * 24)


async def update_project(db: AsyncIOMotorDatabase, project_id: str, changes: dict) -> PropertyProjectOut:
    if not changes:
        raise NothingToChangeError("Send at least one field to change.")
    if not await db.property_projects.find_one({"_id": _oid(project_id)}):
        raise ProjectNotFoundError(f"project_id {project_id!r} does not reference an existing PropertyProject")
    if "possession_date" in changes and changes["possession_date"] is not None:
        changes["possession_date"] = changes["possession_date"].isoformat()
    if "map_url" in changes:
        changes["map_url"] = (changes["map_url"] or "").strip() or None
    if "rera_disclosure" in changes:
        changes["rera_disclosure"] = (changes["rera_disclosure"] or "").strip() or None
    for field in ("name", "location", "rera_registration_number"):
        if field in changes:
            changes[field] = changes[field].strip()
    await db.property_projects.update_one({"_id": _oid(project_id)}, {"$set": changes})
    return _project_to_out(await db.property_projects.find_one({"_id": _oid(project_id)}))


async def update_unit_details(db: AsyncIOMotorDatabase, unit_id: str, changes: dict) -> PropertyUnitOut:
    if not changes:
        raise NothingToChangeError("Send at least one field to change.")
    if not await db.property_units.find_one({"_id": _oid(unit_id)}):
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")
    if "configuration" in changes and changes["configuration"] is not None:
        changes["configuration"] = changes["configuration"].value
    changes["updated_at"] = datetime.now(timezone.utc)
    await db.property_units.update_one({"_id": _oid(unit_id)}, {"$set": changes})
    return await get_unit(db, unit_id)


async def delete_unit(db: AsyncIOMotorDatabase, unit_id: str) -> None:
    oid = _oid(unit_id)
    if not await db.property_units.find_one({"_id": oid}):
        raise UnitNotFoundError(f"unit_id {unit_id!r} does not reference an existing PropertyUnit")
    forms = [oid, str(oid)]
    used_by = {
        "deals": await db.deals.count_documents({"units_of_interest": {"$in": forms}}),
        "quotations": await db.quotations.count_documents({"unit_id": {"$in": forms}}),
        "bookings": await db.bookings.count_documents({"unit_id": {"$in": forms}}),
        "site visits": await db.site_visits.count_documents({"unit_id": {"$in": forms}}),
    }
    in_use = {name: n for name, n in used_by.items() if n}
    if in_use:
        raise UnitInUseError("This unit is in use (" + ", ".join(f"{n} {name}" for name, n in in_use.items()) + ") and cannot be deleted.")
    await db.property_units.delete_one({"_id": oid})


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
        map_url=doc.get("map_url"),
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
