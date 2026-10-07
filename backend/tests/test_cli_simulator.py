"""Phase 19 — Tests for CLI Conversation/Voice Agent Simulator.
Validates the CLI adapter boundary, command handling, state preservation,
deterministic qualification, Indian budget parsing, requirement changes,
human escalation, memory isolation, and logical cancellation.
"""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.cli import CLISession, print_startup_banner
from app.core.config import settings
from app.services.agent_runtime.runtime import (
    AgentRuntimeEventType,
    DefaultAgentRuntime,
)
from app.services.lead.schemas import LeadStage
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.prompts import DISCLOSURE_STATEMENT


class MockFastIntelligenceProvider(IntelligenceProvider):
    """Fast, deterministic intelligence provider for unit testing the CLI runtime."""

    def __init__(self, response_text: str = "Certainly, I can help you with that."):
        self.response_text = response_text

    async def stream(self, request: IntelligenceRequest):
        for token in self.response_text.split(" "):
            yield IntelligenceChunk(text_delta=token + " ", is_final=False)
            await asyncio.sleep(0.001)
        yield IntelligenceChunk(text_delta="", is_final=True)


class HangingIntelligenceProvider(IntelligenceProvider):
    """Intelligence provider that simulates slow streaming to test logical cancellation."""

    def __init__(self, started_event: asyncio.Event | None = None):
        self.started_event = started_event

    async def stream(self, request: IntelligenceRequest):
        yield IntelligenceChunk(text_delta="This ", is_final=False)
        if self.started_event:
            self.started_event.set()
        try:
            await asyncio.sleep(10.0)
            yield IntelligenceChunk(text_delta="should never be reached", is_final=True)
        except asyncio.CancelledError:
            raise


@pytest.fixture
def mock_runtime():
    """Provides a DefaultAgentRuntime backed by the fast mock provider."""
    provider = MockFastIntelligenceProvider()
    return DefaultAgentRuntime(provider=provider)


@pytest.fixture
def cli_session(mock_runtime):
    """Provides an initialized CLISession instance."""
    return CLISession(
        session_id="test_session_19",
        lead_id="test_lead_19",
        provider=mock_runtime._provider,
        runtime=mock_runtime,
    )


def test_cli_startup_banner(capsys):
    """Verifies that the startup banner prints the required info and does NOT leak keys."""
    print_startup_banner()
    captured = capsys.readouterr().out

    assert "ESTATE360 CLI VOICE AGENT" in captured
    assert "MODE: REAL" in captured
    assert "PROVIDER: Groq via IntelligenceProvider" in captured
    assert "MODEL:" in captured
    # Ensure no secrets or API keys are printed
    if settings.estate360_groq_api_key:
        assert settings.estate360_groq_api_key not in captured


def test_cli_local_commands(cli_session):
    """Verifies that local /commands are handled cleanly and not sent to the LLM."""
    # /help
    quit_flag, msg = cli_session.handle_command("/help")
    assert quit_flag is False
    assert "/help" in msg
    assert "/status" in msg
    assert "/state" in msg
    assert "/summary" in msg
    assert "/quit" in msg

    # /status
    quit_flag, msg = cli_session.handle_command("/status")
    assert quit_flag is False
    assert "test_session_19" in msg
    assert "Turn Count:" in msg

    # /state
    quit_flag, msg = cli_session.handle_command("/state")
    assert quit_flag is False
    assert "Authoritative Structured State" in msg
    assert "Configuration:" in msg
    assert "Budget (Display):" in msg

    # /summary
    quit_flag, msg = cli_session.handle_command("/summary")
    assert quit_flag is False
    assert "Conversation Summary" in msg

    # /quit
    quit_flag, msg = cli_session.handle_command("/quit")
    assert quit_flag is True
    assert "Goodbye" in msg

    # Unknown command
    quit_flag, msg = cli_session.handle_command("/unknown")
    assert quit_flag is False
    assert "Unknown command" in msg


def test_cli_disclosure_delivery(cli_session):
    """Verifies that the initial AI disclosure is delivered verbatim and updates state."""
    text = cli_session.deliver_disclosure()

    assert text == DISCLOSURE_STATEMENT
    assert cli_session.state.disclosure_confirmed is True
    assert cli_session.state.last_assistant_response == DISCLOSURE_STATEMENT
    assert len(cli_session.messages) == 1
    assert len(cli_session.transcript) == 1
    assert cli_session.transcript[0]["role"] == "assistant"


@pytest.mark.asyncio
async def test_cli_multi_turn_qualification(cli_session):
    """Verifies natural qualification flow across multiple turns while preserving state."""
    cli_session.deliver_disclosure()

    # Turn 1: Configuration
    reply1 = await cli_session.execute_turn("I want to buy a 2 BHK.")
    assert len(reply1) > 0
    assert cli_session.state.configuration == "2BHK"
    assert cli_session.state.turn_count == 1

    # Turn 2: Location
    reply2 = await cli_session.execute_turn("Thane.")
    assert len(reply2) > 0
    assert cli_session.state.configuration == "2BHK"  # Preserved
    assert cli_session.state.location == "Thane"
    assert cli_session.state.turn_count == 2

    # Turn 3: Budget
    reply3 = await cli_session.execute_turn("Budget is around 80 lakhs.")
    assert len(reply3) > 0
    assert cli_session.state.configuration == "2BHK"  # Preserved
    assert cli_session.state.location == "Thane"  # Preserved
    assert cli_session.state.budget_max == 8000000.0
    assert cli_session.state.turn_count == 3

    # Turn 4: Timeline
    reply4 = await cli_session.execute_turn("I want to buy within 6 months.")
    assert len(reply4) > 0
    assert cli_session.state.timeline == "within 6 months"
    assert cli_session.state.stage == LeadStage.QUALIFIED
    assert cli_session.state.turn_count == 4


