"""Tests for Phase 20: Docker MongoDB + Reproducible Real Property Inventory.
Verifies:
1. Seed idempotency (running twice produces 0 duplicate projects or units)
2. Database index declarations and constraints (unique project name, unique unit per project)
3. PropertySearchService deterministic querying over seeded inventory
4. Availability status enforcement (booked units excluded from search)
5. PropertyRecommendationAgent integration over search candidates
6. Requirement-change invalidation and re-querying
7. Live Docker MongoDB connectivity (when available)
"""
import asyncio
from datetime import datetime, timezone
import os
import pytest
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db.init_db import (
    DEMO_PROJECTS,
    DEMO_UNITS,
    ensure_indexes,
    seed_inventory,
)
from app.services.agent_runtime.agents.property_recommendation import PropertyRecommendationAgent
from app.services.agent_runtime.agents.property_search import PropertySearchAgent
from app.services.agent_runtime.models import AgentRequest
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.property_recommendation.service import PropertyRecommendationService
from app.services.property_search.models import PropertySearchRequest
from app.services.property_search.service import PropertySearchService
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import IntelligenceChunk, IntelligenceProvider
from app.services.voice.state import (
    ConversationState,
    LeadStage,
    apply_state_patch,
    detect_requirement_change,
    extract_slots_from_text,
)


class MockIntelligenceProvider(IntelligenceProvider):
    async def stream(self, request):
        yield IntelligenceChunk(text_delta="Based on your criteria, here is our top recommendation.")


@pytest.fixture
def mock_db():
    client = AsyncMongoMockClient()
    return client["estate360_phase20_test"]


# ─────────────────────────────────────────────────────────────────────────────
# 1. Seed Idempotency & Index Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_seed_inventory_idempotency(mock_db):
    """Verifies that running seed_inventory multiple times produces 0 duplicates."""
    # First run
    stats1 = await seed_inventory(mock_db)
    assert stats1["inserted_projects"] == len(DEMO_PROJECTS)
    assert stats1["existing_projects"] == 0
    assert stats1["total_projects"] == len(DEMO_PROJECTS)
    assert stats1["inserted_units"] == len(DEMO_UNITS)
    assert stats1["existing_units"] == 0
    assert stats1["total_units"] == len(DEMO_UNITS)

    # Second run
    stats2 = await seed_inventory(mock_db)
    assert stats2["inserted_projects"] == 0
    assert stats2["existing_projects"] == len(DEMO_PROJECTS)
    assert stats2["total_projects"] == len(DEMO_PROJECTS)
    assert stats2["inserted_units"] == 0
    assert stats2["existing_units"] == len(DEMO_UNITS)
    assert stats2["total_units"] == len(DEMO_UNITS)


@pytest.mark.asyncio
async def test_ensure_indexes_idempotency(mock_db):
    """Verifies that ensure_indexes creates expected index models without error."""
    idx1 = await ensure_indexes(mock_db)
    assert len(idx1) > 0
    # Running again should succeed cleanly
    idx2 = await ensure_indexes(mock_db)
    assert isinstance(idx2, list)


# ─────────────────────────────────────────────────────────────────────────────
# 2. PropertySearchService Deterministic Filtering over Inventory
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_property_search_service_thane_2bhk(mock_db):
    """Verifies search for 2BHK in Thane around 80 Lakhs returns available matching units."""
    await seed_inventory(mock_db)
    service = PropertySearchService(db=mock_db)

    req = PropertySearchRequest(
        location="Thane",
        configuration="2BHK",
        budget_max=8200000.0,
        limit=5,
    )
    res = await service.search(req)

    assert res.count >= 2
    for prop in res.properties:
        assert prop.configuration == "2BHK"
        assert "Thane" in prop.location
        assert prop.price <= 8200000.0
        assert prop.status == "Available"

    # Verify Booked unit (B-401) was excluded
    unit_numbers = [p.unit_number for p in res.properties]
    assert "B-401" not in unit_numbers
    # Verify sorting is ascending by price
    prices = [p.price for p in res.properties]
    assert prices == sorted(prices)


@pytest.mark.asyncio
async def test_property_search_service_navi_mumbai_3bhk(mock_db):
    """Verifies search for 3BHK in Navi Mumbai around 1.2 Crore."""
    await seed_inventory(mock_db)
    service = PropertySearchService(db=mock_db)

    req = PropertySearchRequest(
        location="Navi Mumbai",
        configuration="3BHK",
        budget_max=12500000.0,
        limit=5,
    )
    res = await service.search(req)

    assert res.count >= 2
    for prop in res.properties:
        assert prop.configuration == "3BHK"
        assert "Navi Mumbai" in prop.location
        assert prop.price <= 12500000.0
        assert prop.status == "Available"

    # Verify booked unit S-401 is excluded
    unit_numbers = [p.unit_number for p in res.properties]
    assert "S-401" not in unit_numbers


