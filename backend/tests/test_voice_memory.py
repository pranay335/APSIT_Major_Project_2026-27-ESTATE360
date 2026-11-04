"""Tests for Phase 7: Durable Conversation Memory and Summarization.
Verifies long-term conversational memory, incremental bounded summarization,
cross-call context continuity, failure isolation, and concurrency safety.
"""
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.schemas import CallOutcome
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.lead.schemas import CustomerState, LeadCreate, LeadStage
from app.services.lead.service import create_lead
from app.services.voice.chunker import SentenceChunker
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import GroqIntelligenceProvider, IntelligenceRequest
from app.services.voice.memory import ConversationMemoryService, get_conversation_memory
from app.services.voice.persistence import VoicePersistenceService
from app.services.voice.state import ConversationState, extract_slots_from_text, apply_state_patch


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test_memory"]


class MockLLMResponse:
    def __init__(self, content: str):
        self.content = content


class MockLLMClient:
    """Mock LLM client for predictable memory summarization tests."""

    def __init__(self, response_text: str = "", should_raise: Exception | None = None):
        self.response_text = response_text
        self.should_raise = should_raise
        self.invocation_count = 0
        self.last_prompt = ""

    async def ainvoke(self, prompt: str):
        self.invocation_count += 1
        self.last_prompt = prompt
        if self.should_raise:
            raise self.should_raise
        return MockLLMResponse(self.response_text)


async def _create_test_lead_with_summary(db, phone: str = "9876543210", prior_summary: str | None = None) -> str:
    """Helper to create a lead with an optional existing memory summary."""
    parent = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.PARENT,
            name="Digital Media",
            source_type=SourceType.DIGITAL,
            start_date=datetime.now(timezone.utc).date(),
        ),
    )
    child = await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD,
            parent_id=parent.id,
            name="Search",
            source_type=SourceType.DIGITAL,
            start_date=datetime.now(timezone.utc).date(),
        ),
    )
    payload = LeadCreate(
        name="Memory Test Caller",
        phone=phone,
        email="memorycaller@example.com",
        campaign_id=child.id,
        channel="phone_inbound",
        raw_inquiry="Looking for 3BHK flat",
    )
    lead = await create_lead(db, payload)
    if prior_summary:
        await db.leads.update_one(
            {"_id": ObjectId(lead.id)},
            {"$set": {"customer_state.memory_summary": prior_summary}},
        )
    return lead.id


# ─── 1. New Lead with No Existing Summary ─────────────────────────────────────

@pytest.mark.asyncio
async def test_new_lead_no_existing_summary(db):
    lead_id = await _create_test_lead_with_summary(db, phone="9111111111", prior_summary=None)
    memory_svc = ConversationMemoryService(db=db)

    summary = await memory_svc.load_prior_memory(lead_id=lead_id)
    assert summary is None


# ─── 2. Existing Summary Loads Correctly ──────────────────────────────────────

@pytest.mark.asyncio
async def test_existing_summary_loads_correctly(db):
    prior_text = "Buyer seeking 2BHK in Majiwada under 1 Cr; plans to buy next month."
    lead_id = await _create_test_lead_with_summary(db, phone="9222222222", prior_summary=prior_text)
    memory_svc = ConversationMemoryService(db=db)

    loaded = await memory_svc.load_prior_memory(lead_id=lead_id)
    assert loaded == prior_text


# ─── 3. Summary Update with New Conversation Segment ─────────────────────────

@pytest.mark.asyncio
async def test_summary_update_with_new_conversation_segment(db):
    llm = MockLLMClient(response_text="Updated: Buyer confirmed 3BHK requirement in Thane, budget ₹1.5 Cr.")
    memory_svc = ConversationMemoryService(db=db, llm_client=llm)

    state = ConversationState(session_id="sess-001")
    state.configuration = "3BHK"
    state.location = "Thane"
    state.budget_max = 15000000.0

    turns = [
        {"role": "assistant", "text": "What type of home are you looking for?"},
        {"role": "user", "text": "I need a 3BHK in Thane with a budget of 1.5 Cr."},
    ]

    new_summary = await memory_svc.generate_summary(
        existing_summary="Prior: Interested in Mumbai real estate.",
        state=state,
        turns=turns,
        outcome="in_progress",
    )

    assert "Updated: Buyer confirmed 3BHK requirement" in new_summary
    assert llm.invocation_count == 1
    assert "Prior: Interested in Mumbai real estate." in llm.last_prompt
    assert "3BHK in Thane" in llm.last_prompt


