"""Tests for Property Recommendation Agent.
Phase 11 — Verifies PropertyRecommendationAgent execution, structured search candidate intake,
absence of database queries, strict factual integrity, cancellation propagation, and orchestrator integration.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.agent_runtime.agents.property_recommendation import PropertyRecommendationAgent
from app.services.agent_runtime.agents.property_search import PropertySearchAgent
from app.services.agent_runtime.agents.qualification import QualificationAgent
from app.services.agent_runtime.models import (
    AgentCapability,
    AgentHandoff,
    AgentRequest,
    UnsupportedAgentTransitionError,
)
from app.services.agent_runtime.orchestrator import AgentOrchestrator
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.property_recommendation.models import (
    PropertyRecommendationResult,
    RecommendationRequest,
    RecommendedProperty,
)
from app.services.property_recommendation.service import PropertyRecommendationService
from app.services.property_search.models import PropertySearchResult, PropertySummary
from app.services.voice.intelligence import IntelligenceChunk, IntelligenceProvider
from app.services.voice.state import ConversationState


class FakeIntelligenceProvider(IntelligenceProvider):
    def __init__(self, text: str = "I recommend Estate360 Grandeur as your top option."):
        self.text = text

    async def stream(self, request):
        for word in self.text.split(" "):
            yield IntelligenceChunk(text_delta=word + " ")


def _sample_summary(
    property_id="p1",
    project_name="Estate360 Grandeur",
    location="Thane West",
    configuration="3BHK",
    price=18000000.0,
) -> PropertySummary:
    return PropertySummary(
        property_id=property_id,
        unit_id=property_id,
        project_name=project_name,
        location=location,
        configuration=configuration,
        price=price,
        status="Available",
        carpet_area=950.0,
        amenities=["Gym", "Pool"],
    )


# ─── Agent Definition Tests ──────────────────────────────────────────────────

def test_property_recommendation_agent_definition():
    """Verify agent identity, declared capabilities, and supported goals."""
    agent = PropertyRecommendationAgent()
    defn = agent.definition

    assert defn.agent_id == "property_recommendation"
    assert "Recommendation" in defn.name
    assert AgentCapability.RECOMMEND_PROPERTY in defn.capabilities
    assert "property_recommendation" in defn.allowed_tools
    assert "property_recommendation" in defn.supported_goals


# ─── Candidate Intake & Execution Tests ───────────────────────────────────────

@pytest.mark.asyncio
async def test_agent_intake_from_structured_search_result():
    """Verify agent unpacks candidates from request metadata search_result without querying DB."""
    p1 = _sample_summary("u-1", "Estate360 Heights", "Thane", "3BHK", 16000000.0)
    p2 = _sample_summary("u-2", "Estate360 Tower", "Thane", "3BHK", 18500000.0)

    search_result = PropertySearchResult(
        type="PROPERTY_SEARCH_RESULT",
        count=2,
        properties=[p1, p2],
    )

    agent = PropertyRecommendationAgent()
    state = ConversationState(
        session_id="rec-sess-1",
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )
    req = AgentRequest(
        session_id="rec-sess-1",
        user_utterance="Which one do you recommend?",
        turn_id=6,
        conversation_state=state,
        current_goal="property_recommendation",
        metadata={"search_result": search_result},
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["type"] == "PROPERTY_RECOMMENDATION_RESULT"
    assert final_event.payload["count"] == 2
    assert final_event.payload["recommendations"][0]["property_id"] == "u-1"
    assert final_event.payload["recommendations"][0]["score"] > 0.0


@pytest.mark.asyncio
async def test_agent_intake_from_handoff_metadata():
    """Verify agent can unpack candidates when passed through handoff metadata."""
    p1 = _sample_summary("u-1", "Estate360 Grandeur", "Thane", "2BHK", 9000000.0)
    handoff_dict = {
        "from_agent": "property_search",
        "to_agent": "property_recommendation",
        "metadata": {
            "search_result": {
                "count": 1,
                "properties": [p1.model_dump()],
            }
        },
    }

    agent = PropertyRecommendationAgent()
    state = ConversationState(session_id="h-rec", configuration="2BHK", location="Thane")
    req = AgentRequest(
        session_id="h-rec",
        user_utterance="Recommend the best one",
        turn_id=1,
        conversation_state=state,
        current_goal="property_recommendation",
        metadata={"handoff": handoff_dict},
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["count"] == 1
    assert final_event.payload["recommendations"][0]["property_id"] == "u-1"


@pytest.mark.asyncio
async def test_agent_empty_candidates_handling():
    """Verify empty search results return count=0 with reason='no_candidates' without inventing listings."""
    agent = PropertyRecommendationAgent()
    req = AgentRequest(
        session_id="rec-empty",
        user_utterance="What is best?",
        turn_id=1,
        conversation_state=ConversationState(),
        current_goal="property_recommendation",
        metadata={"properties": []},
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["count"] == 0
    assert final_event.payload["recommendations"] == []
    assert final_event.payload["reason"] == "no_candidates"

    text_event = [e for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA][0]
    assert "no candidates matching" in text_event.text


@pytest.mark.asyncio
async def test_agent_voice_streaming_with_intelligence_provider():
    """Verify agent streams text deltas via IntelligenceProvider when available."""
    p1 = _sample_summary("u-1", "Estate360 Grandeur", "Thane", "3BHK", 18000000.0)
    provider = FakeIntelligenceProvider(text="Estate360 Grandeur is your best match.")

    agent = PropertyRecommendationAgent(provider=provider)
    state = ConversationState(session_id="rec-provider", configuration="3BHK", location="Thane")
    req = AgentRequest(
        session_id="rec-provider",
        user_utterance="Which property is best?",
        turn_id=1,
        conversation_state=state,
        current_goal="property_recommendation",
        metadata={"properties": [p1]},
    )

    events = [ev async for ev in agent.run(req)]
    text_deltas = [e.text for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    full_speech = "".join(text_deltas)

    assert "Estate360 Grandeur is your best match" in full_speech


@pytest.mark.asyncio
async def test_agent_provider_failure_falls_back_to_deterministic_speech():
    """Verify that if IntelligenceProvider raises an error, agent falls back to deterministic speech."""
    p1 = _sample_summary("u-1", "Estate360 Grandeur", "Thane", "3BHK", 18000000.0)
    class FailingIntelligenceProvider(IntelligenceProvider):
        async def stream(self, request):
            raise RuntimeError("LLM rate limit reached")
            yield IntelligenceChunk(text_delta="")

    agent = PropertyRecommendationAgent(provider=FailingIntelligenceProvider())
    state = ConversationState(session_id="rec-fallback", configuration="3BHK", location="Thane")
    req = AgentRequest(
        session_id="rec-fallback",
        user_utterance="Recommend please",
        turn_id=1,
        conversation_state=state,
        current_goal="property_recommendation",
        metadata={"properties": [p1]},
    )

    events = [ev async for ev in agent.run(req)]
    text_events = [e for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    assert len(text_events) >= 1
    assert "Estate360 Grandeur" in text_events[0].text


@pytest.mark.asyncio
async def test_agent_validates_property_id_and_price_against_search_candidates():
    """Verify that every recommended property has property_id and price matching original search candidates."""
    p1 = _sample_summary("u-valid-1", "Estate360 Grandeur", "Thane", "3BHK", 17000000.0)
    p2 = _sample_summary("u-valid-2", "Estate360 Heights", "Thane", "3BHK", 19000000.0)

    agent = PropertyRecommendationAgent()
    state = ConversationState(session_id="rec-validate", configuration="3BHK", location="Thane")
    req = AgentRequest(
        session_id="rec-validate",
        user_utterance="Which one fits best?",
        turn_id=1,
        conversation_state=state,
        current_goal="property_recommendation",
        metadata={"properties": [p1, p2]},
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]
    recommendations = final_event.payload["recommendations"]

    original_ids = {"u-valid-1", "u-valid-2"}
    original_prices = {17000000.0, 19000000.0}

    assert len(recommendations) == 2
    for rec in recommendations:
        assert rec["property_id"] in original_ids
        assert rec["price"] in original_prices


@pytest.mark.asyncio
async def test_llm_cannot_override_deterministic_ranking_order():
    """Verify that structured result ranking is strictly governed by deterministic scores."""
    p_better = _sample_summary("u-better", "Estate360 Grandeur", "Thane West", "3BHK", 16000000.0)
    p_worse = _sample_summary("u-worse", "Estate360 Remote", "Kalyan", "2BHK", 19000000.0)

    # Provider praises the worse property in voice text, but structured ranking MUST keep p_better first
    llm_biased_provider = FakeIntelligenceProvider(text="Estate360 Remote is wonderful!")

    agent = PropertyRecommendationAgent(provider=llm_biased_provider)
    state = ConversationState(
        session_id="rec-authoritative",
        configuration="3BHK",
        location="Thane",
        budget_max=20000000.0,
    )
    req = AgentRequest(
        session_id="rec-authoritative",
        user_utterance="Which should I choose?",
        turn_id=1,
        conversation_state=state,
        current_goal="property_recommendation",
        # Pass in reverse order
        metadata={"properties": [p_worse, p_better]},
    )

    events = [ev async for ev in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]
    recommendations = final_event.payload["recommendations"]

    # Even though LLM praised Remote, deterministic score of Grandeur (u-better) is highest
    assert recommendations[0]["property_id"] == "u-better"
    assert recommendations[0]["score"] > recommendations[1]["score"]


@pytest.mark.asyncio
async def test_agent_cancellation_propagation():
    """Verify asyncio.CancelledError is cleanly propagated."""
    mock_service = MagicMock(spec=PropertyRecommendationService)
    mock_service.recommend.side_effect = asyncio.CancelledError()

    agent = PropertyRecommendationAgent(recommendation_service=mock_service)
    req = AgentRequest(
        session_id="cancel-rec",
        user_utterance="Cancel recommendation",
        turn_id=1,
        conversation_state=ConversationState(),
        current_goal="property_recommendation",
    )

    with pytest.raises(asyncio.CancelledError):
        async for _ in agent.run(req):
            pass


@pytest.mark.asyncio
async def test_agent_error_isolation():
    """Verify unexpected service failures emit an ERROR event without crashing."""
    mock_service = MagicMock(spec=PropertyRecommendationService)
    mock_service.recommend.side_effect = ValueError("Ranking algorithm fault")

    agent = PropertyRecommendationAgent(recommendation_service=mock_service)
    req = AgentRequest(
        session_id="err-rec",
        user_utterance="What do you recommend?",
        turn_id=1,
        conversation_state=ConversationState(),
        current_goal="property_recommendation",
    )

    events = [ev async for ev in agent.run(req)]
    error_event = [e for e in events if e.type == AgentRuntimeEventType.ERROR][0]
    assert error_event.is_final is True
    assert "Ranking algorithm fault" in error_event.text


# ─── Orchestrator & Multi-Agent Transition Tests ─────────────────────────────

def test_orchestrator_selects_recommendation_agent_when_registered():
    """Verify orchestrator selects PropertyRecommendationAgent when registered."""
    rec_agent = PropertyRecommendationAgent()
    orch = AgentOrchestrator()
    orch.register_agent(rec_agent)

    state = ConversationState()
    agent = orch.select_agent("property_recommendation", state)
    assert agent.definition.agent_id == "property_recommendation"
    assert isinstance(agent, PropertyRecommendationAgent)


def test_orchestrator_validate_property_recommendation_transitions():
    """Verify valid transitions into and out of property_recommendation."""
    orch = AgentOrchestrator(register_recommendation=True)

    assert orch.validate_transition("qualification", "property_recommendation") is True
    assert orch.validate_transition("property_search", "property_recommendation") is True
    assert orch.validate_transition("property_recommendation", "site_visit") is True


def test_orchestrator_blocks_invalid_recommendation_transition():
    """Verify unauthorized transition from property_recommendation is blocked."""
    orch = AgentOrchestrator(register_recommendation=True)
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("property_recommendation", "unauthorized_agent")


@pytest.mark.asyncio
async def test_orchestrator_chains_search_handoff_into_recommendation():
    """Verify orchestrator seamlessly forwards search handoff metadata into recommendation agent."""
    orch = AgentOrchestrator(register_recommendation=True)

    # 1. Simulate handoff produced by property_search
    p1 = _sample_summary("u-chain-1", "Estate360 Grandeur", "Thane", "3BHK", 17500000.0)
    orch._last_handoff = AgentHandoff(
        from_agent="property_search",
        to_agent="property_recommendation",
        reason="search_complete",
        metadata={
            "search_result": {
                "count": 1,
                "properties": [p1.model_dump()],
            }
        },
    )

    state = ConversationState(
        session_id="chain-sess",
        configuration="3BHK",
        location="Thane",
        budget_max=20000000.0,
    )
    req = AgentRequest(
        session_id="chain-sess",
        user_utterance="Which one is the best match?",
        turn_id=3,
        conversation_state=state,
        current_goal="property_recommendation",
    )

    events = [ev async for ev in orch.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["type"] == "PROPERTY_RECOMMENDATION_RESULT"
    assert final_event.payload["count"] == 1
    assert final_event.payload["recommendations"][0]["property_id"] == "u-chain-1"
    assert final_event.payload["recommendations"][0]["project_name"] == "Estate360 Grandeur"


@pytest.mark.asyncio
async def test_end_to_end_qualification_to_search_to_recommendation_handoff():
    """Verify complete multi-agent pipeline: qualification -> property_search -> property_recommendation."""
    provider = FakeIntelligenceProvider(text="Acknowledged.")
    mock_search_service = MagicMock()
    p1 = _sample_summary("u-e2e-1", "Estate360 Grandeur", "Thane", "3BHK", 17500000.0)
    mock_search_service.search = AsyncMock(
        return_value=PropertySearchResult(
            type="PROPERTY_SEARCH_RESULT",
            count=1,
            properties=[p1],
        )
    )

    orch = AgentOrchestrator(
        provider=provider,
        search_service=mock_search_service,
        register_recommendation=True,
    )

    # Step 1: Complete qualification turn
    qual_state = ConversationState(
        session_id="full-e2e",
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )
    qual_agent = QualificationAgent(provider=provider, target_agent="property_search")
    orch.register_agent(qual_agent)

    qual_req = AgentRequest(
        session_id="full-e2e",
        user_utterance="I want to buy immediately",
        turn_id=4,
        conversation_state=qual_state,
        current_goal="qualification",
    )
    qual_events = [ev async for ev in orch.run(qual_req)]
    qual_final = [e for e in qual_events if e.type == AgentRuntimeEventType.FINAL][0]
    assert qual_final.payload["qualification_complete"] is True
    assert qual_final.payload["to_agent"] == "property_search"

    # Step 2: Property search turn
    search_req = AgentRequest(
        session_id="full-e2e",
        user_utterance="Search matching inventory",
        turn_id=5,
        conversation_state=qual_state,
        current_goal="property_search",
    )
    search_events = [ev async for ev in orch.run(search_req)]
    search_final = [e for e in search_events if e.type == AgentRuntimeEventType.FINAL][0]
    assert search_final.payload["type"] == "PROPERTY_SEARCH_RESULT"
    assert search_final.payload["count"] == 1
    assert search_final.payload["handoff"]["to_agent"] == "property_recommendation"

    # Step 3: Recommendation turn using forwarded search results
    rec_req = AgentRequest(
        session_id="full-e2e",
        user_utterance="Which property is your recommendation?",
        turn_id=6,
        conversation_state=qual_state,
        current_goal="property_recommendation",
    )
    rec_events = [ev async for ev in orch.run(rec_req)]
    rec_final = [e for e in rec_events if e.type == AgentRuntimeEventType.FINAL][0]
    assert rec_final.payload["type"] == "PROPERTY_RECOMMENDATION_RESULT"
    assert rec_final.payload["count"] == 1
    assert rec_final.payload["recommendations"][0]["property_id"] == "u-e2e-1"
    assert rec_final.payload["recommendations"][0]["score"] > 80.0
