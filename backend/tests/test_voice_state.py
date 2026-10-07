"""Tests for Voice Pipeline Phase 3: Structured Conversation State, Slot Tracker & Question Ledger.
Verifies state initialization, deterministic extraction, slot tracking, question ledger,
duplicate question prevention, corrections, prompt building, and simulated multi-turn conversations.
"""
import asyncio
import pytest

from app.api.v1.voice import CallSessionState
from app.services.voice.llm import stream_response
from app.services.voice.state import (
    ConversationState,
    QuestionLedger,
    QualificationSlot,
    apply_state_patch,
    build_state_context_prompt,
    extract_slots_from_text,
    get_missing_slots,
    get_next_question_target,
)


class MockChunk:
    def __init__(self, content: str):
        self.content = content


class MockStreamingLLM:
    """Mock LLM simulating streaming token fragments."""

    def __init__(self, tokens: list[str]):
        self.tokens = tokens

    async def astream(self, messages):
        for token in self.tokens:
            await asyncio.sleep(0.001)
            yield MockChunk(token)


# ─── Test 1: Empty Initial State ──────────────────────────────────────────────
def test_empty_initial_state():
    """Verify that all qualification slots begin as unknown (None) in initial state."""
    state = ConversationState()

    assert state.configuration is None
    assert state.location is None
    assert state.budget_min is None
    assert state.budget_max is None
    assert state.timeline is None
    assert state.turn_count == 0
    assert state.disclosure_confirmed is False

    ledger = state.question_ledger
    assert ledger.is_asked(QualificationSlot.CONFIGURATION.value) is False
    assert ledger.is_answered(QualificationSlot.CONFIGURATION.value) is False
    assert ledger.is_asked(QualificationSlot.BUDGET.value) is False
    assert ledger.is_answered(QualificationSlot.BUDGET.value) is False
    assert ledger.is_asked(QualificationSlot.LOCATION.value) is False
    assert ledger.is_answered(QualificationSlot.LOCATION.value) is False
    assert ledger.is_asked(QualificationSlot.TIMELINE.value) is False
    assert ledger.is_answered(QualificationSlot.TIMELINE.value) is False


# ─── Test 2: Extract Multiple Slots ───────────────────────────────────────────
def test_extract_multiple_slots():
    """Input: 'I want a 2BHK in Thane under 1.2 crore.'
    Verify: configuration = 2BHK, location = Thane, budget_max = 12000000.
    """
    utterance = "I want a 2BHK in Thane under 1.2 crore."
    patch = extract_slots_from_text(utterance)

    assert patch.get("configuration") == "2BHK"
    assert patch.get("location") == "Thane"
    assert patch.get("budget_max") == 12000000.0


# ─── Test 3: Missing Slot Detection ───────────────────────────────────────────
def test_missing_slot_detection():
    """Given: configuration = 2BHK, location = Thane, budget_max = 12000000, timeline = None
    Verify: missing_slots == ['timeline'].
    """
    state = ConversationState(
        configuration="2BHK",
        location="Thane",
        budget_max=12000000.0,
        timeline=None,
    )

    missing = get_missing_slots(state)
    assert missing == ["timeline"]


# ─── Test 4: Skip Answered Questions ──────────────────────────────────────────
def test_skip_answered_questions():
    """Verify that the next question target is timeline, not configuration/location/budget."""
    state = ConversationState(
        configuration="2BHK",
        location="Thane",
        budget_max=12000000.0,
        timeline=None,
    )

    target = get_next_question_target(state)
    assert target == "timeline"


# ─── Test 5: Question Ledger ──────────────────────────────────────────────────
def test_question_ledger_tracking():
    """Verify asked/answered state and attempt counts are updated correctly in the QuestionLedger."""
    ledger = QuestionLedger()

    assert ledger.is_asked("configuration") is False
    assert ledger.is_answered("configuration") is False

    ledger.record_question_asked("configuration", turn=1)
    assert ledger.is_asked("configuration") is True
    assert ledger.configuration.attempts == 1
    assert ledger.configuration.last_asked_turn == 1
    assert ledger.is_answered("configuration") is False

    ledger.record_answer_received("configuration", turn=1)
    assert ledger.is_answered("configuration") is True
    assert ledger.configuration.last_answered_turn == 1


