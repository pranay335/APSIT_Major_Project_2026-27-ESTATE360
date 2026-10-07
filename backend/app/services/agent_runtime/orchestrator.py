"""Agent Orchestrator.
Phase 9 — Application-controlled, deterministic agent routing and lifecycle management.
Coordinates agent selection, handoff validation, and event streaming.
"""
import asyncio
import re
from typing import Any, AsyncIterator

from app.services.agent_runtime.agents.property_search import PropertySearchAgent
from app.services.agent_runtime.agents.qualification import QualificationAgent
from app.services.agent_runtime.models import (
    Agent,
    AgentHandoff,
    AgentRequest,
    AgentUnavailableError,
    UnsupportedAgentError,
    UnsupportedAgentTransitionError,
)
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
)
from app.services.voice.intelligence import IntelligenceProvider
from app.services.voice.state import ConversationState, LeadStage


def detect_turn_goal(utterance: str, state: ConversationState, current_goal: str | None = None) -> str:
    """Deterministically identifies the appropriate agent goal from user utterance and state."""
    text = (utterance or "").strip().lower()

    # 1. Human escalation takes precedence if triggered
    if re.search(r'\b(negotiat\w*|discount\w*|cheaper|lower price|reduce price|best price|bargain\w*|deal on price|special price|talk to\s+(?:a\s+)?human|speak to\s+(?:a\s+)?human|real person|human agent|call a person|operator|supervisor|representative|advisor|manager)\b|speak to\s+(?:an?\s+)?agent|talk to\s+(?:an?\s+)?agent', text):
        return "human_escalation"

    # 2. Phase 14: Requirement changes or re-search requests take precedence over site visits/recommendations
    from app.services.voice.state import detect_requirement_change
    if detect_requirement_change(utterance, state):
        state.invalidate_for_requirement_change()
        return "property_search"

    # 3. Site visit booking / confirmation / scheduling
    if state.site_visit_confirmation_pending:
        return "site_visit"
    if re.search(r'\b(visit|see it|schedule a visit|book a visit|site visit|come by|take a tour|tour the property)\b', text):
        return "site_visit"

    # 4. If explicit goal passed and not qualification when already qualified
    if current_goal and current_goal not in ("qualification", "configuration", "budget", "location", "timeline"):
        return current_goal

    # 5. If already qualified, check state.goal or default to next agent in graph
    if state.stage == LeadStage.QUALIFIED:
        if state.selected_property_id and any(w in text for w in ("visit", "saturday", "sunday", "tomorrow", "afternoon", "morning", "evening")):
            return "site_visit"
        if state.goal and state.goal != "qualification":
            return state.goal
        return "property_search"

    return current_goal or "qualification"


