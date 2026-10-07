"""Tests for Voice Pipeline Phase 5: IntelligenceProvider Abstraction.
Verifies framework-agnostic intelligence interface, Groq adapter, streaming chunks,
<think> tag filtering, cancellation propagation, error propagation, factory creation,
and integration with ContextManager and SentenceChunker.
"""
import asyncio
import pytest

from app.api.v1.voice import CallSessionState
from app.services.voice.chunker import SentenceChunker
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import (
    GroqIntelligenceProvider,
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
    create_intelligence_provider,
)
from app.services.voice.state import ConversationState


class MockLLMChunk:
    def __init__(self, content: str):
        self.content = content


class MockLLMClient:
    """Mock LLM client simulating streaming token fragments."""

    def __init__(self, tokens: list[str], should_raise: Exception | None = None, delay: float = 0.0):
        self.tokens = tokens
        self.should_raise = should_raise
        self.delay = delay

    async def astream(self, messages):
        if self.should_raise:
            raise self.should_raise
        for token in self.tokens:
            if self.delay > 0:
                await asyncio.sleep(self.delay)
            yield MockLLMChunk(token)


# ─── Test 1: Interface & Instantiation ─────────────────────────────────────────
def test_provider_interface_instantiation():
    """Verify IntelligenceProvider cannot be instantiated directly and concrete adapter can."""
    with pytest.raises(TypeError):
        IntelligenceProvider()  # Abstract class

    provider = GroqIntelligenceProvider()
    assert isinstance(provider, IntelligenceProvider)


# ─── Test 2: Factory Creation ─────────────────────────────────────────────────
def test_factory_creation():
    """Verify create_intelligence_provider returns the requested provider or raises ValueError."""
    provider = create_intelligence_provider("groq", temperature=0.5)
    assert isinstance(provider, GroqIntelligenceProvider)
    assert provider.temperature == 0.5

    with pytest.raises(ValueError, match="Unsupported intelligence provider type"):
        create_intelligence_provider("unsupported_backend")


# ─── Test 3: Groq Adapter Streams Chunks in Order ─────────────────────────────
@pytest.mark.asyncio
async def test_groq_provider_streams_chunks_in_order():
    """Verify GroqIntelligenceProvider streams IntelligenceChunks in exact sequence."""
    tokens = ["Hello", "!", " How", " can", " I", " assist", " you", "?"]
    mock_client = MockLLMClient(tokens)
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    state = ConversationState()
    ctx = cm.build_context(state=state, current_user_utterance="Hello")
    req = IntelligenceRequest(
        user_utterance="Hello",
        conversation_context=ctx,
        conversation_state=state,
    )

    received_chunks: list[IntelligenceChunk] = []
    async for chunk in provider.stream(req):
        if chunk.text_delta:
            received_chunks.append(chunk)

    assert [c.text_delta for c in received_chunks] == tokens
    assert str(received_chunks[0]) == "Hello"


# ─── Test 4: Think Tag Filtering ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_groq_provider_filters_think_tags():
    """Verify reasoning <think>...</think> tags from Qwen models are cleanly filtered."""
    tokens = ["<think>", "Evaluating user query...", "</think>", "Hello", " caller!"]
    mock_client = MockLLMClient(tokens)
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    state = ConversationState()
    ctx = cm.build_context(state=state, current_user_utterance="Hi")
    req = IntelligenceRequest(user_utterance="Hi", conversation_context=ctx)

    received = [c.text_delta async for c in provider.stream(req) if c.text_delta]
    assert received == ["Hello", " caller!"]


# ─── Test 5: Empty Output Handled Safely ──────────────────────────────────────
@pytest.mark.asyncio
async def test_groq_provider_empty_output_handled():
    """Verify empty LLM streams are handled gracefully without exceptions."""
    mock_client = MockLLMClient([])
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    ctx = cm.build_context(state=ConversationState(), current_user_utterance="Silence")
    req = IntelligenceRequest(user_utterance="Silence", conversation_context=ctx)

    chunks = [c async for c in provider.stream(req)]
    # Should only contain final termination chunk with empty delta
    text_deltas = [c.text_delta for c in chunks if c.text_delta]
    assert text_deltas == []
    assert any(c.is_final for c in chunks)


# ─── Test 6: Provider Exception Propagation ───────────────────────────────────
@pytest.mark.asyncio
async def test_groq_provider_exception_propagation():
    """Verify API exceptions from the underlying client propagate without being swallowed."""
    mock_client = MockLLMClient([], should_raise=RuntimeError("Groq service rate limited"))
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    ctx = cm.build_context(state=ConversationState(), current_user_utterance="Hi")
    req = IntelligenceRequest(user_utterance="Hi", conversation_context=ctx)

    with pytest.raises(RuntimeError, match="Groq service rate limited"):
        async for _ in provider.stream(req):
            pass


