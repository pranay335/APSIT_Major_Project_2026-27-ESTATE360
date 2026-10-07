"""Agent Runtime Boundary — Framework-Agnostic Interface.
Phase 8 — Decouples real-time voice streaming from multi-agent orchestration,
supporting future LangGraph, CrewAI, AutoGen, or custom agent graphs.
"""
import asyncio
from enum import Enum
from typing import Any, AsyncIterator, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.services.voice.context import ConversationContext
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
    create_intelligence_provider,
)
from app.services.voice.state import ConversationState


class AgentRuntimeEventType(str, Enum):
    """Typed events emitted by an agent runtime during conversational execution."""
    TEXT_DELTA = "text_delta"
    STATE_UPDATE = "state_update"
    TOOL_CALL = "tool_call"
    TRANSFER_REQUEST = "transfer_request"
    RECOMMENDATION = "recommendation"
    FOLLOW_UP = "follow_up"
    FINAL = "final"
    ERROR = "error"


class AgentRuntimeEvent(BaseModel):
    """Normalized event envelope emitted by the agent runtime."""
    event_type: AgentRuntimeEventType
    text: str = ""
    payload: Any = None
    is_final: bool = False
    session_id: str | None = None
    sequence_number: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def type(self) -> AgentRuntimeEventType:
        return self.event_type

    @property
    def text_delta(self) -> str:
        return self.text

    @property
    def error_message(self) -> str:
        return self.text if self.event_type == AgentRuntimeEventType.ERROR else ""


class AgentRuntimeRequest(BaseModel):
    """Normalized request envelope passed from the voice pipeline to the agent runtime."""
    session_id: str | None = None
    call_id: str | None = None
    lead_id: str | None = None
    user_utterance: str
    turn_id: int = 0
    goal: str = "qualification"
    current_goal: str | None = None
    conversation_state: ConversationState | None = None
    conversation_context: ConversationContext | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


@runtime_checkable
class AgentRuntime(Protocol):
    """Framework-agnostic contract for conversational agent runtimes.

    A runtime consumes an AgentRuntimeRequest and yields an async stream
    of typed AgentRuntimeEvents. It has no direct knowledge of Twilio,
    Deepgram, WebSockets, or raw audio.
    """

    async def run(
        self,
        request: AgentRuntimeRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Executes agent logic and yields typed runtime events."""
        ...


class DefaultAgentRuntime:
    """Standard framework-agnostic runtime that bridges the voice pipeline to the AgentOrchestrator.

    Maintains backwards compatibility with Phase 5 IntelligenceProvider and Phase 8 AgentRuntime
    while delegating execution to the AgentOrchestrator and QualificationAgent.
    """

    def __init__(
        self,
        provider: IntelligenceProvider | None = None,
        orchestrator: Any | None = None,
        register_recommendation: bool = True,
        register_site_visit: bool = True,
        register_escalation: bool = True,
    ):
        self._provider = provider or create_intelligence_provider()
        if orchestrator is not None:
            self._orchestrator = orchestrator
        else:
            from app.services.agent_runtime.orchestrator import AgentOrchestrator
            self._orchestrator = AgentOrchestrator(
                provider=self._provider,
                target_agent="property_search",
                register_recommendation=register_recommendation,
                register_site_visit=register_site_visit,
                register_escalation=register_escalation,
            )

    @property
    def orchestrator(self):
        return self._orchestrator

    async def run(
        self,
        request: AgentRuntimeRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Translates request envelope and streams typed events from the AgentOrchestrator."""
        from app.services.agent_runtime.models import AgentRequest
        from app.services.agent_runtime.orchestrator import detect_turn_goal
        from app.services.voice.state import LeadStage

        conv_state = request.conversation_state or ConversationState(
            session_id=request.session_id or request.call_id or "default"
        )
        if request.conversation_context:
            conv_ctx = request.conversation_context
        else:
            from app.services.voice.context import ContextManager
            mgr = ContextManager()
            conv_ctx = mgr.build_context(
                state=conv_state,
                recent_messages=[],
                current_user_utterance=request.user_utterance,
            )

        # Resolve active goal with intent detection and state stage awareness
        active_goal = request.current_goal or request.goal
        if not active_goal or (active_goal in ("qualification", "configuration", "budget", "location", "timeline") and conv_state.stage == LeadStage.QUALIFIED):
            active_goal = detect_turn_goal(request.user_utterance, conv_state, current_goal=conv_state.goal)
        elif not active_goal:
            active_goal = conv_state.goal or "qualification"

        agent_req = AgentRequest(
            session_id=request.session_id,
            call_id=request.call_id,
            lead_id=request.lead_id,
            user_utterance=request.user_utterance,
            turn_id=request.turn_id,
            conversation_state=conv_state,
            conversation_context=conv_ctx,
            current_goal=active_goal,
            current_stage=conv_state.stage.value if hasattr(conv_state.stage, "value") else str(conv_state.stage),
            metadata=request.metadata or {},
        )

        async for event in self._orchestrator.run(agent_req):
            yield event


def get_agent_runtime(provider: IntelligenceProvider | None = None) -> AgentRuntime:
    """Factory returning an initialized AgentRuntime."""
    return DefaultAgentRuntime(provider=provider)