class AgentOrchestrator:
    """Central orchestrator responsible for routing conversational turns to specialized agents.

    Enforces application-level control over agent transitions and prevents unverified
    or arbitrary agent handoffs by the language model.
    """

    def __init__(
        self,
        provider: IntelligenceProvider | None = None,
        search_service: Any | None = None,
        recommendation_service: Any | None = None,
        site_visit_service: Any | None = None,
        escalation_service: Any | None = None,
        target_agent: str = "property_recommendation",
        register_recommendation: bool = False,
        register_site_visit: bool = False,
        register_escalation: bool = False,
    ):
        self._provider = provider
        self._agents: dict[str, Agent] = {
            "qualification": QualificationAgent(provider=provider, target_agent=target_agent),
            "property_search": PropertySearchAgent(provider=provider, search_service=search_service),
        }
        if register_recommendation:
            from app.services.agent_runtime.agents.property_recommendation import PropertyRecommendationAgent
            self._agents["property_recommendation"] = PropertyRecommendationAgent(
                recommendation_service=recommendation_service, provider=provider
            )
        if register_site_visit:
            from app.services.agent_runtime.agents.site_visit import SiteVisitAgent
            self._agents["site_visit"] = SiteVisitAgent(
                site_visit_service=site_visit_service, provider=provider
            )
        if register_escalation:
            from app.services.agent_runtime.agents.human_escalation import HumanEscalationAgent
            self._agents["human_escalation"] = HumanEscalationAgent(
                escalation_service=escalation_service, provider=provider
            )

        self._current_agent_id: str = "qualification"
        self._last_handoff: AgentHandoff | None = None

        # Authoritative graph of allowed inter-agent transitions
        self._allowed_transitions: dict[str, list[str]] = {
            "qualification": ["property_search", "property_recommendation", "human_escalation"],
            "property_search": ["property_recommendation", "human_escalation"],
            "property_recommendation": ["site_visit", "human_escalation"],
            "site_visit": ["human_escalation"],
            "human_escalation": [],
        }



    @property
    def current_agent_id(self) -> str:
        return self._current_agent_id

    @property
    def last_handoff(self) -> AgentHandoff | None:
        return self._last_handoff

    def register_agent(self, agent: Agent) -> None:
        """Registers a new agent into the orchestrator registry."""
        self._agents[agent.definition.agent_id] = agent

    def get_agent(self, agent_id: str) -> Agent:
        """Retrieves a registered agent by ID or raises UnsupportedAgentError."""
        if agent_id not in self._agents:
            raise UnsupportedAgentError(f"Agent '{agent_id}' is not registered or supported.")
        return self._agents[agent_id]

    def select_agent(self, goal: str | None, state: ConversationState) -> Agent:
        """Deterministically selects the active agent based on application goal and state."""
        normalized_goal = (goal or "qualification").lower().strip()

        if normalized_goal in ("configuration", "budget", "location", "timeline", "qualification"):
            if state.stage == LeadStage.QUALIFIED:
                if state.site_visit_confirmation_pending and "site_visit" in self._agents:
                    return self.get_agent("site_visit")
                if self._last_handoff and self._last_handoff.to_agent in self._agents:
                    return self._agents[self._last_handoff.to_agent]
                if state.goal and state.goal != "qualification":
                    return self.select_agent(state.goal, state)
                return self.get_agent("property_search")
            return self.get_agent("qualification")
        elif normalized_goal in ("property_search", "search", "inventory_search"):
            return self.get_agent("property_search")
        elif normalized_goal in ("property_recommendation", "property_discovery", "recommendation"):
            if "property_recommendation" in self._agents:
                return self._agents["property_recommendation"]
            raise AgentUnavailableError(
                "Agent 'property_recommendation' is not implemented in this phase. "
                "Property recommendation execution is deferred."
            )
        elif normalized_goal in ("site_visit", "visit", "schedule_visit"):
            if "site_visit" in self._agents:
                return self._agents["site_visit"]
            raise AgentUnavailableError(
                "Agent 'site_visit' is not registered or deferred in this configuration."
            )
        elif normalized_goal in ("human_escalation", "escalation", "transfer"):
            if "human_escalation" in self._agents:
                return self._agents["human_escalation"]
            raise AgentUnavailableError(
                "Agent 'human_escalation' is not registered or deferred in this configuration."
            )
        else:
            raise UnsupportedAgentError(f"No agent registered for goal '{goal}'.")

    def validate_transition(self, from_agent: str, to_agent: str, allow_re_search: bool = False) -> bool:
        """Validates that a proposed transition conforms to the orchestrator's security boundary.
        If allow_re_search is True, permits backward transitions to property_search when customer requirements change.
        """
        allowed = list(self._allowed_transitions.get(from_agent, []))
        if allow_re_search and to_agent == "property_search" and from_agent in ("property_recommendation", "site_visit"):
            allowed.append("property_search")

        if to_agent not in allowed:
            raise UnsupportedAgentTransitionError(
                f"Unauthorized agent transition from '{from_agent}' to '{to_agent}'."
            )
        return True


    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        try:
            agent = self.select_agent(request.current_goal, request.conversation_state)
            new_agent_id = agent.definition.agent_id

            is_re_search = bool(request.conversation_state and getattr(request.conversation_state, "requirements_changed", False))

            if (
                self._current_agent_id
                and self._current_agent_id != new_agent_id
                and self._last_handoff is not None
            ):
                self.validate_transition(self._current_agent_id, new_agent_id, allow_re_search=is_re_search)
            self._current_agent_id = new_agent_id


            # Phase 14: If requirements changed, invalidate stale search and recommendation metadata
            if request.conversation_state and getattr(request.conversation_state, "requirements_changed", False):
                from app.services.voice.observability import log_voice_event
                log_voice_event("requirements_changed", {
                    "session_id": request.session_id,
                    "lead_id": request.lead_id,
                    "new_config": request.conversation_state.configuration,
                    "new_location": request.conversation_state.location,
                    "new_budget": request.conversation_state.format_budget_display(),
                })
                log_voice_event("search_invalidated", {"session_id": request.session_id})
                log_voice_event("recommendation_invalidated", {"session_id": request.session_id})
                self._last_handoff = None
                request.metadata.pop("search_result", None)
                request.metadata.pop("properties", None)
                request.metadata.pop("recommendations", None)
                request.metadata.pop("selected_property_id", None)
                request.conversation_state.requirements_changed = False

            # Propagate handoff metadata if transitioning from property_search
            if self._last_handoff and self._last_handoff.from_agent == "property_search":
                if "search_result" not in request.metadata and "search_result" in self._last_handoff.metadata:
                    request.metadata["search_result"] = self._last_handoff.metadata["search_result"]
                if "properties" not in request.metadata and "properties" in self._last_handoff.metadata:
                    request.metadata["properties"] = self._last_handoff.metadata["properties"]

            # Propagate handoff metadata if transitioning from property_recommendation
            if self._last_handoff and self._last_handoff.from_agent == "property_recommendation":
                if "recommendations" not in request.metadata and "recommendations" in self._last_handoff.metadata:
                    request.metadata["recommendations"] = self._last_handoff.metadata["recommendations"]
                if "selected_property_id" not in request.metadata and "selected_property_id" in self._last_handoff.metadata:
                    request.metadata["selected_property_id"] = self._last_handoff.metadata["selected_property_id"]


            async for event in agent.run(request):
                if event.payload and isinstance(event.payload, dict):
                    if event.payload.get("type") == "HANDOFF" or "handoff" in event.payload:
                        handoff_data = event.payload.get("handoff") or event.payload
                        to_agent = handoff_data.get("to_agent")
                        if to_agent:
                            self.validate_transition(self._current_agent_id, to_agent)
                        self._last_handoff = AgentHandoff.model_validate(handoff_data)

                yield event

        except asyncio.CancelledError:
            raise
        except Exception as e:
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.ERROR,
                text=str(e),
                session_id=request.session_id,
                is_final=True,
                metadata={"error_type": type(e).__name__},
            )
