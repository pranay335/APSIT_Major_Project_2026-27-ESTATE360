"""Tests for Phase 8 AgentRuntime boundary.
Verifies the framework-agnostic AgentRuntime protocol, request envelopes, typed event streaming,
and compatibility with IntelligenceProvider.
"""
import pytest
from typing import AsyncIterator

from app.services.agent_runtime.runtime import (
    AgentRuntime,
    AgentRuntimeEvent,
    AgentRuntimeEventType,
    AgentRuntimeRequest,
    DefaultAgentRuntime,
    get_agent_runtime,
)
from app.services.voice.context import ConversationContext
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.state import ConversationState


class FakeAgentRuntime:
    """A fake AgentRuntime implementation to verify protocol compliance."""

    async def run(
        self,
        request: AgentRuntimeRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text="Hello ",
            session_id=request.session_id,
            sequence_number=0,
        )
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text="world!",
            session_id=request.session_id,
            sequence_number=1,
        )
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.FINAL,
            text="",
            session_id=request.session_id,
            sequence_number=2,
            payload={"full_text": "Hello world!"},
        )


class FakeIntelligenceProvider:
    """A fake IntelligenceProvider for testing DefaultAgentRuntime."""

    def __init__(self, chunks: list[str] | None = None, raise_error: Exception | None = None):
        self.chunks = chunks or ["Looking ", "for ", "a villa."]
        self.raise_error = raise_error

    async def stream(self, request: IntelligenceRequest) -> AsyncIterator[IntelligenceChunk]:
        if self.raise_error:
            raise self.raise_error
        for idx, token in enumerate(self.chunks):
            yield IntelligenceChunk(
                text_delta=token,
                chunk_index=idx,
                is_final=(idx == len(self.chunks) - 1),
            )


@pytest.mark.asyncio
async def test_agent_runtime_protocol_compliance():
    """Verify that a class with `run(request)` fulfills the AgentRuntime protocol."""
    runtime = FakeAgentRuntime()
    assert isinstance(runtime, AgentRuntime)

    req = AgentRuntimeRequest(
        session_id="stream-123",
        turn_id=1,
        user_utterance="Hi",
    )
    events = [event async for event in runtime.run(req)]
    assert len(events) == 3
    assert events[0].type == AgentRuntimeEventType.TEXT_DELTA
    assert events[0].text_delta == "Hello "
    assert events[1].text_delta == "world!"
    assert events[2].type == AgentRuntimeEventType.FINAL


def test_agent_runtime_request_envelope():
    """Verify that AgentRuntimeRequest holds all telephony-decoupled context."""
    state = ConversationState(session_id="stream-xyz")
    state.configuration = "3BHK"
    ctx = ConversationContext(
        system_instructions="Instruction",
        customer_facts="Facts",
        question_state="Questions",
        current_user_utterance="I want a 3BHK in Thane",
        current_goal="qualification",
    )

    req = AgentRuntimeRequest(
        session_id="stream-xyz",
        turn_id=2,
        lead_id="lead-456",
        user_utterance="I want a 3BHK in Thane",
        conversation_context=ctx,
        conversation_state=state,
        current_goal="configuration",
        metadata={"custom_key": "custom_val"},
    )

    assert req.session_id == "stream-xyz"
    assert req.turn_id == 2
    assert req.lead_id == "lead-456"
    assert req.user_utterance == "I want a 3BHK in Thane"
    assert req.current_goal == "configuration"
    assert req.conversation_state.configuration == "3BHK"
    assert req.metadata["custom_key"] == "custom_val"


def test_runtime_events_typed_and_ordered():
    """Verify typed runtime event specifications."""
    expected_event_types = {
        "text_delta",
        "state_update",
        "tool_call",
        "transfer_request",
        "recommendation",
        "follow_up",
        "final",
        "error",
    }
    actual_event_types = {e.value for e in AgentRuntimeEventType}
    assert expected_event_types == actual_event_types

    event = AgentRuntimeEvent(
        event_type=AgentRuntimeEventType.STATE_UPDATE,
        payload={"budget": "1.5 Cr"},
        session_id="sess-1",
        sequence_number=5,
    )
    assert event.type == AgentRuntimeEventType.STATE_UPDATE
    assert event.payload["budget"] == "1.5 Cr"
    assert event.sequence_number == 5


@pytest.mark.asyncio
async def test_default_agent_runtime_delegates_to_intelligence_provider():
    """Verify that DefaultAgentRuntime translates requests and streams typed AgentRuntimeEvent objects."""
    fake_provider = FakeIntelligenceProvider(chunks=["Understood, ", "budget ", "is noted."])
    runtime = DefaultAgentRuntime(provider=fake_provider)
    assert isinstance(runtime, AgentRuntime)

    req = AgentRuntimeRequest(
        session_id="stream-test",
        turn_id=1,
        user_utterance="My budget is 2 crore",
    )

    events: list[AgentRuntimeEvent] = []
    async for ev in runtime.run(req):
        events.append(ev)

    assert len(events) == 4
    assert events[0].type == AgentRuntimeEventType.TEXT_DELTA
    assert events[0].text_delta == "Understood, "
    assert events[1].type == AgentRuntimeEventType.TEXT_DELTA
    assert events[1].text_delta == "budget "
    assert events[2].type == AgentRuntimeEventType.TEXT_DELTA
    assert events[2].text_delta == "is noted."

    final_event = events[3]
    assert final_event.type == AgentRuntimeEventType.FINAL
    assert final_event.payload["full_text"] == "Understood, budget is noted."
    assert final_event.sequence_number == 3


@pytest.mark.asyncio
async def test_default_agent_runtime_error_handling():
    """Verify that errors during provider generation yield an ERROR event."""
    fake_provider = FakeIntelligenceProvider(raise_error=RuntimeError("Provider failure"))
    runtime = DefaultAgentRuntime(provider=fake_provider)

    req = AgentRuntimeRequest(session_id="err-sess", turn_id=1, user_utterance="Hello")
    events = [ev async for ev in runtime.run(req)]

    assert len(events) == 1
    assert events[0].type == AgentRuntimeEventType.ERROR
    assert "Provider failure" in events[0].error_message


def test_agent_runtime_factory():
    """Verify get_agent_runtime returns a valid runtime instance."""
    provider = FakeIntelligenceProvider()
    runtime = get_agent_runtime(provider=provider)
    assert isinstance(runtime, AgentRuntime)
