"""Tests for AgentOrchestrator (Phase 9).
Verifies deterministic agent selection, security boundary around transitions,
safe deferral of future recommendation agents, event streaming, error containment,
and end-to-end voice runtime integration.
"""
import asyncio
from typing import AsyncIterator
import pytest

from app.services.agent_runtime.agents.qualification import QualificationAgent
from app.services.agent_runtime.models import (
    AgentCapability,
    AgentDefinition,
    AgentHandoff,
    AgentRequest,
    AgentUnavailableError,
    UnsupportedAgentError,
    UnsupportedAgentTransitionError,
)
from app.services.agent_runtime.orchestrator import AgentOrchestrator
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
    AgentRuntimeRequest,
    DefaultAgentRuntime,
    get_agent_runtime,
)
from app.services.lead.schemas import LeadStage
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.state import ConversationState


class FakeIntelligenceProvider:
    """Fake IntelligenceProvider for testing AgentOrchestrator."""

    def __init__(self, tokens: list[str] | None = None, raise_error: Exception | None = None):
        self.tokens = tokens or ["Understood, ", "budget ", "is noted."]
        self.raise_error = raise_error
        self.called = False

    async def stream(self, request: IntelligenceRequest) -> AsyncIterator[IntelligenceChunk]:
        self.called = True
        if self.raise_error:
            raise self.raise_error
        for idx, token in enumerate(self.tokens):
            yield IntelligenceChunk(
                text_delta=token,
                chunk_index=idx,
                is_final=(idx == len(self.tokens) - 1),
            )


# ─── PART 1: Routing & Registration ──────────────────────────────────────────

def test_orchestrator_initializes_with_qualification_agent():
    """Verify that orchestrator auto-registers the QualificationAgent."""
    orch = AgentOrchestrator()
    agent = orch.get_agent("qualification")
    assert isinstance(agent, QualificationAgent)
    assert agent.definition.agent_id == "qualification"


def test_deterministic_agent_selection():
    """Verify that qualification goal deterministically selects the QualificationAgent."""
    orch = AgentOrchestrator()
    state = ConversationState()

    agent = orch.select_agent("qualification", state)
    assert agent.definition.agent_id == "qualification"

    # Default / empty goal routes to qualification
    agent_default = orch.select_agent("", state)
    assert agent_default.definition.agent_id == "qualification"


def test_unsupported_agent_goal_rejected():
    """Verify that requesting an unregistered/arbitrary goal raises UnsupportedAgentError."""
    orch = AgentOrchestrator()
    state = ConversationState()

    with pytest.raises(UnsupportedAgentError) as exc_info:
        orch.select_agent("crm_agent", state)
    assert "No agent registered for goal 'crm_agent'" in str(exc_info.value)


def test_deferred_recommendation_agent_not_executed():
    """Verify that future recommendation agent is not executed and raises AgentUnavailableError."""
    orch = AgentOrchestrator()
    state = ConversationState()

    with pytest.raises(AgentUnavailableError) as exc_info:
        orch.select_agent("property_recommendation", state)
    assert "deferred" in str(exc_info.value)

    with pytest.raises(AgentUnavailableError) as exc_info2:
        orch.select_agent("property_discovery", state)
    assert "deferred" in str(exc_info2.value)


def test_unauthorized_agent_transition_rejected():
    """Verify that attempting an invalid agent transition is blocked by the orchestrator."""
    orch = AgentOrchestrator()

    # Allowed transition from qualification to property_recommendation
    assert orch.validate_transition("qualification", "property_recommendation") is True

    # Unauthorized transitions are rejected
    with pytest.raises(UnsupportedAgentTransitionError) as exc_info:
        orch.validate_transition("qualification", "crm_tool_agent")
    assert "Unauthorized agent transition" in str(exc_info.value)

    with pytest.raises(UnsupportedAgentTransitionError) as exc_info2:
        orch.validate_transition("qualification", "arbitrary_agent")
    assert "Unauthorized agent transition" in str(exc_info2.value)


# ─── PART 2: Execution & Event Streaming ──────────────────────────────────────