# ─── Test 6: No Duplicate Question ────────────────────────────────────────────
def test_no_duplicate_question():
    """Verify a previously answered slot cannot be selected as the next question."""
    state = ConversationState()
    apply_state_patch(state, {"configuration": "2BHK"})

    target = get_next_question_target(state)
    assert target != "configuration"
    assert target == "budget"


# ─── Test 7: Multiple Fields In One Utterance ─────────────────────────────────
def test_multiple_fields_in_one_utterance():
    """Verify a single user message can fill multiple slots simultaneously."""
    state = ConversationState()
    utterance = "I want a 2BHK in Thane under 1.2 crore."
    patch = extract_slots_from_text(utterance)
    apply_state_patch(state, patch)

    assert state.configuration == "2BHK"
    assert state.location == "Thane"
    assert state.budget_max == 12000000.0
    assert state.question_ledger.is_answered("configuration") is True
    assert state.question_ledger.is_answered("location") is True
    assert state.question_ledger.is_answered("budget") is True


# ─── Test 8: User Correction ──────────────────────────────────────────────────
def test_user_correction_configuration():
    """2BHK -> 3BHK: verify final configuration is 3BHK."""
    state = ConversationState()
    patch1 = extract_slots_from_text("I want a 2BHK.")
    apply_state_patch(state, patch1)
    assert state.configuration == "2BHK"

    patch2 = extract_slots_from_text("Actually, make that a 3BHK.")
    apply_state_patch(state, patch2)
    assert state.configuration == "3BHK"


# ─── Test 9: Budget Correction ────────────────────────────────────────────────
def test_budget_correction():
    """80 lakh -> 1 crore: verify the latest value is authoritative."""
    state = ConversationState()
    patch1 = extract_slots_from_text("My budget is 80 lakh.")
    apply_state_patch(state, patch1)
    assert state.budget_max == 8000000.0

    patch2 = extract_slots_from_text("Actually, I can go up to 1 crore.")
    apply_state_patch(state, patch2)
    assert state.budget_max == 10000000.0


# ─── Test 10: Unknown Information ─────────────────────────────────────────────
def test_unknown_information_not_invented():
    """A generic statement like 'I am just looking around.' must not invent budget/configuration/location."""
    utterance = "I am just looking around."
    patch = extract_slots_from_text(utterance)

    assert "configuration" not in patch
    assert "location" not in patch
    assert "budget_min" not in patch
    assert "budget_max" not in patch

    state = ConversationState()
    apply_state_patch(state, patch)
    assert state.configuration is None
    assert state.location is None
    assert state.budget_min is None
    assert state.budget_max is None


# ─── Test 11: State Persistence Within A Call ─────────────────────────────────
def test_state_persistence_within_call():
    """Simulate several turns and verify state accumulates correctly."""
    state = ConversationState(session_id="call_session_001")

    # Turn 1
    apply_state_patch(state, extract_slots_from_text("I am looking for a 3BHK."))
    assert state.configuration == "3BHK"
    assert state.location is None

    # Turn 2
    apply_state_patch(state, extract_slots_from_text("Somewhere in Powai."))
    assert state.configuration == "3BHK"
    assert state.location == "Powai"
    assert state.budget_max is None

    # Turn 3
    apply_state_patch(state, extract_slots_from_text("My budget is under 2 crore."))
    assert state.configuration == "3BHK"
    assert state.location == "Powai"
    assert state.budget_max == 20000000.0


# ─── Test 12: State Reset Between Calls ───────────────────────────────────────
def test_state_reset_between_calls():
    """Verify one caller's conversation state cannot leak into another session."""
    session1 = CallSessionState(stream_sid="caller_alpha")
    session2 = CallSessionState(stream_sid="caller_beta")

    apply_state_patch(
        session1.conversation_state,
        {"configuration": "2BHK", "location": "Thane", "budget_max": 12000000.0},
    )

    assert session1.conversation_state.configuration == "2BHK"
    assert session1.conversation_state.location == "Thane"
    assert session1.conversation_state.budget_max == 12000000.0

    # Session 2 must remain completely pristine and unaffected
    assert session2.conversation_state.configuration is None
    assert session2.conversation_state.location is None
    assert session2.conversation_state.budget_max is None
    assert session2.conversation_state.question_ledger.is_answered("configuration") is False