# ─── Test 7: Cancellation Propagation ─────────────────────────────────────────
@pytest.mark.asyncio
async def test_groq_provider_cancellation_propagation():
    """Verify asyncio.CancelledError is re-raised cleanly on interruption."""
    mock_client = MockLLMClient([], should_raise=asyncio.CancelledError())
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    ctx = cm.build_context(state=ConversationState(), current_user_utterance="Hi")
    req = IntelligenceRequest(user_utterance="Hi", conversation_context=ctx)

    with pytest.raises(asyncio.CancelledError):
        async for _ in provider.stream(req):
            pass


# ─── Test 8: ContextManager to IntelligenceRequest Integration ────────────────
@pytest.mark.asyncio
async def test_context_manager_to_intelligence_request_flow():
    """Verify ContextManager output seamlessly feeds into IntelligenceRequest and Provider."""
    cm = ContextManager(max_recent_turns=4)
    state = ConversationState(configuration="2BHK", location="Thane", budget_max=12000000.0)
    ctx = cm.build_context(state=state, current_user_utterance="Is parking included?")

    req = IntelligenceRequest(
        session_id="stream_test_flow",
        turn_id=1,
        user_utterance="Is parking included?",
        conversation_context=ctx,
        conversation_state=state,
    )

    mock_client = MockLLMClient(["Yes", ", one", " covered", " spot."])
    provider = GroqIntelligenceProvider(client=mock_client)

    received_text = "".join([c.text_delta async for c in provider.stream(req)])
    assert received_text == "Yes, one covered spot."


# ─── Test 9: Voice Pipeline Uses IntelligenceProvider ─────────────────────────
def test_voice_pipeline_does_not_directly_depend_on_chatgroq():
    """Verify app.api.v1.voice does not import ChatGroq or get_llm directly."""
    import app.api.v1.voice as voice_mod

    assert "ChatGroq" not in voice_mod.__dict__
    assert "get_llm" not in voice_mod.__dict__
    assert "create_intelligence_provider" in voice_mod.__dict__
    assert "IntelligenceProvider" in voice_mod.__dict__


# ─── Test 10: Barge-in Cancels Active Intelligence Generation ─────────────────
@pytest.mark.asyncio
async def test_barge_in_cancels_active_intelligence_generation():
    """Verify barge-in interruption cancels active task streaming from IntelligenceProvider."""
    session = CallSessionState(stream_sid="stream_barge_in_intel")
    mock_client = MockLLMClient(["Token 1", "Token 2", "Token 3"], delay=0.1)
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    ctx = cm.build_context(state=session.conversation_state, current_user_utterance="Hello")
    req = IntelligenceRequest(user_utterance="Hello", conversation_context=ctx)

    async def streaming_task():
        async for chunk in provider.stream(req):
            await asyncio.sleep(0.05)

    task = asyncio.create_task(streaming_task())
    session.current_generation_task = task
    initial_gen_id = session.current_generation_id

    # Interruption triggered
    new_gen_id = session.request_interruption()
    await asyncio.sleep(0.01)

    assert new_gen_id == initial_gen_id + 1
    assert task.cancelled() is True


# ─── Test 11: Intelligence Chunks Pipelined to Sentence Chunker ───────────────
@pytest.mark.asyncio
async def test_intelligence_streaming_to_sentence_chunker():
    """Verify tokens streamed from IntelligenceProvider can be immediately processed by SentenceChunker."""
    tokens = ["Looking", " for", " a", " 2BHK", " in", " Thane", ".", " What", " is", " your", " budget", "?"]
    mock_client = MockLLMClient(tokens)
    provider = GroqIntelligenceProvider(client=mock_client)

    cm = ContextManager()
    ctx = cm.build_context(state=ConversationState(), current_user_utterance="I want a flat")
    req = IntelligenceRequest(user_utterance="I want a flat", conversation_context=ctx)

    chunker = SentenceChunker(min_chunk_len=10, max_chunk_len=120)
    completed_phrases: list[str] = []

    async for chunk in provider.stream(req):
        if chunk.text_delta:
            new_phrases = chunker.add_token(chunk.text_delta)
            completed_phrases.extend(new_phrases)

    completed_phrases.extend(chunker.flush())

    assert len(completed_phrases) >= 1
    full_text = " ".join(completed_phrases)
    assert "Looking for a 2BHK in Thane." in full_text
    assert "What is your budget?" in full_text