@pytest.mark.asyncio
async def test_orchestrator_streams_events_correctly():
    """Verify that orchestrator executes the active agent and streams events cleanly."""
    provider = FakeIntelligenceProvider(tokens=["Hello, ", "how ", "are you?"])
    orch = AgentOrchestrator(provider=provider)

    req = AgentRequest(
        session_id="stream-orch-1",
        user_utterance="Hi there",
        turn_id=1,
        current_goal="qualification",
    )

    events = [ev async for ev in orch.run(req)]

    assert len(events) == 4
    assert events[0].type == AgentRuntimeEventType.TEXT_DELTA
    assert events[0].text_delta == "Hello, "
    assert events[1].text_delta == "how "
    assert events[2].text_delta == "are you?"
    assert events[3].type == AgentRuntimeEventType.FINAL


@pytest.mark.asyncio
async def test_orchestrator_captures_handoff_safely():
    """Verify that orchestrator captures and validates handoff details upon qualification completion."""
    provider = FakeIntelligenceProvider(tokens=["Qualification ", "complete!"])
    orch = AgentOrchestrator(provider=provider)

    state = ConversationState(session_id="stream-handoff")
    state.configuration = "3BHK"
    state.budget_max = 20000000.0
    state.location = "Thane"

    # Turn completing timeline
    req = AgentRequest(
        session_id="stream-handoff",
        user_utterance="I want to buy immediately",
        turn_id=4,
        conversation_state=state,
        current_goal="qualification",
    )

    events = [ev async for ev in orch.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["qualification_complete"] is True
    assert final_event.payload["type"] == "HANDOFF"
    assert orch.last_handoff is not None
    assert orch.last_handoff.from_agent == "qualification"
    assert orch.last_handoff.to_agent == "property_recommendation"
    assert orch.last_handoff.reason == "qualification_complete"


@pytest.mark.asyncio
async def test_agent_errors_emitted_as_error_events_without_corrupting_state():
    """Verify that agent-level exceptions are contained as ERROR events without corrupting ConversationState."""
    provider = FakeIntelligenceProvider(raise_error=RuntimeError("Groq service unreachable"))
    orch = AgentOrchestrator(provider=provider)

    state = ConversationState(session_id="stream-err")
    state.configuration = "2BHK"
    req = AgentRequest(
        session_id="stream-err",
        user_utterance="My budget is 80 lakh",
        turn_id=1,
        conversation_state=state,
    )

    events = [ev async for ev in orch.run(req)]

    assert len(events) == 1
    assert events[0].type == AgentRuntimeEventType.ERROR
    assert "Groq service unreachable" in events[0].text
    # State remains intact
    assert state.configuration == "2BHK"


# ─── PART 3: Voice Runtime Integration ────────────────────────────────────────

@pytest.mark.asyncio
async def test_voice_pipeline_integration_consumes_orchestrator_events():
    """Verify that DefaultAgentRuntime bridges to AgentOrchestrator and yields typed runtime events."""
    provider = FakeIntelligenceProvider(tokens=["Looking ", "for ", "a home."])
    runtime = DefaultAgentRuntime(provider=provider)

    runtime_req = AgentRuntimeRequest(
        session_id="stream-voice-int",
        user_utterance="Looking for 2BHK in Thane",
        turn_id=1,
        goal="qualification",
    )

    events: list[AgentRuntimeEvent] = []
    async for ev in runtime.run(runtime_req):
        events.append(ev)

    assert len(events) == 4
    deltas = [e.text_delta for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    assert "".join(deltas) == "Looking for a home."
    assert events[-1].type == AgentRuntimeEventType.FINAL


@pytest.mark.asyncio
async def test_barge_in_cancellation_propagates_through_orchestrator():
    """Verify that cancellation during speech generation terminates the orchestrator task cleanly."""
    async def slow_stream(request):
        yield IntelligenceChunk(text_delta="Sentence 1", chunk_index=0)
        await asyncio.sleep(5)
        yield IntelligenceChunk(text_delta="Sentence 2", chunk_index=1, is_final=True)

    provider = FakeIntelligenceProvider()
    provider.stream = slow_stream
    orch = AgentOrchestrator(provider=provider)

    req = AgentRequest(session_id="stream-barge", user_utterance="Hi", turn_id=1)

    async def run_turn():
        async for _ in orch.run(req):
            pass

    turn_task = asyncio.create_task(run_turn())
    await asyncio.sleep(0.01)
    turn_task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await turn_task