@pytest.mark.asyncio
async def test_cli_indian_budget_parsing(cli_session):
    """Verifies parsing of diverse Indian rupee expressions into deterministic numbers."""
    cli_session.deliver_disclosure()

    # Test 'around 80 lakhs'
    await cli_session.execute_turn("My budget is around 80 lakhs.")
    assert cli_session.state.budget_max == 8000000.0

    # Test '1.2 crore'
    await cli_session.execute_turn("Actually budget is up to 1.2 crore.")
    assert cli_session.state.budget_max == 12000000.0

    # Test 'between 70 lakh and 1 crore'
    await cli_session.execute_turn("Between 70 lakh and 1 crore.")
    assert cli_session.state.budget_min == 7000000.0
    assert cli_session.state.budget_max == 10000000.0


@pytest.mark.asyncio
async def test_cli_requirement_change_invalidation(cli_session):
    """Verifies that changing requirements resets search, clears selected property, and sets goal to property_search."""
    cli_session.deliver_disclosure()

    # Establish initial qualified state
    await cli_session.execute_turn("I want a 2 BHK in Thane with budget 80 lakhs within 6 months.")
    assert cli_session.state.configuration == "2BHK"
    assert cli_session.state.location == "Thane"

    # Simulate selected property and pending site visit
    cli_session.state.selected_property_id = "prop_123"
    cli_session.state.site_visit_status = "pending"
    cli_session.state.site_visit_confirmation_pending = True

    # User changes requirement
    change_msg = "Actually, I want a 3 BHK in Navi Mumbai and my budget is 1.2 crore."
    await cli_session.execute_turn(change_msg)

    # Verify invalidation
    assert cli_session.state.configuration == "3BHK"
    assert cli_session.state.location == "Navi Mumbai"
    assert cli_session.state.budget_max == 12000000.0
    assert cli_session.state.selected_property_id is None
    assert cli_session.state.site_visit_status is None
    assert cli_session.state.site_visit_confirmation_pending is False
    assert cli_session.state.goal in ("property_search", "property_recommendation")


@pytest.mark.asyncio
async def test_cli_human_escalation_detection(cli_session):
    """Verifies that human escalation requests deterministically transition to human_escalation."""
    cli_session.deliver_disclosure()

    await cli_session.execute_turn("I want to speak to a human.")
    assert cli_session.state.goal == "human_escalation"


@pytest.mark.asyncio
async def test_cli_logical_cancellation():
    """LOGICAL CANCELLATION TEST (NOT REAL PSTN BARGE-IN).

    Simulates:
    1. Turn 1 generation starts with a slow/hanging provider.
    2. A new user turn arrives while Turn 1 is still generating.
    3. Turn 1 is cancelled and its output discarded.
    4. Turn 2 runs to completion and becomes authoritative.
    """
    started_event = asyncio.Event()
    slow_provider = HangingIntelligenceProvider(started_event=started_event)
    slow_runtime = DefaultAgentRuntime(provider=slow_provider)
    session = CLISession(
        session_id="cancellation_test",
        provider=slow_provider,
        runtime=slow_runtime,
    )
    session.deliver_disclosure()

    # Launch Turn 1 as background task
    turn1_events = []

    async def run_turn1():
        async for event in session.stream_turn("Looking for a 2 BHK", gen_id=1):
            turn1_events.append(event)

    task1 = asyncio.create_task(run_turn1())

    # Wait for Turn 1 to yield its first token
    await asyncio.wait_for(started_event.wait(), timeout=2.0)
    assert len(turn1_events) > 0  # Got the first token ("This ")

    # Now simulate a new user turn (barge-in / interruption)
    # Increment gen_id to invalidate turn 1 and cancel task 1
    session.current_gen_id = 2
    task1.cancel()
    try:
        await task1
    except asyncio.CancelledError:
        pass

    # Verify turn 1 was NOT committed to state
    assert session.state.turn_count == 0
    assert session.state.last_assistant_response == DISCLOSURE_STATEMENT

    # Now execute Turn 2 with a responsive provider
    fast_provider = MockFastIntelligenceProvider("Understood. I am switching your search.")
    session.runtime._provider = fast_provider
    if hasattr(session.runtime, "orchestrator"):
        session.runtime.orchestrator._provider = fast_provider
        for agent in session.runtime.orchestrator._agents.values():
            if hasattr(agent, "_provider"):
                agent._provider = fast_provider

    reply2 = await session.execute_turn("I want a 3 BHK instead", gen_id=2)

    # Verify Turn 2 successfully completed and became authoritative
    assert session.state.turn_count == 1
    assert session.state.configuration == "3BHK"
    assert "switching your search" in reply2
    assert "switching your search" in session.state.last_assistant_response


@pytest.mark.asyncio
async def test_cli_memory_failure_isolation(cli_session):
    """Verifies that an error in ConversationMemoryService does not crash conversational turns."""
    cli_session.deliver_disclosure()

    # Mock memory service to raise an exception
    cli_session.memory_service.update_session_memory = AsyncMock(
        side_effect=RuntimeError("Simulated memory storage outage")
    )
    cli_session.memory_service.summary_interval_turns = 1

    # Execute turn
    events = [e async for e in cli_session.stream_turn("I need a 2 BHK in Thane")]
    assert len(events) > 0
    assert cli_session.state.turn_count == 1
    assert cli_session.state.configuration == "2BHK"
