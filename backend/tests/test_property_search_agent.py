"""Tests for Property Search Agent.
Phase 10 — Verifies PropertySearchAgent execution, structured request translation,
read-only state isolation, empty-result handling, cancellation propagation, and orchestrator routing.
"""
import asyncio
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.agents.property_search import PropertySearchAgent
from app.services.agent_runtime.agents.qualification import QualificationAgent
from app.services.agent_runtime.models import (
    AgentCapability,
    AgentRequest,
    UnsupportedAgentTransitionError,
)
from app.services.agent_runtime.orchestrator import AgentOrchestrator
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.knowledge.schemas import (
    AvailabilityStatus,
    Configuration,
    PropertyProjectCreate,
    PropertyUnitCreate,
)
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import LeadStage
from app.services.property_search.models import (
    PropertySearchRequest,
    PropertySearchResult,
    PropertySummary,
)
from app.services.property_search.service import PropertySearchService
from app.services.voice.intelligence import IntelligenceChunk, IntelligenceProvider
from app.services.voice.state import ConversationState


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


class FakeIntelligenceProvider(IntelligenceProvider):
    def __init__(self, text: str = "Here are matching properties for you."):
        self.text = text

    async def stream(self, request):
        for word in self.text.split(" "):
            yield IntelligenceChunk(text_delta=word + " ")


async def _seed_single_project_and_unit(db):
    p = await create_project(
        db,
        PropertyProjectCreate(
            name="Estate360 Grandeur",
            location="Thane West",
            rera_registration_number="P51700099999",
            possession_date=date(2027, 10, 1),
        ),
    )
    u = await create_unit(
        db,
        PropertyUnitCreate(
            project_id=p.id,
            unit_number="G-501",
            carpet_area=850.0,
            configuration=Configuration.TWO_BHK,
            base_price=9000000.0,
            availability_status=AvailabilityStatus.AVAILABLE,
            amenities=["Gym", "Garden"],
        ),
    )
    return p, u


# ─── Agent Definition Tests ──────────────────────────────────────────────────

def test_property_search_agent_definition():
    """Verify agent definition, capability declarations, and supported goals."""
    agent = PropertySearchAgent()
    defn = agent.definition

    assert defn.agent_id == "property_search"
    assert "Property Search" in defn.name
    assert AgentCapability.SEARCH_PROPERTY in defn.capabilities
    assert AgentCapability.PROPERTY_SEARCH in defn.capabilities
    assert "property_search" in defn.allowed_tools
    assert "property_search" in defn.supported_goals


# ─── Execution & Request Translation Tests ───────────────────────────────────

@pytest.mark.asyncio
async def test_agent_constructs_structured_search_request_from_state():
    """Verify authoritative ConversationState slots are mapped to PropertySearchRequest."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(
        return_value=PropertySearchResult(
            type="PROPERTY_SEARCH_RESULT",
            count=1,
            properties=[
                PropertySummary(
                    property_id="p1",
                    project_name="Grandeur",
                    location="Thane",
                    configuration="2BHK",
                    price=9000000.0,
                )
            ],
        )
    )

    agent = PropertySearchAgent(search_service=mock_service)

    state = ConversationState(
        session_id="sess-search-1",
        configuration="2BHK",
        budget_min=8000000.0,
        budget_max=10000000.0,
        location="Thane",
        timeline="within 3 months",
    )
    req = AgentRequest(
        session_id="sess-search-1",
        user_utterance="Show me properties",
        turn_id=5,
        conversation_state=state,
        current_goal="property_search",
    )

    events = [ev async for ev in agent.run(req)]

    # Verify search_service was called with accurately mapped parameters
    mock_service.search.assert_awaited_once()
    called_search_req: PropertySearchRequest = mock_service.search.await_args[0][0]
    assert called_search_req.configuration == "2BHK"
    assert called_search_req.budget_min == 8000000.0
    assert called_search_req.budget_max == 10000000.0
    assert called_search_req.location == "Thane"
    assert called_search_req.timeline == "within 3 months"

    # Verify final event
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]
    assert final_event.payload["type"] == "PROPERTY_SEARCH_RESULT"
    assert final_event.payload["count"] == 1
    assert len(final_event.payload["properties"]) == 1


@pytest.mark.asyncio
async def test_agent_does_not_mutate_qualification_state():
    """Verify that property search is strictly read-only and does not mutate lead qualification."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(
        return_value=PropertySearchResult(type="PROPERTY_SEARCH_RESULT", count=0, properties=[])
    )

    agent = PropertySearchAgent(search_service=mock_service)
    state = ConversationState(
        session_id="sess-readonly",
        configuration="3BHK",
        budget_max=15000000.0,
        location="Powai",
        timeline="immediately",
        stage=LeadStage.QUALIFIED,
    )
    original_config = state.configuration
    original_stage = state.stage

    req = AgentRequest(
        session_id="sess-readonly",
        user_utterance="What is available?",
        turn_id=1,
        conversation_state=state,
        current_goal="property_search",
    )

    _ = [ev async for ev in agent.run(req)]

    assert state.configuration == original_config
    assert state.stage == original_stage