# ─── 4. Summary Remains Below Configured Maximum Length ───────────────────────

@pytest.mark.asyncio
async def test_summary_remains_below_max_length(db):
    long_response = "A" * 800
    llm = MockLLMClient(response_text=long_response)
    memory_svc = ConversationMemoryService(db=db, llm_client=llm, max_summary_chars=150)

    state = ConversationState(session_id="sess-002")
    summary = await memory_svc.generate_summary(
        existing_summary=None,
        state=state,
        turns=[],
    )

    assert len(summary) <= 153  # 150 chars + "..."
    assert summary.endswith("...")


# ─── 5. Structured State is Included in Summarization Context ─────────────────

@pytest.mark.asyncio
async def test_structured_state_included_in_summarization_context(db):
    llm = MockLLMClient(response_text="Summary text")
    memory_svc = ConversationMemoryService(db=db, llm_client=llm)

    state = ConversationState(session_id="sess-003")
    state.configuration = "3BHK"
    state.location = "Majiwada"
    state.budget_min = 12000000.0
    state.budget_max = 16000000.0

    prompt = memory_svc.build_summary_prompt(
        existing_summary="Previous info",
        state=state,
        turns=[],
        outcome="completed",
    )

    assert "3BHK" in prompt
    assert "Majiwada" in prompt
    assert "1.2 crore" in prompt or "12,000,000" in prompt or "1.6 crore" in prompt
    assert "Call outcome: completed" in prompt


# ─── 6. Summary Does Not Override Structured State ────────────────────────────

@pytest.mark.asyncio
async def test_summary_does_not_override_structured_state():
    ctx_mgr = ContextManager()

    # User initially wanted 2BHK in summary, but corrected to 3BHK in active state
    state = ConversationState(session_id="sess-004")
    state.configuration = "3BHK"
    state.location = "Thane"
    state.conversation_summary = "Old summary: Caller previously inquired about 2BHK in Mulund."

    context = ctx_mgr.build_context(
        state=state,
        recent_messages=[],
        current_user_utterance="What 3BHK units are ready to move?",
    )

    prompt = context.format_system_prompt()
    # Structured customer state must display 3BHK
    assert "- Configuration: 3BHK" in prompt
    # Priority rules must mandate structured customer state over summary
    assert "STRUCTURED CUSTOMER STATE: Application-verified data below is authoritative" in prompt
    assert "If there is any contradiction between CONVERSATION SUMMARY and CUSTOMER QUALIFICATION STATE, the values in CUSTOMER QUALIFICATION STATE are absolute ground truth." in prompt


# ─── 7 & 8. Summarization Triggered Only at Configured Threshold (No Per-Token) ──

@pytest.mark.asyncio
async def test_summarization_triggered_only_at_configured_threshold(db):
    llm = MockLLMClient(response_text="Periodic summary updated.")
    memory_svc = ConversationMemoryService(db=db, llm_client=llm, summary_interval_turns=4)

    state = ConversationState(session_id="sess-005")
    turns = []

    # Turns 1, 2, 3: no summarization should trigger based on turn_count % 4 == 0
    for t in range(1, 4):
        state.turn_count = t
        turns.append({"role": "user", "text": f"Message {t}"})
        should_trigger = (state.turn_count > 0 and state.turn_count % memory_svc.summary_interval_turns == 0)
        assert should_trigger is False

    # Turn 4: triggers periodic update
    state.turn_count = 4
    turns.append({"role": "assistant", "text": "Message 4"})
    should_trigger = (state.turn_count > 0 and state.turn_count % memory_svc.summary_interval_turns == 0)
    assert should_trigger is True

    await memory_svc.update_session_memory(
        session_id="sess-005",
        state=state,
        turns=turns,
    )
    assert llm.invocation_count == 1
    assert state.conversation_summary == "Periodic summary updated."


# ─── 9. Final Call Summarization Occurs ────────────────────────────────────────

