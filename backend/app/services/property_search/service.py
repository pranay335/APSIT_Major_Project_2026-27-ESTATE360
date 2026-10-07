"""Property Search Service.
Phase 10 — Deterministic, framework-independent property inventory search service.
Executes structured read-only queries against MongoDB collections (property_units, property_projects).
"""
import logging
import re
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.property_search.models import (
    PropertySearchRequest,
    PropertySearchResult,
    PropertySummary,
)

logger = logging.getLogger(__name__)


class PropertySearchService:
    """Deterministic inventory search service over MongoDB property collections.
    Enforces strict availability, budget bounds, configuration matching, and result limits.
    """

    def __init__(self, db: AsyncIOMotorDatabase | None = None):
        self._db = db

    def _get_db(self) -> AsyncIOMotorDatabase:
        if self._db is not None:
            return self._db
        from app.db.mongo import get_db
        return get_db()

    async def search(self, request: PropertySearchRequest) -> PropertySearchResult:
        """Executes a structured, deterministic search against MongoDB property inventory.
        Does NOT rely on LLM query generation or hallucinated listings.
        """
        try:
            db = self._get_db()

            # Enforce deterministic limit bounds: [1, 10], default 5
            limit = min(max(1, request.limit or 5), 10)

            # 1. Base filter: Only units with status Available
            unit_query: dict[str, Any] = {
                "availability_status": {"$regex": r"^available$", "$options": "i"}
            }

            # 2. Configuration filter (case-insensitive exact match)
            if request.configuration and request.configuration.strip():
                cfg_pattern = f"^{re.escape(request.configuration.strip())}$"
                unit_query["configuration"] = {"$regex": cfg_pattern, "$options": "i"}

            # 3. Budget filters: min and/or max
            price_query: dict[str, Any] = {}
            if request.budget_min is not None:
                price_query["$gte"] = float(request.budget_min)
            if request.budget_max is not None:
                price_query["$lte"] = float(request.budget_max)
            if price_query:
                unit_query["base_price"] = price_query

            # 4. Location filter: Join with property_projects
            project_map: dict[Any, dict[str, Any]] = {}
            if request.location and request.location.strip():
                loc_pattern = re.escape(request.location.strip())
                project_cursor = db.property_projects.find(
                    {
                        "$or": [
                            {"location": {"$regex": loc_pattern, "$options": "i"}},
                            {"name": {"$regex": loc_pattern, "$options": "i"}},
                        ]
                    }
                )
                matching_projects = [p async for p in project_cursor]
                if not matching_projects:
                    # Stated location has no matching projects in inventory
                    return PropertySearchResult(
                        type="PROPERTY_SEARCH_RESULT",
                        count=0,
                        properties=[],
                        reason="no_matching_properties",
                    )

                matching_project_ids = [p["_id"] for p in matching_projects]
                unit_query["project_id"] = {"$in": matching_project_ids}
                project_map = {p["_id"]: p for p in matching_projects}

            # 5. Query property_units with limit and deterministic sorting (by base_price ascending)
            cursor = db.property_units.find(unit_query).sort("base_price", 1).limit(limit)
            units = [u async for u in cursor]

            if not units:
                return PropertySearchResult(
                    type="PROPERTY_SEARCH_RESULT",
                    count=0,
                    properties=[],
                    reason="no_matching_properties",
                )

            # 6. Fetch project details if not already loaded
            missing_project_ids = [
                u["project_id"]
                for u in units
                if "project_id" in u and u["project_id"] not in project_map
            ]
            if missing_project_ids:
                proj_cursor = db.property_projects.find({"_id": {"$in": list(set(missing_project_ids))}})
                async for p in proj_cursor:
                    project_map[p["_id"]] = p

            # 7. Assemble structured PropertySummary objects
            summaries: list[PropertySummary] = []
            for u in units:
                proj = project_map.get(u.get("project_id"), {})
                project_name = proj.get("name", "Estate360 Project")
                project_loc = proj.get("location", "Mumbai")

                summaries.append(
                    PropertySummary(
                        property_id=str(u["_id"]),
                        unit_id=str(u["_id"]),
                        unit_number=u.get("unit_number"),
                        project_id=str(u.get("project_id", "")),
                        project_name=project_name,
                        location=project_loc,
                        configuration=str(u.get("configuration", "")),
                        price=float(u.get("base_price", 0.0)),
                        status=str(u.get("availability_status", "Available")),
                        carpet_area=float(u["carpet_area"]) if u.get("carpet_area") is not None else None,
                        amenities=list(u.get("amenities", [])),
                        metadata={
                            "unit_number": u.get("unit_number"),
                            "floor": u.get("floor"),
                            "tower": u.get("tower"),
                            "facing": u.get("facing"),
                        },
                    )
                )

            return PropertySearchResult(
                type="PROPERTY_SEARCH_RESULT",
                count=len(summaries),
                properties=summaries,
                reason=None,
            )

        except Exception as e:
            logger.error("PropertySearchService query failure: %s", e, exc_info=True)
            return PropertySearchResult(
                type="PROPERTY_SEARCH_RESULT",
                count=0,
                properties=[],
                reason=f"database_error: {str(e)}",
            )
