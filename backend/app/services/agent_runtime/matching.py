"""Property Matching Agent — Agent_Architecture_V1.md §2, FR-INV-006.

Called synchronously within a Qualification Agent turn once a call
completes (Agent_Architecture_V1.md §3.2's PROPERTY_MATCH_CALL node).
This is a deterministic structured-attribute filter over
configuration/budget/location — NOT the Qdrant semantic/vector search the
RAG Pipeline Design (§7) envisions, since that requires an embedding
model and no provider key is configured (app/core/config.py). It is a
real ranking over real inventory data; it simply isn't semantic search
yet.
"""
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.schemas import MatchedUnit
from app.services.knowledge.schemas import AvailabilityStatus
from app.services.knowledge.service import list_units

# A unit up to this much over budget_max still surfaces, scored lower —
# mirrors how a human agent would still mention a slightly-over-budget
# unit rather than discard it outright.
_BUDGET_TOLERANCE_PCT = 0.10


def _lead_preferences(lead_doc: dict) -> dict:
    state = lead_doc.get("customer_state", {})
    return {
        "budget_min": state.get("budget_min"),
        "budget_max": state.get("budget_max"),
        "configuration": state.get("configuration_preference"),
        "location": state.get("location_preference"),
    }


def has_any_preference(lead_doc: dict) -> bool:
    return any(v not in (None, "") for v in _lead_preferences(lead_doc).values())


async def find_matching_units(db: AsyncIOMotorDatabase, lead_doc: dict, limit: int = 3) -> list[MatchedUnit]:
    """Returns [] — not a guess — if the Lead has no captured preferences
    yet. Matching without any stated preference would be fabricated
    relevance, not a real match (Agent_Architecture_V1.md's "never
    fabricate data" discipline applies to agent output, not just UI)."""
    if not has_any_preference(lead_doc):
        return []

    prefs = _lead_preferences(lead_doc)
    units = await list_units(db, availability_status=AvailabilityStatus.AVAILABLE.value)

    scored: list[MatchedUnit] = []
    for unit in units:
        score = 0.0
        reasons: list[str] = []

        if prefs["configuration"] and unit.configuration.value == prefs["configuration"]:
            score += 2.0
            reasons.append(f"Configuration matches ({unit.configuration.value})")

        if prefs["budget_max"] is not None:
            budget_min = prefs["budget_min"] or 0
            budget_max = prefs["budget_max"]
            if budget_min <= unit.base_price <= budget_max:
                score += 2.0
                reasons.append(f"Within stated budget (₹{unit.base_price:,.0f})")
            elif unit.base_price <= budget_max * (1 + _BUDGET_TOLERANCE_PCT):
                score += 1.0
                reasons.append(f"Slightly above stated budget (₹{unit.base_price:,.0f})")

        if prefs["location"] and prefs["location"].strip().lower() in unit.project_location.lower():
            score += 1.0
            reasons.append(f"Project location matches ({unit.project_location})")

        if score > 0:
            scored.append(
                MatchedUnit(
                    unit_id=unit.id,
                    project_name=unit.project_name,
                    project_location=unit.project_location,
                    configuration=unit.configuration.value,
                    base_price=unit.base_price,
                    match_score=score,
                    match_reasons=reasons,
                )
            )

    scored.sort(key=lambda m: -m.match_score)
    return scored[:limit]