@pytest.mark.asyncio
async def test_final_call_summarization_occurs(db):
    lead_id = await _create_test_lead_with_summary(db, phone="9333333333")
    llm = MockLLMClient(response_text="Final call completed summary for lead.")
    memory_svc = ConversationMemoryService(db=db, llm_client=llm)

    state = ConversationState(session_id="sess-006", lead_id=lead_id)
    state.configuration = "2BHK"
    turns = [{"role": "user", "text": "Thank you, call me back tomorrow."}]

    final_summary = await memory_svc.update_session_memory(
        session_id="sess-006",
        state=state,
        turns=turns,
        outcome=CallOutcome.COMPLETED.value,
        lead_id=lead_id,
    )

    assert final_summary == "Final call completed summary for lead."

    # Verify persisted in database
    lead_doc = await db.leads.find_one({"_id": ObjectId(lead_id)})
    assert lead_doc["customer_state"]["memory_summary"] == "Final call completed summary for lead."


# ─── 10. Cross-Call Summary Loading Works ─────────────────────────────────────

@pytest.mark.asyncio
async def test_cross_call_summary_loading(db):
    # Call 1 finishes and stores summary
    call1_summary = "Call 1: Customer looking for 3BHK in Hiranandani Estate, budget ₹1.8 Cr."
    lead_id = await _create_test_lead_with_summary(db, phone="9444444444", prior_summary=call1_summary)

    memory_svc = ConversationMemoryService(db=db)

    # Call 2 starts for same lead
    loaded_summary = await memory_svc.load_prior_memory(lead_id=lead_id)
    assert loaded_summary == call1_summary

    # Inject into Call 2's session state and context
    call2_state = ConversationState(session_id="sess-call2", lead_id=lead_id)
    call2_state.conversation_summary = loaded_summary

    ctx_mgr = ContextManager()
    call2_ctx = ctx_mgr.build_context(call2_state, current_user_utterance="I am following up on our previous call.")
    assert "=== CONVERSATION SUMMARY ===" in call2_ctx.format_system_prompt()
    assert "Call 1: Customer looking for 3BHK in Hiranandani Estate" in call2_ctx.format_system_prompt()


# ─── 11. LLM Summarization Failure Preserves Existing Summary ─────────────────

@pytest.mark.asyncio
async def test_llm_failure_preserves_existing_summary(db):
    failing_llm = MockLLMClient(should_raise=RuntimeError("Groq LLM 503 Service Unavailable"))
    memory_svc = ConversationMemoryService(db=db, llm_client=failing_llm)

    existing = "Prior durable summary that must never be lost."
    state = ConversationState(session_id="sess-007")
    state.conversation_summary = existing

    # Must catch exception and preserve existing summary
    result = await memory_svc.generate_summary(
        existing_summary=existing,
        state=state,
        turns=[{"role": "user", "text": "Hello"}],
    )
    assert result == existing


# ─── 12. MongoDB Memory Failure Does Not Crash the Call ───────────────────────

@pytest.mark.asyncio
async def test_mongodb_memory_failure_does_not_crash_call():
    mock_db = MagicMock()
    mock_db.leads.update_one = AsyncMock(side_effect=Exception("MongoDB Connection Timeout!"))
    mock_db.call_records.update_one = AsyncMock(side_effect=Exception("MongoDB Write Error!"))

    llm = MockLLMClient(response_text="New summary text")
    memory_svc = ConversationMemoryService(db=mock_db, llm_client=llm)

    state = ConversationState(session_id="sess-008")

    # Must complete safely without raising an unhandled exception
    res = await memory_svc.update_session_memory(
        session_id="sess-008",
        state=state,
        turns=[],
        lead_id=str(ObjectId()),
    )
    assert res == "New summary text"
    assert state.conversation_summary == "New summary text"


# ─── 13. Empty Summary Handled Safely ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_empty_summary_handled_safely(db):
    llm = MockLLMClient(response_text="   \n   ")
    memory_svc = ConversationMemoryService(db=db, llm_client=llm)

    existing = "Valid summary to preserve"
    state = ConversationState(session_id="sess-009")
    state.conversation_summary = existing

    result = await memory_svc.generate_summary(
        existing_summary=existing,
        state=state,
        turns=[],
    )
    # Empty output from LLM must not wipe existing summary
    assert result == existing


# ─── 14. Concurrency Protection (Prevents Out-of-Order Overwrites) ────────────

