"""Tests for HumanEscalationAgent and Phase 12 Orchestrator Transitions.
Verifies agent definition, escalation triggers (negotiation, frustration, complex query, human request),
context preservation, and orchestrator graph transitions (recommendation -> site_visit / human_escalation).
"""
import pytest

from app.services.agent_runtime.agents.human_escalation import (
    HumanEscalationAgent,
    detect_escalation_reason,
)
from app.services.agent_runtime.agents.property_recommendation import PropertyRecommendationAgent
from app.services.agent_runtime.agents.site_visit import SiteVisitAgent
from app.services.agent_runtime.models import (
    AgentCapability,
    AgentHandoff,
    AgentRequest,
    UnsupportedAgentTransitionError,
)
from app.services.agent_runtime.orchestrator import AgentOrchestrator
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.human_escalation.models import EscalationReason
from app.services.property_recommendation.models import (
    PropertyRecommendationResult,
    RecommendedProperty,
)
from app.services.voice.state import ConversationState


# ─── PART 1: Agent Definition & Deterministic Detection ───────────────────────

def test_human_escalation_agent_definition():
    """Verify HumanEscalationAgent definition conforms to specification."""
    agent = HumanEscalationAgent()
    assert agent.definition.agent_id == "human_escalation"
    assert AgentCapability.TRANSFER_HUMAN in agent.definition.capabilities
    assert "human_escalation" in agent.definition.supported_goals
    assert "human_escalation" in agent.definition.allowed_tools


def test_detect_escalation_reason_triggers():
    """Verify deterministic trigger detection from utterances."""
    state = ConversationState()

    # Negotiation
    assert detect_escalation_reason("Can I negotiate the price?", state) == EscalationReason.NEGOTIATION_REQUEST
    assert detect_escalation_reason("Is there any discount available?", state) == EscalationReason.NEGOTIATION_REQUEST

    # Frustration
    assert detect_escalation_reason("This is useless, stop repeating!", state) == EscalationReason.CUSTOMER_FRUSTRATION

    # Complex legal query
    assert detect_escalation_reason("What about the title deed legal clearance?", state) == EscalationReason.COMPLEX_QUERY

    # High-value lead
    high_val_state = ConversationState(budget_max=15_000_000)
    assert detect_escalation_reason("I want to speak with a specialist", high_val_state) == EscalationReason.HIGH_VALUE_LEAD

    # Standard human request
    assert detect_escalation_reason("Can I speak with a real person?", state) == EscalationReason.CUSTOMER_REQUESTED_HUMAN


# ─── PART 2: Conversational Execution & Context Preservation ──────────────────

@pytest.mark.asyncio
async def test_escalation_agent_negotiation_flow():
    """Verify agent handles negotiation request and emits structured transfer event."""
    agent = HumanEscalationAgent()
    state = ConversationState(
        lead_id="lead_101",
        selected_property_id="tower_b_302",
        budget_max=9_000_000,
        location="Thane",
    )
    req = AgentRequest(
        session_id="esc-sess-1",
        user_utterance="Can I talk to someone about negotiating the price?",
        current_goal="human_escalation",
        conversation_state=state,
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert final_ev.type == AgentRuntimeEventType.TRANSFER_REQUEST
    assert "negotiation" in final_ev.text.lower()
    assert final_ev.payload["type"] == "HUMAN_ESCALATION_REQUEST"
    assert final_ev.payload["reason"] == "negotiation_request"
    assert final_ev.payload["target_team"] == "sales_negotiation_desk"
    assert final_ev.payload["context"]["selected_property_id"] == "tower_b_302"


@pytest.mark.asyncio
async def test_escalation_agent_complex_query_flow():
    """Verify agent handles complex query with proper advisory desk routing."""
    agent = HumanEscalationAgent()
    req = AgentRequest(
        session_id="esc-sess-2",
        user_utterance="Are there any pending court litigations on this land parcel?",
        current_goal="human_escalation",
        conversation_state=ConversationState(),
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert final_ev.type == AgentRuntimeEventType.TRANSFER_REQUEST
    assert final_ev.payload["reason"] == "complex_query"
    assert final_ev.payload["target_team"] == "legal_and_advisory_desk"


# ─── PART 3: Orchestrator Graph & Transitions (Phase 12) ──────────────────────

def test_orchestrator_allowed_transitions_graph():
    """Verify the Phase 12 transition whitelist."""
    orch = AgentOrchestrator()

    # Allowed transitions
    assert orch.validate_transition("qualification", "property_search") is True
    assert orch.validate_transition("qualification", "property_recommendation") is True
    assert orch.validate_transition("qualification", "human_escalation") is True
    assert orch.validate_transition("property_search", "property_recommendation") is True
    assert orch.validate_transition("property_search", "human_escalation") is True
    assert orch.validate_transition("property_recommendation", "site_visit") is True
    assert orch.validate_transition("property_recommendation", "human_escalation") is True
    assert orch.validate_transition("site_visit", "human_escalation") is True

    # Unauthorized transitions rejected
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("site_visit", "property_search")

    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("human_escalation", "qualification")

    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("qualification", "site_visit")


@pytest.mark.asyncio
async def test_orchestrator_routes_to_site_visit_agent():
    """Verify orchestrator selects and runs SiteVisitAgent when registered."""
    orch = AgentOrchestrator(register_site_visit=True)
    state = ConversationState(selected_property_id="grandeur_1")
    agent = orch.select_agent("site_visit", state)
    assert isinstance(agent, SiteVisitAgent)
    assert agent.definition.agent_id == "site_visit"


@pytest.mark.asyncio
async def test_orchestrator_routes_to_human_escalation_agent():
    """Verify orchestrator selects and runs HumanEscalationAgent when registered."""
    orch = AgentOrchestrator(register_escalation=True)
    state = ConversationState()
    agent = orch.select_agent("human_escalation", state)
    assert isinstance(agent, HumanEscalationAgent)
    assert agent.definition.agent_id == "human_escalation"


@pytest.mark.asyncio
async def test_end_to_end_recommendation_to_site_visit():
    """End-to-end handoff flow: recommendation completes, customer asks to visit, site visit agent runs."""
    orch = AgentOrchestrator(register_recommendation=True, register_site_visit=True)

    # 1. Turn 1: Customer asks to see recommended property
    state = ConversationState(selected_property_id="estate360_grandeur")
    req = AgentRequest(
        session_id="e2e-sv-1",
        user_utterance="I want to see it this Saturday at 3 PM",
        current_goal="site_visit",
        conversation_state=state,
        metadata={"property_id": "estate360_grandeur"},
    )

    events = [ev async for ev in orch.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert state.site_visit_confirmation_pending is True
    assert "would you like me to confirm" in final_ev.text.lower() or "available" in final_ev.text.lower()


@pytest.mark.asyncio
async def test_end_to_end_recommendation_to_human_escalation():
    """End-to-end flow: from recommendation context, customer requests price negotiation."""
    orch = AgentOrchestrator(register_recommendation=True, register_escalation=True)

    state = ConversationState(selected_property_id="estate360_grandeur", budget_max=12_000_000)
    req = AgentRequest(
        session_id="e2e-esc-1",
        user_utterance="Can I talk to someone about negotiating the price?",
        current_goal="human_escalation",
        conversation_state=state,
    )

    events = [ev async for ev in orch.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert final_ev.type == AgentRuntimeEventType.TRANSFER_REQUEST
    assert final_ev.payload["type"] == "HUMAN_ESCALATION_REQUEST"
    assert final_ev.payload["reason"] == "negotiation_request"
    assert "specialist" in final_ev.text.lower()
