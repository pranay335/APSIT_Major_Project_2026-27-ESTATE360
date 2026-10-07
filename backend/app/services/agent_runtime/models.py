"""Agent Abstraction & Capability Models.
Phase 9 — Framework-agnostic agent models, capability declarations,
and handoff definitions for the Estate360 Agent Runtime.
"""
from enum import Enum
from typing import Any, AsyncIterator, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.services.agent_runtime.runtime import AgentRuntimeEvent
from app.services.voice.context import ConversationContext
from app.services.voice.state import ConversationState


class AgentCapability(str, Enum):
    """Typed agent capabilities per Phase 9 specification.
    Only QUALIFY_CUSTOMER is implemented in Phase 9; others are declarations for future phases.
    """
    QUALIFY_CUSTOMER = "qualify_customer"
    ANSWER_GENERAL_QUESTION = "answer_general_question"
    RECOMMEND_PROPERTY = "recommend_property"
    SEARCH_PROPERTY = "search_property"
    PROPERTY_SEARCH = "property_search"
    UPDATE_CRM = "update_crm"
    TRANSFER_HUMAN = "transfer_human"
    SCHEDULE_FOLLOW_UP = "schedule_follow_up"


class AgentDefinition(BaseModel):
    """Declarative specification describing an agent's identity, capabilities, and boundaries."""
    agent_id: str
    name: str
    description: str
    capabilities: list[AgentCapability] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    supported_goals: list[str] = Field(default_factory=list)


class AgentHandoff(BaseModel):
    """Structured representation of an agent transition request."""
    from_agent: str
    to_agent: str
    reason: str
    qualification_complete: bool = True
    state_snapshot: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentRequest(BaseModel):
    """Execution context and input payload provided to an agent during a conversational turn."""
    session_id: str | None = None
    call_id: str | None = None
    lead_id: str | None = None
    user_utterance: str
    turn_id: int = 0
    conversation_state: ConversationState = Field(default_factory=ConversationState)
    conversation_context: ConversationContext | None = None
    current_goal: str = "qualification"
    current_stage: str = "New"
    relevant_memory: str | None = None
    previous_agent: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentResult(BaseModel):
    """Terminal outcome of an agent's execution turn."""
    agent_id: str
    completed: bool = False
    handoff: AgentHandoff | None = None
    final_state: ConversationState | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# ─── Exceptions ───────────────────────────────────────────────────────────────

class AgentRuntimeError(Exception):
    """Base exception for agent runtime failures."""


class UnsupportedAgentError(AgentRuntimeError):
    """Raised when an unconfigured or unknown agent is requested."""


class UnsupportedAgentTransitionError(AgentRuntimeError):
    """Raised when an unauthorized or invalid agent handoff is attempted."""


class AgentUnavailableError(AgentRuntimeError):
    """Raised when a valid future agent target is requested but not yet implemented."""


# ─── Protocol Contract ────────────────────────────────────────────────────────

@runtime_checkable
class Agent(Protocol):
    """Framework-agnostic interface for conversational agents."""
    definition: AgentDefinition

    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Executes agent turn logic and yields streaming runtime events."""
        ...