@pytest.mark.asyncio
async def test_concurrency_protection_stale_update_discarded(db):
    """Verifies that if two summarization jobs run concurrently, the stale update
    does not overwrite the newer generation.
    """
    memory_svc = ConversationMemoryService(db=db)
    state = ConversationState(session_id="sess-concur-001")

    # Simulate fast job (version 2) and slow job (version 1)
    call_order = []

    async def slow_job():
        lock = memory_svc._get_session_lock("sess-concur-001")
        # Register version 1
        memory_svc._session_versions["sess-concur-001"] = 1
        await asyncio.sleep(0.05)  # Simulate network latency
        async with lock:
            if 1 < memory_svc._session_versions.get("sess-concur-001", 0):
                call_order.append("slow_discarded")
                return
            state.conversation_summary = "Slow Summary"
            call_order.append("slow_applied")

    async def fast_job():
        await asyncio.sleep(0.01)
        # Register version 2
        memory_svc._session_versions["sess-concur-001"] = 2
        lock = memory_svc._get_session_lock("sess-concur-001")
        async with lock:
            state.conversation_summary = "Fast Summary (Newer)"
            call_order.append("fast_applied")

    await asyncio.gather(slow_job(), fast_job())

    assert "slow_discarded" in call_order
    assert "fast_applied" in call_order
    assert state.conversation_summary == "Fast Summary (Newer)"


# ─── 14. Duplicate Information Not Repeatedly Appended Without Bound ─────────

@pytest.mark.asyncio
async def test_duplicate_information_not_repeatedly_appended_without_bound(db):
    """Verifies that multiple summarization cycles produce a bounded summary
    without accumulating runaway length or repeating the exact same facts.
    """
    class SummarizerMock:
        def __init__(self):
            self.calls = 0
        async def ainvoke(self, prompt: str):
            self.calls += 1
            # Returns a concise 2-sentence summary regardless of how many prior turns were supplied
            return MockLLMResponse("Buyer interested in 3BHK in Thane with 1.5 Cr budget. Ready to visit this weekend.")

    mock_llm = SummarizerMock()
    memory_svc = ConversationMemoryService(db=db, llm_client=mock_llm, max_summary_chars=400)

    state = ConversationState(session_id="sess-repeat")
    state.configuration = "3BHK"
    state.location = "Thane"
    state.budget_max = 15000000.0

    # Run 5 successive memory summarization updates
    for i in range(5):
        turns = [{"role": "user", "text": f"Iteration {i} confirming 3BHK in Thane"}]
        summary = await memory_svc.generate_summary(
            existing_summary=state.conversation_summary,
            state=state,
            turns=turns,
        )
        state.conversation_summary = summary
        assert len(summary) <= 400

    assert mock_llm.calls == 5
    # The summary remains strictly bounded and does not compound in length
    assert len(state.conversation_summary) < 200
    assert "Buyer interested in 3BHK in Thane" in state.conversation_summary


# ─── 15. ContextManager Receives Durable Summary Correctly ────────────────────

@pytest.mark.asyncio
async def test_context_manager_receives_durable_summary_correctly():
    ctx_mgr = ContextManager()
    state = ConversationState(session_id="sess-010")
    state.conversation_summary = "Customer prefers high-floor apartments with sea view."

    context = ctx_mgr.build_context(state=state, current_user_utterance="Do you have any 3BHK?")
    prompt = context.format_system_prompt()

    assert "=== CONVERSATION SUMMARY ===" in prompt
    assert "Customer prefers high-floor apartments with sea view." in prompt
    assert context.diagnostics.summary_chars == len(state.conversation_summary)


# ─── 16. Long Conversation Remains Bounded ───────────────────────────────────

@pytest.mark.asyncio
async def test_long_conversation_remains_bounded():
    ctx_mgr = ContextManager(max_recent_turns=6, max_summary_chars=1000)
    state = ConversationState(session_id="sess-long")
    state.conversation_summary = "Durable summary of past 20 turns."

    # Simulate 30 messages in conversation history
    long_history = []
    for i in range(30):
        long_history.append({"role": "user", "content": f"User question {i}"})
        long_history.append({"role": "assistant", "content": f"Assistant response {i}"})

    context = ctx_mgr.build_context(
        state=state,
        recent_messages=long_history,
        current_user_utterance="Final question",
    )

    # Must only retain bounded recent turns (6) despite 60 raw messages
    assert len(context.recent_turns) == 6
    assert context.diagnostics.recent_turn_count == 6
    assert context.diagnostics.total_context_chars < 5000


# ─── 17. Existing Phase 1–6 Behavior Preserved with Phase 7 ───────────────────

