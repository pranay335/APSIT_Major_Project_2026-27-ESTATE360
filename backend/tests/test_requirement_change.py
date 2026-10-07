"""Tests for Phase 14 Conversational Requirement Changes and State Invalidation.
Covers:
1. configuration change detection
2. budget change detection
3. location change detection
4. multiple changes in one utterance
5. selected property invalidation
6. recommendation invalidation
7. pending site-visit invalidation
8. re-search routing via detect_turn_goal
9. stale result rejection in orchestrator
10. end-to-end requirement change flow (Recommendation -> Change -> New Search)
"""
import pytest

from app.services.agent_runtime.models import AgentHandoff, AgentRequest
from app.services.agent_runtime.orchestrator import AgentOrchestrator, detect_turn_goal
from app.services.lead.schemas import LeadStage
from app.services.voice.state import (
    ConversationGoal,
    ConversationState,
    apply_state_patch,
    detect_requirement_change,
    extract_slots_from_text,
)


def test_configuration_change_detection():
    """Detect when customer changes their mind from 3BHK to 2BHK."""
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        location="Thane",
        budget_max=15_000_000,
    )
    assert detect_requirement_change("Actually, forget the 3BHK. I want a 2BHK.", state) is True
    assert detect_requirement_change("I want a 3BHK.", state) is False


def test_budget_change_detection():
    """Detect when customer adjusts their budget."""
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="2BHK",
        location="Thane",
        budget_max=20_000_000,
    )
    assert detect_requirement_change("My budget is actually 1.5 crore now.", state) is True
    assert detect_requirement_change("That sounds good.", state) is False


def test_location_change_detection():
    """Detect when customer changes target location."""
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="2BHK",
        location="Thane",
        budget_max=15_000_000,
    )
    assert detect_requirement_change("Show me properties in Navi Mumbai instead.", state) is True
    assert detect_requirement_change("What about Thane West?", state) is False


def test_multiple_requirement_changes_in_one_utterance():
    """Detect multiple changes simultaneously and update state slots."""
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        location="Thane",
        budget_max=20_000_000,
    )
    utterance = "Actually let's look at 2BHK in Navi Mumbai under 1.2 crore."
    assert detect_requirement_change(utterance, state) is True

    # Extract slots and apply patch
    patch = extract_slots_from_text(utterance)
    assert patch.get("configuration") == "2BHK"
    assert patch.get("location") == "Navi Mumbai"
    assert patch.get("budget_max") == 12_000_000

    apply_state_patch(state, patch)
    state.invalidate_for_requirement_change()

    assert state.configuration == "2BHK"
    assert state.location == "Navi Mumbai"
    assert state.budget_max == 12_000_000
    assert state.selected_property_id is None
    assert state.goal == "property_search"


def test_selected_property_and_pending_site_visit_invalidation():
    """Verify that changing requirements invalidates selected property and pending site visit."""
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        location="Thane",
        budget_max=20_000_000,
        selected_property_id="prop_thane_lux_3bhk",
        site_visit_date="Tomorrow",
        site_visit_time="11:00 AM",
        site_visit_status="pending",
        site_visit_confirmation_pending=True,
    )

    # User changes requirements
    utterance = "Actually, forget this property. Show me 2BHK options instead."
    assert detect_requirement_change(utterance, state) is True

    state.invalidate_for_requirement_change()
    assert state.selected_property_id is None
    assert state.site_visit_confirmation_pending is False
    assert state.site_visit_status is None
    assert state.site_visit_date is None
    assert state.goal == "property_search"


def test_re_search_routing_via_detect_turn_goal():
    """Verify detect_turn_goal routes to property_search when requirements change."""
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        location="Thane",
        budget_max=20_000_000,
        selected_property_id="prop_old",
        site_visit_confirmation_pending=True,
    )

    goal = detect_turn_goal("Let's search again for a 2BHK.", state)
    assert goal == "property_search"
    assert state.selected_property_id is None
    assert state.site_visit_confirmation_pending is False


@pytest.mark.asyncio
async def test_orchestrator_invalidates_stale_metadata_on_requirement_change():
    """Verify orchestrator purges old recommendations and search results when requirements change."""
    orch = AgentOrchestrator(register_recommendation=True)
    state = ConversationState(
        stage=LeadStage.QUALIFIED,
        configuration="2BHK",
        location="Thane",
        budget_max=15_000_000,
    )
    # Simulate an existing handoff with stale search result
    orch._last_handoff = AgentHandoff(
        from_agent="property_search",
        to_agent="property_recommendation",
        reason="search_complete",
        metadata={
            "search_result": {"count": 1, "properties": [{"id": "stale_prop"}]},
            "properties": [{"id": "stale_prop"}],
        },
    )


    # Customer changes requirement: triggers invalidation
    state.invalidate_for_requirement_change()
    assert state.requirements_changed is True

    req = AgentRequest(
        session_id="sess_req_change",
        turn_id=3,
        user_utterance="Actually I want a 1BHK instead.",
        conversation_state=state,
        current_goal="property_search",
        metadata={
            "search_result": {"stale": True},
            "properties": [{"id": "stale"}],
            "recommendations": [{"id": "stale"}],
            "selected_property_id": "stale_prop",
        },
    )

    events = []
    async for evt in orch.run(req):
        events.append(evt)

    # Verify stale metadata was removed
    assert "search_result" not in req.metadata
    assert "recommendations" not in req.metadata
    assert "selected_property_id" not in req.metadata
    assert state.requirements_changed is False
    assert orch.current_agent_id == "property_search"


def test_backward_transition_allowed_for_re_search():
    """Verify backward transition from property_recommendation to property_search is valid when re-searching."""
    orch = AgentOrchestrator()
    # Direct validate_transition without re_search flag raises
    with pytest.raises(Exception):
        orch.validate_transition("property_recommendation", "property_search", allow_re_search=False)

    # With allow_re_search=True, backward transition is permitted
    assert orch.validate_transition("property_recommendation", "property_search", allow_re_search=True) is True
    assert orch.validate_transition("site_visit", "property_search", allow_re_search=True) is True
