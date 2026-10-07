"""Tests for SiteVisitAgent (Phase 12).
Verifies agent definition, slot extraction, missing field prompts, availability checking,
strict confirmation requirement before booking, and cancellation handling.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest

from app.services.agent_runtime.agents.site_visit import (
    SiteVisitAgent,
    extract_date_str,
    extract_time_str,
    is_negative_confirmation,
    is_positive_confirmation,
)
from app.services.agent_runtime.models import (
    AgentCapability,
    AgentRequest,
)
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.site_visit.models import (
    SiteVisitAvailability,
    SiteVisitBookingResult,
    SiteVisitStatus,
)
from app.services.site_visit.service import SiteVisitService
from app.services.voice.state import ConversationState

IST = ZoneInfo("Asia/Kolkata")


# ─── PART 1: Agent Definition & Confirmation Helpers ─────────────────────────

def test_site_visit_agent_definition():
    """Verify agent definition conforms to specification."""
    agent = SiteVisitAgent()
    assert agent.definition.agent_id == "site_visit"
    assert AgentCapability.SCHEDULE_FOLLOW_UP in agent.definition.capabilities
    assert "site_visit" in agent.definition.supported_goals
    assert "site_visit" in agent.definition.allowed_tools


def test_positive_confirmation_detector():
    """Verify detection of customer confirmation phrases."""
    assert is_positive_confirmation("Yes, please") is True
    assert is_positive_confirmation("Yeah confirm it") is True
    assert is_positive_confirmation("Sure, go ahead") is True
    assert is_positive_confirmation("Book it") is True
    assert is_positive_confirmation("Sounds good") is True
    assert is_positive_confirmation("No, wait") is False


def test_negative_confirmation_detector():
    """Verify detection of customer rejection or cancellation phrases."""
    assert is_negative_confirmation("No, not now") is True
    assert is_negative_confirmation("Cancel that") is True
    assert is_negative_confirmation("Don't book it") is True
    assert is_negative_confirmation("Wait, let me change date") is True
    assert is_negative_confirmation("Yes please") is False


def test_date_and_time_extractors():
    """Verify slot extraction from conversational utterances."""
    assert extract_date_str("Can we visit on Saturday?") == "Saturday"
    assert extract_date_str("How about tomorrow?") == "Tomorrow"
    assert extract_time_str("At 3 PM please") == "3 PM"
    assert extract_time_str("In the afternoon") == "afternoon"
    assert extract_time_str("Around 11:30 AM") == "11:30 AM"


# ─── PART 2: Conversational Turns & Missing Slots ─────────────────────────────

@pytest.mark.asyncio
async def test_agent_requests_missing_date():
    """When customer expresses interest in visit without date, agent prompts for day."""
    agent = SiteVisitAgent()
    req = AgentRequest(
        session_id="sv-sess-1",
        user_utterance="I want to see the property",
        current_goal="site_visit",
        conversation_state=ConversationState(),
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert "what day" in final_ev.text.lower() or "which day" in final_ev.text.lower()
    assert final_ev.payload.get("type") == "SITE_VISIT_MISSING_INFO"
    assert "preferred_date" in final_ev.payload.get("missing", [])


@pytest.mark.asyncio
async def test_agent_requests_missing_time():
    """When date is known but time is missing, agent prompts for preferred time."""
    agent = SiteVisitAgent()
    state = ConversationState(site_visit_date="Saturday")
    req = AgentRequest(
        session_id="sv-sess-2",
        user_utterance="Saturday works for me",
        current_goal="site_visit",
        conversation_state=state,
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert "what time" in final_ev.text.lower()
    assert final_ev.payload.get("type") == "SITE_VISIT_MISSING_INFO"
    assert "preferred_time" in final_ev.payload.get("missing", [])


# ─── PART 3: Availability & Two-Step Confirmation ─────────────────────────────

@pytest.mark.asyncio
async def test_agent_requires_confirmation_when_slot_is_available():
    """CRITICAL: Agent MUST NOT book on date mention; it must request confirmation."""
    agent = SiteVisitAgent()
    state = ConversationState()
    req = AgentRequest(
        session_id="sv-sess-3",
        user_utterance="I can come Saturday afternoon at 3 PM",
        current_goal="site_visit",
        conversation_state=state,
        metadata={"property_id": "grandeur_tower_a"},
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    # State must be pending confirmation, NOT booked
    assert state.site_visit_confirmation_pending is True
    assert state.site_visit_status == SiteVisitStatus.PENDING_CONFIRMATION.value

    # Spoken output must ask to confirm
    assert "would you like me to confirm" in final_ev.text.lower() or "available" in final_ev.text.lower()
    assert final_ev.payload.get("type") == "SITE_VISIT_CONFIRMATION_REQUIRED"
    assert final_ev.payload.get("available") is True


@pytest.mark.asyncio
async def test_agent_books_only_after_explicit_confirmation():
    """Only after explicit positive confirmation does booking happen."""
    agent = SiteVisitAgent()
    state = ConversationState(
        selected_property_id="grandeur_tower_a",
        site_visit_date="Saturday",
        site_visit_time="3 PM",
        site_visit_confirmation_pending=True,  # pending confirmation
        site_visit_status=SiteVisitStatus.PENDING_CONFIRMATION.value,
    )

    req = AgentRequest(
        session_id="sv-sess-4",
        lead_id="lead_777",
        user_utterance="Yes, please go ahead and book it",
        current_goal="site_visit",
        conversation_state=state,
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    # State must now be booked and confirmation flag reset
    assert state.site_visit_status == SiteVisitStatus.BOOKED.value
    assert state.site_visit_confirmation_pending is False

    # Spoken output confirms booking
    assert "booked" in final_ev.text.lower()
    assert final_ev.payload.get("type") == "SITE_VISIT_BOOKED"
    assert final_ev.payload.get("booking") is not None


@pytest.mark.asyncio
async def test_agent_cancels_when_customer_declines_confirmation():
    """When customer declines or cancels during pending confirmation, visit is cancelled."""
    agent = SiteVisitAgent()
    state = ConversationState(
        selected_property_id="grandeur_tower_a",
        site_visit_date="Saturday",
        site_visit_time="3 PM",
        site_visit_confirmation_pending=True,
        site_visit_status=SiteVisitStatus.PENDING_CONFIRMATION.value,
    )

    req = AgentRequest(
        session_id="sv-sess-5",
        user_utterance="No, wait, don't book it yet",
        current_goal="site_visit",
        conversation_state=state,
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert state.site_visit_status == SiteVisitStatus.CANCELLED.value
    assert state.site_visit_confirmation_pending is False
    assert "have not booked" in final_ev.text.lower()
    assert final_ev.payload.get("type") == "SITE_VISIT_CANCELLED"


@pytest.mark.asyncio
async def test_agent_handles_unavailable_slot():
    """When requested slot is unavailable, agent informs customer and suggests alternatives."""
    agent = SiteVisitAgent()
    state = ConversationState()
    req = AgentRequest(
        session_id="sv-sess-6",
        user_utterance="Can I visit this Saturday at 11:30 PM?",  # Outside office hours
        current_goal="site_visit",
        conversation_state=state,
        metadata={"property_id": "grandeur_tower_a"},
    )

    events = [ev async for ev in agent.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert state.site_visit_status == SiteVisitStatus.UNAVAILABLE.value
    assert state.site_visit_confirmation_pending is False
    assert "not available" in final_ev.text.lower() or "office hours" in final_ev.text.lower()
    assert final_ev.payload.get("type") == "SITE_VISIT_AVAILABILITY"
    assert final_ev.payload.get("available") is False