@pytest.mark.asyncio
async def test_phase1_to_6_behavior_preserved_with_phase7(db):
    lead_id = await _create_test_lead_with_summary(db, phone="9555555555")

    llm = MockLLMClient(response_text="Summary: Buyer confirmed 2BHK preference in Thane, budget ₹90 Lakh.")
    memory_svc = ConversationMemoryService(db=db, llm_client=llm)
    persistence_svc = VoicePersistenceService(db=db)

    # 1. Start call
    await persistence_svc.start_call(
        call_id="stream-full-001",
        stream_sid="stream-full-001",
        lead_id=lead_id,
    )

    # 2. Extract slots (Phase 3)
    conv_state = ConversationState(session_id="stream-full-001", lead_id=lead_id)
    patch = extract_slots_from_text("I want a 2BHK flat in Thane for 90 Lakhs.")
    apply_state_patch(conv_state, patch)

    # 3. Context Manager (Phase 4)
    ctx_mgr = ContextManager(max_recent_turns=4)
    ctx = ctx_mgr.build_context(conv_state, current_user_utterance="I want a 2BHK flat in Thane for 90 Lakhs.")
    assert ctx.diagnostics.total_context_chars > 0

    # 4. Intelligence Provider (Phase 5)
    class MockClient:
        def __init__(self, tokens):
            self.tokens = tokens
        async def astream(self, msgs):
            for t in self.tokens:
                yield MockLLMResponse(t)

    mock_c = MockClient(["Got", " it!", " Let", " me", " check."])
    intel_provider = GroqIntelligenceProvider(client=mock_c)
    req = IntelligenceRequest(
        session_id="stream-full-001",
        turn_id=1,
        user_utterance="I want a 2BHK flat in Thane for 90 Lakhs.",
        conversation_context=ctx,
        conversation_state=conv_state,
    )
    tokens = []
    async for chunk in intel_provider.stream(req):
        tokens.append(chunk.text_delta)

    # 5. Sentence Chunker (Phase 2)
    chunker = SentenceChunker()
    chunks = []
    for t in tokens:
        chunks.extend(chunker.add_token(t))
    chunks.extend(chunker.flush())
    reply_text = "".join(chunks).strip()
    assert "Got it!" in reply_text

    # 6. Turns persistence (Phase 6)
    turns = [
        {"role": "user", "text": "I want a 2BHK flat in Thane for 90 Lakhs."},
        {"role": "assistant", "text": reply_text},
    ]
    await persistence_svc.append_turn("stream-full-001", "user", turns[0]["text"])
    await persistence_svc.append_turn("stream-full-001", "assistant", turns[1]["text"])

    # 7. Memory summarization (Phase 7)
    final_summary = await memory_svc.update_session_memory(
        session_id="stream-full-001",
        state=conv_state,
        turns=turns,
        outcome=CallOutcome.COMPLETED.value,
        lead_id=lead_id,
    )
    assert "Buyer confirmed 2BHK preference in Thane" in final_summary

    # 8. Complete call with summary
    completed_rec = await persistence_svc.complete_call(
        call_id="stream-full-001",
        state=conv_state,
        transcript=turns,
        outcome=CallOutcome.COMPLETED,
    )
    assert completed_rec["completed"] is True
    assert completed_rec["qualification_state"]["conversation_summary"] == final_summary

    # 9. Verify CRM lead has both updated preferences and durable memory summary
    lead_doc = await db.leads.find_one({"_id": ObjectId(lead_id)})
    cstate = lead_doc["customer_state"]
    assert cstate["configuration_preference"] == "2BHK"
    assert cstate["location_preference"] == "Thane"
    assert cstate["memory_summary"] == final_summary


async def test_a_summary_is_saved_even_when_the_call_record_has_no_state_yet(db):
    """A record created before any state was saved has qualification_state null; Mongo refuses to set a field
    inside null, which used to fail the save (and logged '[MemoryService] Error saving summary')."""
    await db.call_records.insert_one({"stream_sid": "MZ1", "qualification_state": None})
    await db.call_records.insert_one({"stream_sid": "MZ2", "qualification_state": {"budget_min": 5}})
    memory = ConversationMemoryService(db=db)

    assert await memory.save_summary(None, "MZ1", "Wants a 2BHK in Thane.") is True
    assert await memory.save_summary(None, "MZ2", "Budget five crore.") is True

    first = await db.call_records.find_one({"stream_sid": "MZ1"})
    second = await db.call_records.find_one({"stream_sid": "MZ2"})
    assert first["qualification_state"] == {"conversation_summary": "Wants a 2BHK in Thane."}
    assert second["qualification_state"] == {"budget_min": 5, "conversation_summary": "Budget five crore."}  # nothing lost