@pytest.mark.asyncio
async def test_agent_streaming_events_and_speech_generation():
    """Verify that agent emits TEXT_DELTA for voice streaming followed by FINAL."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(
        return_value=PropertySearchResult(
            type="PROPERTY_SEARCH_RESULT",
            count=1,
            properties=[
                PropertySummary(
                    property_id="u-101",
                    project_name="Estate360 Grandeur",
                    location="Thane West",
                    configuration="2BHK",
                    price=9000000.0,
                )
            ],
        )
    )

    agent = PropertySearchAgent(search_service=mock_service)
    state = ConversationState(session_id="s1", configuration="2BHK", location="Thane West")
    req = AgentRequest(
        session_id="s1",
        user_utterance="Search 2BHK in Thane",
        turn_id=1,
        conversation_state=state,
        current_goal="property_search",
    )

    events = [ev async for ev in agent.run(req)]
    text_events = [e for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    final_events = [e for e in events if e.type == AgentRuntimeEventType.FINAL]

    assert len(text_events) >= 1
    assert "Grandeur" in text_events[0].text
    assert len(final_events) == 1
    assert final_events[0].payload["count"] == 1


@pytest.mark.asyncio
async def test_agent_with_intelligence_provider_streaming():
    """Verify that when IntelligenceProvider is provided, voice chunks are streamed."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(
        return_value=PropertySearchResult(
            type="PROPERTY_SEARCH_RESULT",
            count=1,
            properties=[
                PropertySummary(
                    property_id="u-101",
                    project_name="Estate360 Grandeur",
                    location="Thane West",
                    configuration="2BHK",
                    price=9000000.0,
                )
            ],
        )
    )

    provider = FakeIntelligenceProvider(text="We found a lovely 2BHK in Thane.")
    agent = PropertySearchAgent(search_service=mock_service, provider=provider)
    state = ConversationState(session_id="s-provider", configuration="2BHK", location="Thane")
    req = AgentRequest(
        session_id="s-provider",
        user_utterance="Show properties",
        turn_id=1,
        conversation_state=state,
        current_goal="property_search",
    )

    events = [ev async for ev in agent.run(req)]
    text_deltas = [e.text for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    full_speech = "".join(text_deltas)
    assert "lovely 2BHK" in full_speech


@pytest.mark.asyncio
async def test_agent_empty_result_handling():
    """Verify that zero matches return count=0 without fabricating listings."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(
        return_value=PropertySearchResult(
            type="PROPERTY_SEARCH_RESULT",
            count=0,
            properties=[],
            reason="no_matching_properties",
        )
    )

    agent = PropertySearchAgent(search_service=mock_service)
    state = ConversationState(session_id="s-empty", configuration="4BHK", location="Kalyan")
    req = AgentRequest(
        session_id="s-empty",
        user_utterance="Any 4BHK in Kalyan?",
        turn_id=1,
        conversation_state=state,
        current_goal="property_search",
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["count"] == 0
    assert final_event.payload["properties"] == []
    assert final_event.payload["reason"] == "no_matching_properties"

    text_event = [e for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA][0]
    assert "no available units" in text_event.text


@pytest.mark.asyncio
async def test_agent_error_isolation_on_service_exception():
    """Verify that service/database exceptions are caught and yielded as ERROR events."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(side_effect=RuntimeError("Inventory query timeout"))

    agent = PropertySearchAgent(search_service=mock_service)
    req = AgentRequest(
        session_id="s-err",
        user_utterance="Find units",
        turn_id=1,
        conversation_state=ConversationState(),
        current_goal="property_search",
    )

    events = [ev async for ev in agent.run(req)]
    error_event = [e for e in events if e.type == AgentRuntimeEventType.ERROR][0]
    assert error_event.is_final is True
    assert "Inventory query timeout" in error_event.text


@pytest.mark.asyncio
async def test_agent_cancellation_propagation():
    """Verify that asyncio.CancelledError cleanly cancels without being swallowed."""
    mock_service = MagicMock(spec=PropertySearchService)
    mock_service.search = AsyncMock(side_effect=asyncio.CancelledError())

    agent = PropertySearchAgent(search_service=mock_service)
    req = AgentRequest(
        session_id="s-cancel",
        user_utterance="Cancel this",
        turn_id=1,
        conversation_state=ConversationState(),
        current_goal="property_search",
    )

    with pytest.raises(asyncio.CancelledError):
        async for _ in agent.run(req):
            pass


# ─── Orchestrator Integration Tests ──────────────────────────────────────────

def test_orchestrator_routes_goal_property_search_to_agent():
    """Verify that AgentOrchestrator selects PropertySearchAgent for goal 'property_search'."""
    orch = AgentOrchestrator()
    state = ConversationState()
    agent = orch.select_agent("property_search", state)

    assert agent.definition.agent_id == "property_search"
    assert isinstance(agent, PropertySearchAgent)


def test_orchestrator_allows_qualification_to_property_search_transition():
    """Verify valid transition path qualification -> property_search."""
    orch = AgentOrchestrator()
    assert orch.validate_transition("qualification", "property_search") is True
    assert orch.validate_transition("property_search", "property_recommendation") is True


def test_orchestrator_blocks_invalid_property_search_transition():
    """Verify transition from property_search to arbitrary unapproved agent is blocked."""
    orch = AgentOrchestrator()
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("property_search", "arbitrary_agent")


@pytest.mark.asyncio
async def test_orchestrator_end_to_end_property_search_run(db):
    """Verify orchestrator runs property search agent end-to-end against database inventory."""
    await _seed_single_project_and_unit(db)
    search_service = PropertySearchService(db=db)
    orch = AgentOrchestrator(search_service=search_service)

    state = ConversationState(
        session_id="orch-search-e2e",
        configuration="2BHK",
        location="Thane",
        budget_max=10000000.0,
    )
    req = AgentRequest(
        session_id="orch-search-e2e",
        user_utterance="What 2BHK properties do you have in Thane?",
        turn_id=1,
        conversation_state=state,
        current_goal="property_search",
    )

    events = [ev async for ev in orch.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["type"] == "PROPERTY_SEARCH_RESULT"
    assert final_event.payload["count"] == 1
    assert final_event.payload["properties"][0]["project_name"] == "Estate360 Grandeur"
    assert final_event.payload["properties"][0]["price"] == 9000000.0


@pytest.mark.asyncio
async def test_qualification_agent_handoff_targeting_property_search():
    """Verify QualificationAgent can be configured with target_agent='property_search'."""
    provider = FakeIntelligenceProvider(text="Great, let's look for matching properties.")
    agent = QualificationAgent(provider=provider, target_agent="property_search")
    state = ConversationState(
        session_id="handoff-search",
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )
    # Complete the last slot (timeline)
    req = AgentRequest(
        session_id="handoff-search",
        user_utterance="I want to buy immediately",
        turn_id=4,
        conversation_state=state,
        current_goal="qualification",
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["type"] == "HANDOFF"
    assert final_event.payload["qualification_complete"] is True
    assert final_event.payload["to_agent"] == "property_search"
    assert final_event.payload["handoff"]["to_agent"] == "property_search"