# ─── Test 13: Prompt Contains Current State ───────────────────────────────────
def test_prompt_contains_current_state():
    """Verify dynamically generated prompt contains current known slots and missing slot."""
    state = ConversationState(
        configuration="2BHK",
        location="Thane",
        budget_max=12000000.0,
    )
    prompt_str = build_state_context_prompt(state)

    assert "Configuration: 2BHK" in prompt_str
    assert "Location: Thane" in prompt_str
    assert "up to ₹1.2 crore" in prompt_str
    assert "ALREADY ANSWERED:\n- configuration\n- location\n- budget" in prompt_str
    assert "CURRENT INFORMATION NEEDED:\n- timeline" in prompt_str
    assert "Do not ask for information already present above." in prompt_str


# ─── Test 14: Streaming Regression ───────────────────────────────────────────
@pytest.mark.asyncio
async def test_streaming_regression_with_state():
    """Verify state integration does not prevent the LLM from streaming tokens incrementally."""
    state = ConversationState(configuration="2BHK", location="Thane")
    prompt_context = build_state_context_prompt(state)

    mock_tokens = ["Great", ",", " I", " have", " recorded", " your", " 2BHK", " preference", "."]
    mock_llm = MockStreamingLLM(mock_tokens)

    received_tokens = []
    messages = [{"role": "system", "content": prompt_context}]
    async for token in stream_response(messages, client=mock_llm):
        received_tokens.append(token)

    assert received_tokens == mock_tokens


# ─── Test 15: Barge-in Regression ─────────────────────────────────────────────
@pytest.mark.asyncio
async def test_barge_in_regression_with_state():
    """Verify barge-in still cancels the active generation task when state tracking is enabled."""
    session = CallSessionState(stream_sid="stream_barge_in_test")
    session.conversation_state.configuration = "2BHK"

    async def dummy_generation_task():
        await asyncio.sleep(5)

    session.current_generation_task = asyncio.create_task(dummy_generation_task())
    initial_gen_id = session.current_generation_id

    new_gen_id = session.request_interruption()

    # Yield control to allow event loop to process cancellation
    await asyncio.sleep(0.01)

    assert new_gen_id == initial_gen_id + 1
    assert session.current_generation_task.cancelled() is True
    # Conversation state remains intact despite interruption
    assert session.conversation_state.configuration == "2BHK"


# ─── Test 16: Section 19 Deterministic Conversational Simulation Test ─────────
def test_section_19_end_to_end_conversational_simulation():
    """Deterministic simulated 3-turn conversation per Section 19:
    Turn 1: 'I want a 2BHK in Thane under 1.2 crore.'
    Turn 2: 'Probably within the next 3 months.'
    Turn 3: 'Actually, make it a 3BHK.'
    """
    state = ConversationState(session_id="sim_session_19")

    # ── Turn 1 ──
    user_turn_1 = "I want a 2BHK in Thane under 1.2 crore."
    patch_1 = extract_slots_from_text(user_turn_1)
    apply_state_patch(state, patch_1)

    assert state.configuration == "2BHK"
    assert state.location == "Thane"
    assert state.budget_max == 12000000.0

    target_1 = get_next_question_target(state)
    assert target_1 == "timeline"
    assert get_missing_slots(state) == ["timeline"]

    # ── Turn 2 ──
    user_turn_2 = "Probably within the next 3 months."
    patch_2 = extract_slots_from_text(user_turn_2)
    apply_state_patch(state, patch_2)

    assert state.configuration == "2BHK"
    assert state.location == "Thane"
    assert state.budget_max == 12000000.0
    assert state.timeline == "within 3 months"

    missing_slots_2 = get_missing_slots(state)
    assert missing_slots_2 == []

    target_2 = get_next_question_target(state)
    assert target_2 is None  # The system should NOT ask another qualification question

    # ── Turn 3 ──
    user_turn_3 = "Actually, make it a 3BHK."
    patch_3 = extract_slots_from_text(user_turn_3)
    apply_state_patch(state, patch_3)

    assert state.configuration == "3BHK"
    # Verify other fields are retained
    assert state.location == "Thane"
    assert state.budget_max == 12000000.0
    assert state.timeline == "within 3 months"
    assert get_missing_slots(state) == []
