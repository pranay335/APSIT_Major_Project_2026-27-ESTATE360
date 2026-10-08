"""Tests for Voice Pipeline Phase 4: Context Manager & Dynamic Prompt Architecture.
Verifies stateful, bounded, layered conversation context, diagnostics, correction precedence,
voice transport independence, long conversation scaling, and streaming/barge-in regressions.
"""
import asyncio
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.api.v1.voice import CallSessionState
from app.services.voice.context import ContextDiagnostics, ContextManager, ConversationContext
from app.services.voice.llm import stream_response
from app.services.voice.state import (
    ConversationState,
    apply_state_patch,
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


# ─── Test 1: Basic Context Construction ───────────────────────────────────────
def test_basic_context_construction():
    """Verify all explicit context layers are assembled into ConversationContext."""
    cm = ContextManager()
    state = ConversationState()
    utterance = "Hello, I am interested in buying a property."

    context = cm.build_context(state=state, recent_messages=[], current_user_utterance=utterance)

    assert isinstance(context, ConversationContext)
    assert context.system_instructions
    assert context.customer_facts
    assert context.question_state
    assert context.current_user_utterance == utterance
    assert context.current_goal == "qualification"
    assert isinstance(context.diagnostics, ContextDiagnostics)

    # Verify to_messages returns [SystemMessage, HumanMessage]
    messages = context.to_messages()
    assert len(messages) == 2
    assert isinstance(messages[0], SystemMessage)
    assert isinstance(messages[1], HumanMessage)
    assert messages[1].content == utterance


# ─── Test 2: State Injection ──────────────────────────────────────────────────
def test_state_injection():
    """Verify current budget, configuration, location, and timeline appear in customer_facts."""
    cm = ContextManager()
    state = ConversationState(
        configuration="2BHK",
        location="Thane",
        budget_max=12000000.0,
        timeline="within 3 months",
    )

    context = cm.build_context(state=state, current_user_utterance="Tell me more.")
    prompt = context.format_system_prompt()

    assert "Configuration: 2BHK" in prompt
    assert "Location: Thane" in prompt
    assert "up to ₹1.2 crore" in prompt
    assert "Timeline: within 3 months" in prompt


# ─── Test 3: Question Ledger Injection ────────────────────────────────────────
def test_question_ledger_injection():
    """Verify answered and unanswered fields appear correctly in question_state."""
    cm = ContextManager()
    state = ConversationState(configuration="2BHK", location="Thane")
    state.question_ledger.record_answer_received("configuration")
    state.question_ledger.record_answer_received("location")

    context = cm.build_context(state=state, current_user_utterance="What else?")
    prompt = context.format_system_prompt()

    assert "- Configuration: answered" in prompt
    assert "- Location: answered" in prompt
    assert "- Budget: unanswered" in prompt
    assert "- Timeline: unanswered" in prompt
    assert "Current Target: budget" in prompt


# ─── Test 4: Current User Message ─────────────────────────────────────────────
def test_current_user_message_separated():
    """Verify the current user utterance is clearly demarcated and separated from prior context."""
    cm = ContextManager()
    state = ConversationState()
    utterance = "Actually, make that a 3BHK."

    context = cm.build_context(state=state, current_user_utterance=utterance)
    prompt = context.format_system_prompt()

    assert f'=== CURRENT USER MESSAGE ===\n"{utterance}"' in prompt
    msgs = context.to_messages()
    assert msgs[-1].content == utterance


# ─── Test 5: Recent-Turn Limit ────────────────────────────────────────────────
def test_recent_turn_limit():
    """Create a long history (20 messages) and verify only max_recent_turns are included."""
    cm = ContextManager(max_recent_turns=4)
    state = ConversationState()

    history = [
        HumanMessage(content=f"User turn {i}") if i % 2 == 0 else AIMessage(content=f"AI turn {i}")
        for i in range(20)
    ]
    curr_utterance = "My latest response"

    context = cm.build_context(state=state, recent_messages=history, current_user_utterance=curr_utterance)

    # 4 recent turns + 1 system message + 1 active user message = 6 messages
    msgs = context.to_messages()
    assert len(msgs) == 6
    assert len(context.recent_turns) == 4
    assert context.recent_turns == history[-4:]
    assert msgs[-1].content == curr_utterance


# ─── Test 6: Summary Injection ────────────────────────────────────────────────
def test_summary_injection():
    """Verify an existing conversation summary is injected when present."""
    cm = ContextManager()
    state = ConversationState()
    state.conversation_summary = "Customer looking for 2BHK in Thane under 1.2 Cr for family."

    context = cm.build_context(state=state, current_user_utterance="Hi")
    prompt = context.format_system_prompt()

    assert "=== CONVERSATION SUMMARY ===" in prompt
    assert "Customer looking for 2BHK in Thane under 1.2 Cr for family." in prompt


# ─── Test 7: No Summary When Unavailable ──────────────────────────────────────
def test_no_summary_when_unavailable():
    """Verify the system does not invent a summary when none is provided."""
    cm = ContextManager()
    state = ConversationState()
    assert state.conversation_summary is None

    context = cm.build_context(state=state, current_user_utterance="Hi")
    prompt = context.format_system_prompt()

    assert "=== CONVERSATION SUMMARY ===" not in prompt


# ─── Test 8: Bounded Context ──────────────────────────────────────────────────
def test_bounded_context_with_growing_conversation():
    """Simulate growing turns and verify context characters remain bounded O(1)."""
    cm = ContextManager(max_recent_turns=6)
    state = ConversationState(configuration="2BHK", location="Thane")

    # Turn 5
    history_5 = [HumanMessage(content=f"Statement {i}") for i in range(5)]
    ctx_5 = cm.build_context(state=state, recent_messages=history_5, current_user_utterance="Turn 5")

    # Turn 50
    history_50 = [HumanMessage(content=f"Statement {i}") for i in range(50)]
    ctx_50 = cm.build_context(state=state, recent_messages=history_50, current_user_utterance="Turn 50")

    # Since turn window is clamped to 6, both contexts have identical recent turn counts
    assert len(ctx_50.recent_turns) == 6
    assert ctx_50.diagnostics.recent_turn_count == 6
    # Total context characters between turn 6 and turn 50 remains stable and bounded
    assert abs(ctx_50.diagnostics.total_context_chars - ctx_5.diagnostics.total_context_chars) < 200


# ─── Test 9: Correction Precedence ────────────────────────────────────────────
def test_correction_precedence():
    """Old history: 2BHK. Current state: 3BHK.
    Verify context explicitly presents 3BHK as authoritative with priority rules.
    """
    cm = ContextManager(max_recent_turns=6)
    state = ConversationState(configuration="3BHK", location="Thane")

    old_history = [
        HumanMessage(content="I want a 2BHK."),
        AIMessage(content="Got it, a 2BHK in Thane."),
    ]
    current_utterance = "Actually, make that a 3BHK."

    context = cm.build_context(
        state=state,
        recent_messages=old_history,
        current_user_utterance=current_utterance,
    )
    prompt = context.format_system_prompt()

    # The structured customer state MUST reflect the authoritative 3BHK
    assert "Configuration: 3BHK" in prompt
    assert "=== CONTEXT PRIORITY RULES ===" in prompt
    assert "STRUCTURED CUSTOMER STATE: Application-verified data below is authoritative and overrides older transcript text." in prompt


# ─── Test 10: No Duplicated System Instructions ───────────────────────────────
def test_no_duplicated_system_instructions():
    """Verify static system instructions are included exactly once."""
    cm = ContextManager()
    state = ConversationState()

    context = cm.build_context(state=state, current_user_utterance="Hello")
    prompt = context.format_system_prompt()

    # Base identity statement should occur exactly once
    assert prompt.count("You are NEXUS, an AI-powered real estate sales assistant") == 1
    # Compliance block header occurs once
    assert prompt.count("STRICT RULES — never violate these under any circumstances") == 1

    messages = context.to_messages()
    system_messages = [m for m in messages if isinstance(m, SystemMessage)]
    assert len(system_messages) == 1


# ─── Test 11: Voice Independence ──────────────────────────────────────────────
def test_voice_independence():
    """Verify ContextManager operates entirely on data structures without voice/telephony dependencies."""
    import sys
    # Verify no transport modules are imported in context.py
    import app.services.voice.context as context_mod

    assert "fastapi" not in context_mod.__dict__
    assert "websockets" not in context_mod.__dict__
    assert "twilio" not in context_mod.__dict__
    assert "deepgram" not in context_mod.__dict__

    cm = ContextManager()
    state = ConversationState()
    ctx = cm.build_context(state=state, current_user_utterance="Standalone test")
    assert ctx.current_user_utterance == "Standalone test"


# ─── Test 12: Streaming Regression ────────────────────────────────────────────
@pytest.mark.asyncio
async def test_streaming_regression_with_context_manager():
    """Verify Phase 2 streaming still yields tokens incrementally when using ContextManager output."""
    cm = ContextManager()
    state = ConversationState(configuration="2BHK", location="Thane")
    ctx = cm.build_context(state=state, current_user_utterance="Under 1.5 crore")

    mock_tokens = ["Understood", ",", " looking", " for", " 2BHK", " options", " in", " Thane", "."]
    mock_llm = MockStreamingLLM(mock_tokens)

    received = []
    async for token in stream_response(ctx.to_messages(), client=mock_llm):
        received.append(token)

    assert received == mock_tokens


# ─── Test 13: Barge-in Regression ─────────────────────────────────────────────
@pytest.mark.asyncio
async def test_barge_in_regression_with_context_manager():
    """Verify barge-in interruption still cancels generation when ContextManager is integrated."""
    session = CallSessionState(stream_sid="stream_ctx_barge_in")
    session.conversation_state.configuration = "2BHK"

    async def dummy_generation_task():
        await asyncio.sleep(5)

    session.current_generation_task = asyncio.create_task(dummy_generation_task())
    initial_gen_id = session.current_generation_id

    new_gen_id = session.request_interruption()
    await asyncio.sleep(0.01)

    assert new_gen_id == initial_gen_id + 1
    assert session.current_generation_task.cancelled() is True
    assert session.conversation_state.configuration == "2BHK"


# ─── Test 14: End-to-End Context Simulation ───────────────────────────────────
def test_end_to_end_context_simulation():
    """Simulate: 2BHK + Thane + ₹1.2 Cr -> timeline -> 3BHK correction.
    Verify the generated context after each turn.
    """
    cm = ContextManager(max_recent_turns=6)
    state = ConversationState(session_id="call_sim_phase4")
    history: list[HumanMessage | AIMessage] = []

    # ── Turn 1 ──
    user_1 = "I want a 2BHK in Thane under 1.2 crore."
    patch_1 = extract_slots_from_text(user_1)
    apply_state_patch(state, patch_1)
    target_1 = get_next_question_target(state)
    state.current_question = target_1
    if target_1:
        state.question_ledger.record_question_asked(target_1, state.turn_count)

    ctx_1 = cm.build_context(state=state, recent_messages=history, current_user_utterance=user_1)
    history.append(HumanMessage(content=user_1))
    history.append(AIMessage(content="Great, when are you planning to move in?"))

    assert "Configuration: 2BHK" in ctx_1.customer_facts
    assert "Location: Thane" in ctx_1.customer_facts
    assert "up to ₹1.2 crore" in ctx_1.customer_facts
    assert "Timeline: unknown" in ctx_1.customer_facts
    assert "Current Target: timeline" in ctx_1.question_state

    # ── Turn 2 ──
    user_2 = "Probably within the next 3 months."
    patch_2 = extract_slots_from_text(user_2)
    apply_state_patch(state, patch_2)
    target_2 = get_next_question_target(state)
    state.current_question = target_2

    ctx_2 = cm.build_context(state=state, recent_messages=history, current_user_utterance=user_2)
    history.append(HumanMessage(content=user_2))
    history.append(AIMessage(content="Perfect. Let me find matching properties for you."))

    assert "Timeline: within 3 months" in ctx_2.customer_facts
    assert "Current Target: none (all core qualification information collected)" in ctx_2.question_state
    assert get_missing_slots(state) == []

    # ── Turn 3 ──
    user_3 = "Actually, make it a 3BHK."
    patch_3 = extract_slots_from_text(user_3)
    apply_state_patch(state, patch_3)

    ctx_3 = cm.build_context(state=state, recent_messages=history, current_user_utterance=user_3)

    # Verify updated configuration
    assert "Configuration: 3BHK" in ctx_3.customer_facts
    # Retains previous information
    assert "Location: Thane" in ctx_3.customer_facts
    assert "up to ₹1.2 crore" in ctx_3.customer_facts
    assert "Timeline: within 3 months" in ctx_3.customer_facts


# ─── Test 15: Section 21 Long Conversation Test (50–100 Turns) ────────────────
def test_long_conversation_bounded_context_scaling():
    """Section 21 Mandatory Test:
    Simulate at least 50–100 turns.
    Verify context size after turn 10, 50, and 100 does not grow linearly with the full transcript.
    """
    cm = ContextManager(max_recent_turns=6, max_summary_chars=600)
    state = ConversationState(
        configuration="3BHK",
        location="Thane",
        budget_max=15000000.0,
        timeline="within 3 months",
    )
    state.conversation_summary = "Caller is qualifying for 3BHK in Thane with a budget of ₹1.5 Cr."

    full_transcript_chars = 0
    history: list[HumanMessage | AIMessage] = []
    context_sizes: dict[int, int] = {}

    for turn in range(1, 101):
        user_msg = f"Turn {turn}: Inquiring about property amenities, club house, and possession date."
        ai_msg = f"Turn {turn}: We offer world-class amenities including swimming pool and gym."

        full_transcript_chars += len(user_msg) + len(ai_msg)
        history.append(HumanMessage(content=user_msg))
        history.append(AIMessage(content=ai_msg))

        if turn in (10, 50, 100):
            ctx = cm.build_context(state=state, recent_messages=history, current_user_utterance=user_msg)
            context_sizes[turn] = ctx.diagnostics.total_context_chars

    # Verification:
    # 1. Full transcript grows linearly (100 turns ~ 14,800 characters)
    assert full_transcript_chars > 14000

    # 2. Context sizes after turn 10, 50, and 100 remain strictly bounded O(1)
    size_10 = context_sizes[10]
    size_50 = context_sizes[50]
    size_100 = context_sizes[100]

    # Difference between turn 10, turn 50, and turn 100 must be negligible (< 10%)
    assert abs(size_50 - size_10) < 150
    assert abs(size_100 - size_50) < 150
    # Total context stays compact. The flat-growth checks above are the real boundedness test;
    # this ceiling only has to clear the static prompt text, which has grown with new rules.
    assert size_100 < 4000


# ─── Test 16: Section 22 Context Size Diagnostics Measurement ─────────────────
def test_context_diagnostics_measurement():
    """Section 22: Verify diagnostic character count metrics are accurately recorded."""
    cm = ContextManager(max_recent_turns=4)
    state = ConversationState(configuration="2BHK", location="Thane")
    state.conversation_summary = "Running summary test."

    history = [
        HumanMessage(content="Old msg 1"),
        AIMessage(content="Old reply 1"),
    ]
    curr_msg = "What is the price?"

    ctx = cm.build_context(state=state, recent_messages=history, current_user_utterance=curr_msg)
    d = ctx.diagnostics

    assert d.recent_turn_count == 2
    assert d.summary_chars == len(state.conversation_summary)
    assert d.summary_length == len(state.conversation_summary)
    assert d.state_chars > 0
    assert d.current_message_chars == len(curr_msg)
    assert d.total_context_chars > 0
    assert d.estimated_context_characters == d.total_context_chars
    assert "configuration" in d.state_fields_present
    assert "location" in d.state_fields_present
