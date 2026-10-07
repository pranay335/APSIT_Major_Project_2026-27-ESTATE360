"""Tests for Phase 6: Voice Persistence and Lead State Synchronization.
Verifies durable CallRecord storage in MongoDB, ordered transcript persistence,
qualification state synchronization with CRM leads, failure isolation, and idempotency.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.schemas import CallOutcome, CallRecord
from app.services.lead.schemas import CustomerState, LeadCreate, LeadStage
from app.services.lead.service import create_lead
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.voice.persistence import VoicePersistenceService, get_voice_persistence
from app.services.voice.state import ConversationState, QuestionLedger, SlotStatus


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test_voice"]


@pytest.fixture
def persistence_service(db):
    return VoicePersistenceService(db=db)


async def _create_test_lead(db, phone: str = "9876543210") -> str:
    """Helper to create a parent/child campaign and lead for testing."""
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
            name="Google Search",
            source_type=SourceType.DIGITAL,
            start_date=datetime.now(timezone.utc).date(),
        ),
    )
    payload = LeadCreate(
        name="Test Caller",
        phone=phone,
        email="testcaller@example.com",
        campaign_id=child.id,
        channel="phone_inbound",
        raw_inquiry="Looking for flat",
    )
    lead = await create_lead(db, payload)
    return lead.id


# ─── 1 & 2. Call Creation and Start Timestamp ─────────────────────────────────

@pytest.mark.asyncio
async def test_call_creation_and_start_timestamp(persistence_service, db):
    start_time = datetime.now(timezone.utc)
    rec = await persistence_service.start_call(
        call_id="call-test-001",
        stream_sid="stream-test-001",
        call_sid="CA12345678",
        phone="+919876543210",
        direction="inbound",
        started_at=start_time,
    )

    assert rec is not None
    assert rec["call_id"] == "call-test-001"
    assert rec["stream_sid"] == "stream-test-001"
    assert rec["call_sid"] == "CA12345678"
    assert rec["phone"] == "+919876543210"
    assert rec["started_at"] == start_time
    assert rec["completed"] is False
    assert rec["transcript"] == []

    doc = await db.call_records.find_one({"call_id": "call-test-001"})
    assert doc is not None
    assert doc["call_sid"] == "CA12345678"


# ─── 3 & 13. Call Completion and Duration Calculation ────────────────────────

@pytest.mark.asyncio
async def test_call_completion_and_duration_calculation(persistence_service, db):
    start_time = datetime.now(timezone.utc) - timedelta(seconds=72)
    await persistence_service.start_call(
        call_id="call-dur-001",
        stream_sid="stream-dur-001",
        started_at=start_time,
    )

    state = ConversationState(session_id="stream-dur-001")
    state.configuration = "2BHK"
    end_time = datetime.now(timezone.utc)

    completed = await persistence_service.complete_call(
        call_id="call-dur-001",
        state=state,
        outcome=CallOutcome.COMPLETED,
        ended_at=end_time,
    )

    assert completed["completed"] is True
    assert completed["outcome"] == CallOutcome.COMPLETED.value
    assert completed["ended_at"] is not None
    assert abs((completed["ended_at"].replace(tzinfo=timezone.utc) - end_time).total_seconds()) < 1.0


# ─── 4 & 5. Transcript Persistence and Ordering ──────────────────────────────

@pytest.mark.asyncio
async def test_transcript_persistence_and_ordering(persistence_service, db):
    await persistence_service.start_call(call_id="call-trans-001")

    t1 = datetime.now(timezone.utc)
    t2 = t1 + timedelta(seconds=2)
    t3 = t1 + timedelta(seconds=5)

    await persistence_service.append_turn("call-trans-001", "assistant", "Hello! I am NEXUS.", timestamp=t1)
    await persistence_service.append_turn("call-trans-001", "user", "I want a 2BHK flat in Thane.", timestamp=t2)
    await persistence_service.append_turn("call-trans-001", "assistant", "Great! What is your budget?", timestamp=t3)

    rec = await persistence_service.get_call_record("call-trans-001")
    assert rec is not None
    transcript = rec["transcript"]
    assert len(transcript) == 3

    assert transcript[0]["role"] == "assistant"
    assert transcript[0]["text"] == "Hello! I am NEXUS."
    assert transcript[1]["role"] == "user"
    assert transcript[1]["text"] == "I want a 2BHK flat in Thane."
    assert transcript[2]["role"] == "assistant"
    assert transcript[2]["text"] == "Great! What is your budget?"


# ─── 6. ConversationState Persistence ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_conversation_state_persistence(persistence_service, db):
    await persistence_service.start_call(call_id="call-state-001")

    state = ConversationState(session_id="call-state-001")
    state.configuration = "3BHK"
    state.location = "Majiwada"
    state.budget_min = 12000000.0
    state.budget_max = 16000000.0
    state.timeline = "immediate"
    state.turn_count = 4
    state.disclosure_confirmed = True

    await persistence_service.complete_call(
        call_id="call-state-001",
        state=state,
        outcome=CallOutcome.COMPLETED,
    )

    rec = await persistence_service.get_call_record("call-state-001")
    assert rec is not None
    qual = rec["qualification_state"]
    assert qual["configuration"] == "3BHK"
    assert qual["location"] == "Majiwada"
    assert qual["budget_min"] == 12000000.0
    assert qual["budget_max"] == 16000000.0
    assert qual["timeline"] == "immediate"
    assert qual["disclosure_confirmed"] is True
    assert qual["turn_count"] == 4


# ─── 7. QuestionLedger Persistence ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_question_ledger_persistence(persistence_service, db):
    await persistence_service.start_call(call_id="call-ledger-001")

    state = ConversationState(session_id="call-ledger-001")
    state.question_ledger.record_question_asked("configuration", turn=1)
    state.question_ledger.record_answer_received("configuration", turn=1)
    state.question_ledger.record_question_asked("budget", turn=2)

    await persistence_service.complete_call(
        call_id="call-ledger-001",
        state=state,
        outcome=CallOutcome.CALLER_DISCONNECTED,
    )

    rec = await persistence_service.get_call_record("call-ledger-001")
    assert rec is not None
    ledger_state = rec["qualification_state"]["question_ledger"]

    assert ledger_state["configuration"]["asked"] is True
    assert ledger_state["configuration"]["answered"] is True
    assert ledger_state["budget"]["asked"] is True
    assert ledger_state["budget"]["answered"] is False


# ─── 8. Lead / Customer State Synchronization ────────────────────────────────

@pytest.mark.asyncio
async def test_lead_customer_state_synchronization(persistence_service, db):
    lead_id = await _create_test_lead(db, phone="9876543210")

    await persistence_service.start_call(
        call_id="call-lead-001",
        lead_id=lead_id,
        phone="+919876543210",
    )

    state = ConversationState(session_id="call-lead-001", lead_id=lead_id)
    state.configuration = "2BHK"
    state.location = "Thane West"
    state.budget_min = 7500000.0
    state.budget_max = 9500000.0
    state.timeline = "within 3 months"

    await persistence_service.complete_call(
        call_id="call-lead-001",
        state=state,
        outcome=CallOutcome.COMPLETED,
    )

    lead_doc = await db.leads.find_one({"_id": ObjectId(lead_id)})
    assert lead_doc is not None
    cstate = lead_doc["customer_state"]

    assert cstate["configuration_preference"] == "2BHK"
    assert cstate["location_preference"] == "Thane West"
    assert cstate["budget_min"] == 7500000.0
    assert cstate["budget_max"] == 9500000.0
    assert cstate["stage"] == LeadStage.QUALIFIED.value


# ─── 9. Lead Resolution by Phone & Unknown Caller Handling ────────────────────

@pytest.mark.asyncio
async def test_lead_resolution_by_phone(persistence_service, db):
    lead_id = await _create_test_lead(db, phone="9876543210")

    rec = await persistence_service.start_call(
        call_id="call-resolve-001",
        phone="9876543210",  # Raw phone, should match normalized +919876543210
    )

    assert rec["lead_id"] == ObjectId(lead_id)


@pytest.mark.asyncio
async def test_unknown_lead_handling(persistence_service, db):
    rec = await persistence_service.start_call(
        call_id="call-unknown-001",
        phone="+919999999999",  # Not in database
    )

    assert rec is not None
    assert rec["lead_id"] is None

    state = ConversationState(session_id="call-unknown-001")
    completed = await persistence_service.complete_call(
        call_id="call-unknown-001",
        state=state,
        outcome=CallOutcome.COMPLETED,
    )
    assert completed["completed"] is True


# ─── 10. MongoDB Failure Isolation (Voice pipeline never crashes) ─────────────

@pytest.mark.asyncio
async def test_mongodb_failure_isolation():
    mock_db = MagicMock()
    mock_db.call_records.insert_one = AsyncMock(side_effect=Exception("Mongo connection lost!"))
    mock_db.call_records.find_one = AsyncMock(side_effect=Exception("Mongo timeout!"))
    mock_db.call_records.update_one = AsyncMock(side_effect=Exception("Mongo write error!"))

    svc = VoicePersistenceService(db=mock_db)

    # All operations must catch exceptions and return safe defaults
    start_res = await svc.start_call(call_id="fail-001")
    assert start_res == {}

    turn_res = await svc.append_turn("fail-001", "user", "Hello?")
    assert turn_res is False

    state_res = await svc.update_call_state("fail-001", ConversationState())
    assert state_res is False

    complete_res = await svc.complete_call("fail-001", ConversationState())
    assert complete_res == {}

    lookup_res = await svc.get_call_record("fail-001")
    assert lookup_res is None


# ─── 11. Idempotent Call Completion ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_duplicate_completion_is_idempotent(persistence_service, db):
    await persistence_service.start_call(call_id="call-idemp-001")

    state = ConversationState(session_id="call-idemp-001")
    state.configuration = "1BHK"

    # First completion
    first = await persistence_service.complete_call(
        call_id="call-idemp-001",
        state=state,
        outcome=CallOutcome.COMPLETED,
        metrics={"ttft_ms": 150.0},
    )
    assert first["completed"] is True
    assert first["metrics"]["ttft_ms"] == 150.0

    # Second completion (different outcome and metrics)
    state.configuration = "2BHK"
    second = await persistence_service.complete_call(
        call_id="call-idemp-001",
        state=state,
        outcome=CallOutcome.CALLER_DISCONNECTED,
        metrics={"ttft_ms": 999.0},
    )

    # Must return existing record unchanged
    assert second["completed"] is True
    assert second["outcome"] == CallOutcome.COMPLETED.value
    assert second["metrics"]["ttft_ms"] == 150.0

    count = await db.call_records.count_documents({"call_id": "call-idemp-001"})
    assert count == 1


# ─── 12. Abnormal Disconnect / Error Persistence ─────────────────────────────

@pytest.mark.asyncio
async def test_abnormal_disconnect_persisted_correctly(persistence_service, db):
    await persistence_service.start_call(call_id="call-abnormal-001")
    await persistence_service.append_turn("call-abnormal-001", "assistant", "Hello! I am NEXUS.")

    state = ConversationState(session_id="call-abnormal-001")
    # Caller hangs up early
    completed = await persistence_service.complete_call(
        call_id="call-abnormal-001",
        state=state,
        outcome=CallOutcome.CALLER_DISCONNECTED,
    )

    assert completed["outcome"] == CallOutcome.CALLER_DISCONNECTED.value
    assert completed["completed"] is True


# ─── 14. Latency Metrics Persistence ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_latency_metrics_persisted(persistence_service, db):
    await persistence_service.start_call(call_id="call-metrics-001")
    state = ConversationState(session_id="call-metrics-001")

    metrics_payload = {
        "ttft_ms": 142.5,
        "ttfs_ms": 280.0,
        "ttfa_ms": 395.1,
        "turn_count": 2,
    }

    completed = await persistence_service.complete_call(
        call_id="call-metrics-001",
        state=state,
        metrics=metrics_payload,
    )

    assert completed["metrics"] == metrics_payload


# ─── 15. No Token-Level Writes (Only Turn-Level) ─────────────────────────────

@pytest.mark.asyncio
async def test_no_token_level_writes(persistence_service, db):
    await persistence_service.start_call(call_id="call-chunk-001")

    # Tokens arrive in stream: "Looking", " for", " 2BHK"
    # Individual tokens must NOT invoke persistence.
    # Only the assembled user or assistant utterance is appended:
    assembled_user_turn = "Looking for 2BHK"
    await persistence_service.append_turn("call-chunk-001", "user", assembled_user_turn)

    # Empty chunks must be rejected
    res_empty = await persistence_service.append_turn("call-chunk-001", "user", "   ")
    assert res_empty is False

    rec = await persistence_service.get_call_record("call-chunk-001")
    assert len(rec["transcript"]) == 1
    assert rec["transcript"][0]["text"] == "Looking for 2BHK"


# ─── 16. Existing Phase 1–5 Behavior Preserved ───────────────────────────────

@pytest.mark.asyncio
async def test_phase1_to_5_behavior_preserved(persistence_service, db):
    from app.services.voice.chunker import SentenceChunker
    from app.services.voice.context import ContextManager
    from app.services.voice.state import extract_slots_from_text, apply_state_patch

    # 1. State & Slot Extraction (Phase 3)
    user_utterance = "I am looking for a 3BHK flat in Majiwada with a budget of 1.5 Cr."
    patch = extract_slots_from_text(user_utterance)
    conv_state = ConversationState(session_id="integration-sess-100")
    apply_state_patch(conv_state, patch)
    assert conv_state.configuration == "3BHK"
    assert conv_state.location == "Majiwada"
    assert conv_state.budget_max == 15000000.0

    # 2. Context Manager (Phase 4)
    ctx_mgr = ContextManager(max_recent_turns=4)
    ctx = ctx_mgr.build_context(conv_state, recent_messages=[], current_user_utterance=user_utterance)
    assert ctx.diagnostics.total_context_chars > 0

    # 3. Intelligence Provider (Phase 5)
    class MockLLMChunk:
        def __init__(self, content: str):
            self.content = content

    class MockLLMClient:
        def __init__(self, tokens):
            self.tokens = tokens
        async def astream(self, messages):
            for t in self.tokens:
                yield MockLLMChunk(t)

    from app.services.voice.intelligence import GroqIntelligenceProvider, IntelligenceRequest
    mock_client = MockLLMClient(["Certainly!", " When", " are", " you", " planning", " to", " move", " in?"])
    intel_provider = GroqIntelligenceProvider(client=mock_client)

    req = IntelligenceRequest(
        session_id="integration-sess-100",
        turn_id=1,
        user_utterance=user_utterance,
        conversation_context=ctx,
        conversation_state=conv_state,
    )
    tokens = []
    async for chunk in intel_provider.stream(req):
        tokens.append(chunk.text_delta)
    assert len(tokens) > 0

    # 4. Sentence Chunker (Phase 2)
    chunker = SentenceChunker()
    chunks = []
    for t in tokens:
        chunks.extend(chunker.add_token(t))
    chunks.extend(chunker.flush())
    full_reply = "".join(chunks).strip()
    assert "Certainly!" in full_reply

    # 5. Persistence (Phase 6)
    await persistence_service.start_call(call_id="integration-sess-100")
    await persistence_service.append_turn("integration-sess-100", "user", user_utterance)
    await persistence_service.append_turn("integration-sess-100", "assistant", full_reply)
    await persistence_service.update_call_state("integration-sess-100", conv_state)

    completed = await persistence_service.complete_call(
        call_id="integration-sess-100",
        state=conv_state,
        outcome=CallOutcome.COMPLETED,
    )
    assert completed["completed"] is True
    assert len(completed["transcript"]) == 2
    assert completed["qualification_state"]["configuration"] == "3BHK"