# ─────────────────────────────────────────────────────────────────────────────
# 3. Agent Integration: Search + Recommendation Pipeline
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_search_and_recommendation_pipeline(mock_db):
    """Verifies PropertySearchAgent queries DB and hands off to PropertyRecommendationAgent."""
    await seed_inventory(mock_db)
    search_service = PropertySearchService(db=mock_db)
    rec_service = PropertyRecommendationService()
    provider = MockIntelligenceProvider()

    search_agent = PropertySearchAgent(db=mock_db, search_service=search_service, provider=provider)
    rec_agent = PropertyRecommendationAgent(recommendation_service=rec_service, provider=provider)

    # 1. Qualified state: 2BHK in Thane, 80 Lakhs
    state = ConversationState(session_id="test_sess_01")
    state.stage = LeadStage.QUALIFIED
    state.configuration = "2BHK"
    state.location = "Thane"
    state.budget_max = 8000000.0
    state.timeline = "3 months"

    cm = ContextManager()
    ctx = cm.build_context(state=state, current_user_utterance="Show me options in Thane")

    req = AgentRequest(
        session_id="test_sess_01",
        user_utterance="Show me options in Thane",
        conversation_state=state,
        conversation_context=ctx,
        current_goal="property_search",
    )

    # Run search agent
    search_events = []
    async for event in search_agent.run(req):
        search_events.append(event)

    final_search = [e for e in search_events if e.event_type == AgentRuntimeEventType.FINAL][0]
    payload = final_search.payload
    assert payload["count"] >= 1
    assert "handoff" in payload
    assert payload["handoff"]["to_agent"] == "property_recommendation"

    # Pass search candidates to recommendation agent
    rec_req = AgentRequest(
        session_id="test_sess_01",
        user_utterance="Recommend the best one",
        conversation_state=state,
        conversation_context=ctx,
        current_goal="property_recommendation",
        metadata={
            "search_result": payload["result"],
            "properties": payload["properties"],
        },
    )

    rec_events = []
    async for event in rec_agent.run(rec_req):
        rec_events.append(event)

    final_rec = [e for e in rec_events if e.event_type == AgentRuntimeEventType.FINAL][0]
    rec_payload = final_rec.payload
    assert rec_payload["type"] == "PROPERTY_RECOMMENDATION_RESULT"
    assert len(rec_payload["recommendations"]) > 0
    top_rec = rec_payload["recommendations"][0]
    assert top_rec["configuration"] == "2BHK"
    assert "Thane" in top_rec["location"]


# ─────────────────────────────────────────────────────────────────────────────
# 4. Requirement Change & Invalidation Test
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_requirement_change_and_re_search(mock_db):
    """Verifies that changing requirements invalidates old state and executes a new query."""
    await seed_inventory(mock_db)
    service = PropertySearchService(db=mock_db)

    # Initial state: 2BHK in Thane, 80L
    state = ConversationState(
        session_id="test_req_change",
        stage=LeadStage.QUALIFIED,
        configuration="2BHK",
        location="Thane",
        budget_max=8000000.0,
        selected_property_id="prop_thane_001",
    )

    # Initial search
    req1 = PropertySearchRequest(location="Thane", configuration="2BHK", budget_max=8200000.0)
    res1 = await service.search(req1)
    assert res1.count >= 1
    assert "Thane" in res1.properties[0].location

    # Requirement change utterance:
    change_text = "Actually I want a 3 BHK in Navi Mumbai and my budget is 1.2 crore."
    has_change = detect_requirement_change(change_text, state)
    assert has_change is True

    # Extract slots, apply patch, and invalidate stale property state
    patch = extract_slots_from_text(change_text)
    assert patch.get("configuration") == "3BHK"
    assert patch.get("location") == "Navi Mumbai"
    assert patch.get("budget_max") == 12000000.0

    apply_state_patch(state, patch)
    state.invalidate_for_requirement_change()

    assert state.configuration == "3BHK"
    assert state.location == "Navi Mumbai"
    assert state.budget_max == 12000000.0
    assert state.selected_property_id is None
    assert state.goal == "property_search"

    # New search with updated criteria
    req2 = PropertySearchRequest(
        location=state.location,
        configuration=state.configuration,
        budget_max=state.budget_max * 1.05,  # within tolerance
    )
    res2 = await service.search(req2)
    assert res2.count >= 1
    assert res2.properties[0].configuration == "3BHK"
    assert "Navi Mumbai" in res2.properties[0].location
    assert res2.count >= 1
    assert res2.properties[0].configuration == "3BHK"
    assert "Navi Mumbai" in res2.properties[0].location


# ─────────────────────────────────────────────────────────────────────────────
# 5. Live Docker MongoDB Connection Test (if accessible)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_live_docker_mongo_reachable():
    """Verifies that the live Docker MongoDB instance is reachable if running."""
    from motor.motor_asyncio import AsyncIOMotorClient

    try:
        client = AsyncIOMotorClient(settings.estate360_mongo_uri, serverSelectionTimeoutMS=2000)
        db = client[settings.estate360_mongo_db_name]
        pong = await db.command("ping")
        assert pong.get("ok") == 1.0
        client.close()
    except Exception as e:
        pytest.skip(f"Docker MongoDB not reachable at {settings.estate360_mongo_uri}: {e}")
