"""Database initialization and reproducible inventory seeding.
Phase 20 — Sets up collections, required indexes, and idempotent demo/development property inventory.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING, IndexModel

from app.services.knowledge.schemas import AvailabilityStatus, Configuration

logger = logging.getLogger(__name__)

# Deterministic development inventory dataset
DEMO_PROJECTS: list[dict[str, Any]] = [
    {
        "name": "Estate360 Grandeur Thane",
        "location": "Thane West, Thane",
        "rera_registration_number": "DEMO-RERA-001",
        "possession_date": "2026-12-31",
    },
    {
        "name": "Estate360 Park Residences",
        "location": "Ghodbunder Road, Thane",
        "rera_registration_number": "DEMO-RERA-002",
        "possession_date": "2027-06-30",
    },
    {
        "name": "Estate360 Palm Meadows",
        "location": "Vashi, Navi Mumbai",
        "rera_registration_number": "DEMO-RERA-003",
        "possession_date": "2027-03-31",
    },
    {
        "name": "Estate360 Sea Breeze",
        "location": "Kharghar, Navi Mumbai",
        "rera_registration_number": "DEMO-RERA-004",
        "possession_date": "2026-10-31",
    },
    {
        "name": "Estate360 Skyline Towers",
        "location": "Powai, Mumbai",
        "rera_registration_number": "DEMO-RERA-005",
        "possession_date": "2028-03-31",
    },
    {
        "name": "Estate360 Prime Vista",
        "location": "Andheri East, Mumbai",
        "rera_registration_number": "DEMO-RERA-006",
        "possession_date": "2027-09-30",
    },
]

# (project_name, unit_number, tower, floor, carpet_area, facing, configuration, base_price, status, amenities)
DEMO_UNITS: list[dict[str, Any]] = [
    # Thane West — Estate360 Grandeur Thane
    {
        "project_name": "Estate360 Grandeur Thane",
        "unit_number": "A-101",
        "tower": "Tower A",
        "floor": 1,
        "carpet_area": 720.0,
        "facing": "East",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 8000000.0,  # 80 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Clubhouse", "Gym", "Swimming Pool", "Covered Parking"],
    },
    {
        "project_name": "Estate360 Grandeur Thane",
        "unit_number": "A-102",
        "tower": "Tower A",
        "floor": 1,
        "carpet_area": 480.0,
        "facing": "North",
        "configuration": Configuration.ONE_BHK.value,
        "base_price": 5200000.0,  # 52 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Security", "Power Backup"],
    },
    {
        "project_name": "Estate360 Grandeur Thane",
        "unit_number": "A-201",
        "tower": "Tower A",
        "floor": 2,
        "carpet_area": 750.0,
        "facing": "East",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 8200000.0,  # 82 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Clubhouse", "Gym", "Swimming Pool", "Children Play Area"],
    },
    {
        "project_name": "Estate360 Grandeur Thane",
        "unit_number": "B-301",
        "tower": "Tower B",
        "floor": 3,
        "carpet_area": 1050.0,
        "facing": "West",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 12500000.0,  # 1.25 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Clubhouse", "Gym", "Swimming Pool", "Tennis Court"],
    },
    {
        "project_name": "Estate360 Grandeur Thane",
        "unit_number": "B-401",
        "tower": "Tower B",
        "floor": 4,
        "carpet_area": 710.0,
        "facing": "North",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 7900000.0,  # 79 Lakhs
        "availability_status": AvailabilityStatus.BOOKED.value,  # Booked / Unavailable test
        "amenities": ["Clubhouse", "Gym"],
    },
    # Ghodbunder Road, Thane — Estate360 Park Residences
    {
        "project_name": "Estate360 Park Residences",
        "unit_number": "P-101",
        "tower": "Wing 1",
        "floor": 1,
        "carpet_area": 450.0,
        "facing": "North",
        "configuration": Configuration.ONE_BHK.value,
        "base_price": 4800000.0,  # 48 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Garden", "Gym", "Jogging Track"],
    },
    {
        "project_name": "Estate360 Park Residences",
        "unit_number": "P-202",
        "tower": "Wing 1",
        "floor": 2,
        "carpet_area": 680.0,
        "facing": "East",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 7400000.0,  # 74 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Garden", "Gym", "Clubhouse", "Power Backup"],
    },
    {
        "project_name": "Estate360 Park Residences",
        "unit_number": "P-303",
        "tower": "Wing 2",
        "floor": 3,
        "carpet_area": 1100.0,
        "facing": "Garden Facing",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 11500000.0,  # 1.15 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Garden", "Gym", "Swimming Pool", "Covered Parking"],
    },
    # Vashi, Navi Mumbai — Estate360 Palm Meadows
    {
        "project_name": "Estate360 Palm Meadows",
        "unit_number": "V-101",
        "tower": "Tower 1",
        "floor": 1,
        "carpet_area": 800.0,
        "facing": "East",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 9500000.0,  # 95 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Clubhouse", "Security", "Covered Parking"],
    },
    {
        "project_name": "Estate360 Palm Meadows",
        "unit_number": "V-201",
        "tower": "Tower 1",
        "floor": 2,
        "carpet_area": 1200.0,
        "facing": "North-East",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 12000000.0,  # 1.20 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Clubhouse", "Swimming Pool", "Squash Court"],
    },
    {
        "project_name": "Estate360 Palm Meadows",
        "unit_number": "V-202",
        "tower": "Tower 1",
        "floor": 2,
        "carpet_area": 1250.0,
        "facing": "East",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 12800000.0,  # 1.28 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Clubhouse", "Swimming Pool", "Private Terrace"],
    },
    {
        "project_name": "Estate360 Palm Meadows",
        "unit_number": "V-301",
        "tower": "Tower 2",
        "floor": 3,
        "carpet_area": 500.0,
        "facing": "North",
        "configuration": Configuration.ONE_BHK.value,
        "base_price": 5800000.0,  # 58 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Security", "Intercom"],
    },
    # Kharghar, Navi Mumbai — Estate360 Sea Breeze
    {
        "project_name": "Estate360 Sea Breeze",
        "unit_number": "S-101",
        "tower": "Sea Wing",
        "floor": 1,
        "carpet_area": 760.0,
        "facing": "West",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 8500000.0,  # 85 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Clubhouse", "Gym", "Children Play Area"],
    },
    {
        "project_name": "Estate360 Sea Breeze",
        "unit_number": "S-201",
        "tower": "Sea Wing",
        "floor": 2,
        "carpet_area": 1180.0,
        "facing": "Hills Facing",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 11800000.0,  # 1.18 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Clubhouse", "Gym", "Swimming Pool", "Landscape Garden"],
    },
    {
        "project_name": "Estate360 Sea Breeze",
        "unit_number": "S-301",
        "tower": "Sea Wing",
        "floor": 3,
        "carpet_area": 1220.0,
        "facing": "Sea Facing",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 12200000.0,  # 1.22 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Clubhouse", "Gym", "Swimming Pool", "Jogging Track"],
    },
    {
        "project_name": "Estate360 Sea Breeze",
        "unit_number": "S-401",
        "tower": "Sea Wing",
        "floor": 4,
        "carpet_area": 1190.0,
        "facing": "Sea Facing",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 12000000.0,  # 1.20 Cr
        "availability_status": AvailabilityStatus.BOOKED.value,  # Booked test
        "amenities": ["Clubhouse", "Gym", "Swimming Pool"],
    },
    # Powai, Mumbai — Estate360 Skyline Towers
    {
        "project_name": "Estate360 Skyline Towers",
        "unit_number": "SK-101",
        "tower": "Tower Sky",
        "floor": 1,
        "carpet_area": 520.0,
        "facing": "Lake Facing",
        "configuration": Configuration.ONE_BHK.value,
        "base_price": 8500000.0,  # 85 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Infinity Pool", "High Speed Elevators"],
    },
    {
        "project_name": "Estate360 Skyline Towers",
        "unit_number": "SK-201",
        "tower": "Tower Sky",
        "floor": 2,
        "carpet_area": 850.0,
        "facing": "Lake Facing",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 15500000.0,  # 1.55 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Infinity Pool", "Clubhouse", "Valet Parking"],
    },
    {
        "project_name": "Estate360 Skyline Towers",
        "unit_number": "SK-301",
        "tower": "Tower Sky",
        "floor": 3,
        "carpet_area": 1400.0,
        "facing": "Lake View Penthouse",
        "configuration": Configuration.THREE_BHK.value,
        "base_price": 24000000.0,  # 2.40 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Infinity Pool", "Spa", "Concierge", "Sky Lounge"],
    },
    # Andheri East, Mumbai — Estate360 Prime Vista
    {
        "project_name": "Estate360 Prime Vista",
        "unit_number": "PV-101",
        "tower": "Vista A",
        "floor": 1,
        "carpet_area": 460.0,
        "facing": "Road Facing",
        "configuration": Configuration.ONE_BHK.value,
        "base_price": 7500000.0,  # 75 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Security", "Elevator"],
    },
    {
        "project_name": "Estate360 Prime Vista",
        "unit_number": "PV-201",
        "tower": "Vista A",
        "floor": 2,
        "carpet_area": 780.0,
        "facing": "East",
        "configuration": Configuration.TWO_BHK.value,
        "base_price": 13500000.0,  # 1.35 Cr
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Clubhouse", "Covered Parking"],
    },
    {
        "project_name": "Estate360 Prime Vista",
        "unit_number": "PV-301",
        "tower": "Vista B",
        "floor": 3,
        "carpet_area": 350.0,
        "facing": "North",
        "configuration": Configuration.STUDIO.value,
        "base_price": 4500000.0,  # 45 Lakhs
        "availability_status": AvailabilityStatus.AVAILABLE.value,
        "amenities": ["Gym", "Security", "WiFi Zone"],
    },
]


async def ensure_indexes(db: AsyncIOMotorDatabase) -> list[str]:
    """Ensures deterministic, performant indexes on property collections.
    Idempotent: safe to run multiple times.
    """
    created_indexes: list[str] = []

    # 1. property_projects indexes
    project_indexes = [
        IndexModel([("name", ASCENDING)], unique=True, name="idx_projects_name_unique"),
        IndexModel([("location", ASCENDING)], name="idx_projects_location"),
    ]
    try:
        res = await db.property_projects.create_indexes(project_indexes)
        created_indexes.extend(res)
    except Exception as e:
        logger.warning("Project index creation notice: %s", e)

    # 2. property_units indexes
    unit_indexes = [
        # Unique constraint: unit_number per project prevents duplicate seeds
        IndexModel(
            [("project_id", ASCENDING), ("unit_number", ASCENDING)],
            unique=True,
            name="idx_units_project_unit_unique",
        ),
        # Compound search query index matching PropertySearchService query pattern
        IndexModel(
            [
                ("availability_status", ASCENDING),
                ("configuration", ASCENDING),
                ("base_price", ASCENDING),
            ],
            name="idx_units_search_composite",
        ),
        # Single-field lookup indexes
        IndexModel([("project_id", ASCENDING)], name="idx_units_project_id"),
        IndexModel([("base_price", ASCENDING)], name="idx_units_base_price"),
    ]
    try:
        res = await db.property_units.create_indexes(unit_indexes)
        created_indexes.extend(res)
    except Exception as e:
        logger.warning("Unit index creation notice: %s", e)

    return created_indexes


async def seed_inventory(db: AsyncIOMotorDatabase) -> dict[str, int]:
    """Idempotently seeds deterministic development property projects and units.

    Returns:
        dict with counts of inserted, existing, and total projects and units.
    """
    now = datetime.now(timezone.utc)

    # Ensure indexes first
    await ensure_indexes(db)

    inserted_projects = 0
    existing_projects = 0
    project_id_map: dict[str, ObjectId] = {}

    # Seed projects
    for p_spec in DEMO_PROJECTS:
        existing = await db.property_projects.find_one({"name": p_spec["name"]})
        if existing:
            existing_projects += 1
            project_id_map[p_spec["name"]] = existing["_id"]
        else:
            doc = {
                "name": p_spec["name"],
                "location": p_spec["location"],
                "rera_registration_number": p_spec["rera_registration_number"],
                "possession_date": p_spec.get("possession_date"),
                "created_at": now,
            }
            res = await db.property_projects.insert_one(doc)
            inserted_projects += 1
            project_id_map[p_spec["name"]] = res.inserted_id

    # Seed units
    inserted_units = 0
    existing_units = 0

    for u_spec in DEMO_UNITS:
        project_id = project_id_map.get(u_spec["project_name"])
        if not project_id:
            logger.error("Project %s not found for unit %s", u_spec["project_name"], u_spec["unit_number"])
            continue

        existing_unit = await db.property_units.find_one(
            {"project_id": project_id, "unit_number": u_spec["unit_number"]}
        )
        if existing_unit:
            existing_units += 1
        else:
            doc = {
                "project_id": project_id,
                "tower": u_spec.get("tower"),
                "floor": u_spec.get("floor"),
                "unit_number": u_spec["unit_number"],
                "carpet_area": u_spec["carpet_area"],
                "facing": u_spec.get("facing"),
                "configuration": u_spec["configuration"],
                "base_price": u_spec["base_price"],
                "price_history": [
                    {
                        "price": u_spec["base_price"],
                        "effective_from": now,
                        "effective_to": None,
                    }
                ],
                "availability_status": u_spec["availability_status"],
                "amenities": u_spec.get("amenities", []),
                "updated_at": now,
            }
            await db.property_units.insert_one(doc)
            inserted_units += 1

    total_projects = await db.property_projects.count_documents({})
    total_units = await db.property_units.count_documents({})

    stats = {
        "inserted_projects": inserted_projects,
        "existing_projects": existing_projects,
        "total_projects": total_projects,
        "inserted_units": inserted_units,
        "existing_units": existing_units,
        "total_units": total_units,
    }

    logger.info(
        "Inventory Seed Completed: Projects (inserted=%d, existing=%d, total=%d) | Units (inserted=%d, existing=%d, total=%d)",
        inserted_projects,
        existing_projects,
        total_projects,
        inserted_units,
        existing_units,
        total_units,
    )
    return stats
