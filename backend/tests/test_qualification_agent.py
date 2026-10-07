"""Tests for QualificationAgent (Phase 9).
Verifies agent definition, state tracking, missing slot detection,
ledger updates, token streaming, and handoff emission upon qualification completion.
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
)
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
)
from app.services.lead.schemas import LeadStage
from app.services.voice.context import ContextManager, ConversationContext
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.state import ConversationState


class FakeIntelligenceProvider:
    """Fake IntelligenceProvider for testing QualificationAgent streaming."""

    def __init__(self, tokens: list[str] | None = None, raise_error: Exception | None = None):
        self.tokens = tokens or ["Understood, ", "what ", "is your budget?"]
        self.raise_error = raise_error
        self.call_count = 0

    async def stream(self, request: IntelligenceRequest) -> AsyncIterator[IntelligenceChunk]:
        self.call_count += 1
        if self.raise_error:
            raise self.raise_error
        for idx, token in enumerate(self.tokens):
            yield IntelligenceChunk(
                text_delta=token,
                chunk_index=idx,
                is_final=(idx == len(self.tokens) - 1),
            )


# ─── PART 1: Agent Abstraction ───────────────────────────────────────────────

def test_qualification_agent_definition_validates():
    """Verify that QualificationAgent has valid AgentDefinition metadata."""
    agent = QualificationAgent(provider=FakeIntelligenceProvider())
    defn = agent.definition

    assert isinstance(defn, AgentDefinition)
    assert defn.agent_id == "qualification"
    assert "Qualification" in defn.name
    assert AgentCapability.QUALIFY_CUSTOMER in defn.capabilities
    assert "qualification" in defn.supported_goals
    assert defn.allowed_tools == []


def test_agent_request_context_fields():
    """Verify that AgentRequest captures full conversational execution context."""
    state = ConversationState(session_id="stream-1")
    state.configuration = "2BHK"
    ctx = ConversationContext(
        system_instructions="Instructions",
        customer_facts="Facts",
        question_state="Questions",
        current_user_utterance="Near Thane station",
        current_goal="qualification",
    )

    req = AgentRequest(
        session_id="stream-1",
        call_id="call-123",
        lead_id="lead-456",
        user_utterance="Near Thane station",
        turn_id=3,
        conversation_state=state,
        conversation_context=ctx,
        current_goal="qualification",
        current_stage="Connected",
        relevant_memory="Previous caller summary",
        metadata={"source": "test"},
    )

    assert req.session_id == "stream-1"
    assert req.lead_id == "lead-456"
    assert req.conversation_state.configuration == "2BHK"
    assert req.conversation_context.current_user_utterance == "Near Thane station"
    assert req.current_stage == "Connected"
    assert req.metadata["source"] == "test"


# ─── PART 2: Qualification Behavior & Slots ───────────────────────────────────

@pytest.mark.asyncio
async def test_qualification_agent_respects_existing_state():
    """Verify that existing slots in ConversationState are preserved and not overwritten."""
    provider = FakeIntelligenceProvider(tokens=["Noted, ", "preferred location?"])
    agent = QualificationAgent(provider=provider)

    state = ConversationState(session_id="sess-1")
    state.configuration = "3BHK"
    state.budget_max = 150.0

    req = AgentRequest(
        session_id="sess-1",
        user_utterance="I am looking in Thane West",
        turn_id=2,
        conversation_state=state,
    )

    events = [ev async for ev in agent.run(req)]

    # Location extracted
    assert state.location == "Thane"
    # Existing configuration and budget preserved
    assert state.configuration == "3BHK"
    assert state.budget_max == 150.0
    assert provider.call_count == 1

    # Verify text tokens streamed
    deltas = [e.text_delta for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    assert "".join(deltas) == "Noted, preferred location?"


@pytest.mark.asyncio
async def test_already_answered_slot_not_reasked():
    """Verify that slots marked answered in QuestionLedger are not chosen as next targets."""
    agent = QualificationAgent(provider=FakeIntelligenceProvider())

    state = ConversationState(session_id="sess-2")
    state.configuration = "2BHK"
    state.question_ledger.record_answer_received("configuration", turn=1)
    state.budget_max = 90.0
    state.question_ledger.record_answer_received("budget", turn=2)

    req = AgentRequest(
        session_id="sess-2",
        user_utterance="Looking in Majiwada",
        turn_id=3,
        conversation_state=state,
    )

    events = [ev async for ev in agent.run(req)]
    assert state.location == "Majiwada"

    # Only timeline is remaining
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]
    assert final_event.payload["qualification_complete"] is False
    assert final_event.payload["next_target"] == "timeline"


@pytest.mark.asyncio
async def test_user_correction_updates_state():
    """Verify that user corrections (e.g. changing configuration) update authoritative state."""
    agent = QualificationAgent(provider=FakeIntelligenceProvider())

    state = ConversationState(session_id="sess-3")
    state.configuration = "2BHK"

    req = AgentRequest(
        session_id="sess-3",
        user_utterance="Actually change that to a 4BHK apartment",
        turn_id=2,
        conversation_state=state,
    )

    await anext(agent.run(req))
    assert state.configuration == "4BHK"


@pytest.mark.asyncio
async def test_multi_turn_qualification_flow():
    """Verify sequential qualification across multiple conversational turns."""
    provider = FakeIntelligenceProvider(tokens=["Got ", "it."])
    agent = QualificationAgent(provider=provider)
    state = ConversationState(session_id="sess-flow")

    # Turn 1: Configuration
    req1 = AgentRequest(session_id="sess-flow", user_utterance="I want a 3BHK", turn_id=1, conversation_state=state)
    [e async for e in agent.run(req1)]
    assert state.configuration == "3BHK"
    assert state.stage == LeadStage.NEW

    # Turn 2: Budget
    req2 = AgentRequest(session_id="sess-flow", user_utterance="My budget is around 1.5 Cr", turn_id=2, conversation_state=state)
    [e async for e in agent.run(req2)]
    assert state.budget_max == 15000000.0

    # Turn 3: Location
    req3 = AgentRequest(session_id="sess-flow", user_utterance="Looking in Majiwada", turn_id=3, conversation_state=state)
    [e async for e in agent.run(req3)]
    assert state.location == "Majiwada"

    # Turn 4: Timeline (completes qualification)
    req4 = AgentRequest(session_id="sess-flow", user_utterance="I want to buy immediately", turn_id=4, conversation_state=state)
    events4 = [e async for e in agent.run(req4)]
    assert state.timeline == "immediately"

    # Terminal event indicates completion and handoff
    final_event = [e for e in events4 if e.type == AgentRuntimeEventType.FINAL][0]
    assert final_event.payload["qualification_complete"] is True
    assert final_event.payload["type"] == "HANDOFF"
    assert final_event.payload["to_agent"] == "property_recommendation"
    assert state.stage == LeadStage.QUALIFIED


@pytest.mark.asyncio
async def test_qualification_completion_and_handoff_payload():
    """Verify that when all 4 slots are fulfilled, structured handoff details are produced."""
    agent = QualificationAgent(provider=FakeIntelligenceProvider(tokens=["Perfect, ", "let ", "me find properties."]))

    state = ConversationState(session_id="sess-complete")
    state.configuration = "2BHK"
    state.budget_max = 100.0
    state.location = "Kolshet"

    # Answering the final slot (timeline)
    req = AgentRequest(
        session_id="sess-complete",
        user_utterance="I want to buy within 3 months",
        turn_id=4,
        conversation_state=state,
    )

    events = [e async for e in agent.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["qualification_complete"] is True
    assert final_event.payload["from_agent"] == "qualification"
    assert final_event.payload["to_agent"] == "property_recommendation"
    assert final_event.payload["reason"] == "qualification_complete"

    handoff = final_event.payload["handoff"]
    assert handoff["from_agent"] == "qualification"
    assert handoff["to_agent"] == "property_recommendation"
    assert handoff["metadata"]["configuration"] == "2BHK"
    assert handoff["metadata"]["location"] == "Kolshet"


@pytest.mark.asyncio
async def test_cancellation_propagates_through_agent():
    """Verify that cancelling during agent execution raises asyncio.CancelledError cleanly."""
    async def slow_stream(request):
        yield IntelligenceChunk(text_delta="Part 1", chunk_index=0)
        await asyncio.sleep(10)
        yield IntelligenceChunk(text_delta="Part 2", chunk_index=1, is_final=True)

    provider = FakeIntelligenceProvider()
    provider.stream = slow_stream
    agent = QualificationAgent(provider=provider)

    req = AgentRequest(session_id="cancel-sess", user_utterance="Hello", turn_id=1)

    async def consume():
        async for _ in agent.run(req):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.01)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
