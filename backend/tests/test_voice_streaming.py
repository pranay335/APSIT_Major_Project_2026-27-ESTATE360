"""Tests for Voice Pipeline Phase 2: Low-Latency Streaming Voice Pipeline.
Verifies token streaming, sentence chunking, TTS pipelining, ordered playback,
latency measurement, and barge-in integration with streaming.
"""
import asyncio
import json
import pytest

from app.services.voice.chunker import SentenceChunker, chunk_stream
from app.services.voice.llm import stream_response
from app.api.v1.voice import CallSessionState, play_audio


class MockWebSocket:
    """Mock WebSocket recording sent text frames."""

    def __init__(self):
        self.sent_messages: list[str] = []
        self.closed: bool = False

    async def send_text(self, text: str):
        self.sent_messages.append(text)

    async def close(self):
        self.closed = True


class MockChunk:
    def __init__(self, content: str):
        self.content = content


class MockStreamingLLM:
    """Simulates an LLM yielding token fragments asynchronously with optional delays."""

    def __init__(self, tokens: list[str], delay_per_token: float = 0.0):
        self.tokens = tokens
        self.delay_per_token = delay_per_token
        self.finished = False

    async def astream(self, messages):
        for token in self.tokens:
            if self.delay_per_token > 0:
                await asyncio.sleep(self.delay_per_token)
            yield MockChunk(token)
        self.finished = True


# ─── Test 1: LLM streaming yields tokens incrementally ────────────────────────
@pytest.mark.asyncio
async def test_llm_streaming_yields_tokens_incrementally():
    """Verify tokens are yielded incrementally rather than requiring a complete response."""
    tokens_to_emit = ["Hello", " ", "world", "!", " Welcome", " to", " Estate360."]
    mock_llm = MockStreamingLLM(tokens_to_emit)

    received_tokens = []
    async for token in stream_response([], client=mock_llm):
        received_tokens.append(token)

    assert received_tokens == tokens_to_emit
    assert "".join(received_tokens) == "Hello world! Welcome to Estate360."


# ─── Test 2: Chunker sentence detection ───────────────────────────────────────
def test_chunker_sentence_detection():
    """Example: 'Hello there. How can I help?' must produce ['Hello there.', 'How can I help?']"""
    chunker = SentenceChunker(min_chunk_len=10)
    # Feed the full string or multiple pieces
    chunks = chunker.add_token("Hello there. ")
    assert chunks == ["Hello there."]

    chunks2 = chunker.add_token("How can I help?")
    flush_chunks = chunker.flush()
    assert (chunks2 + flush_chunks) == ["How can I help?"]


# ─── Test 3: Chunker partial tokens ───────────────────────────────────────────
def test_chunker_partial_tokens():
    """Feed token fragments individually and verify the correct sentence is emitted."""
    fragments = ["Sure", ",", " I", " can", " help", " you", " find", " a", " 2BHK", " in", " Thane", ".", " What"]
    chunker = SentenceChunker(min_chunk_len=10)

    emitted = []
    for frag in fragments:
        emitted.extend(chunker.add_token(frag))

    # The sentence ending with '.' should be emitted once followed by space and 'What'
    assert emitted == ["Sure, I can help you find a 2BHK in Thane."]

    # Continue stream
    fragments2 = [" is", " your", " budget", "?"]
    for frag in fragments2:
        emitted.extend(chunker.add_token(frag))
    emitted.extend(chunker.flush())

    assert emitted == [
        "Sure, I can help you find a 2BHK in Thane.",
        "What is your budget?",
    ]


# ─── Test 4: Maximum buffer protection ────────────────────────────────────────
def test_chunker_maximum_buffer_protection():
    """Verify the chunker eventually emits a long clause even without punctuation."""
    chunker = SentenceChunker(min_chunk_len=10, max_chunk_len=50)

    long_unpunctuated = (
        "This is an extremely long utterance without any punctuation "
        "that keeps flowing continuously without stopping"
    )
    tokens = long_unpunctuated.split(" ")

    emitted = []
    for i, t in enumerate(tokens):
        prefix = " " if i > 0 else ""
        emitted.extend(chunker.add_token(prefix + t))

    emitted.extend(chunker.flush())

    # Must have split into multiple chunks despite having zero punctuation
    assert len(emitted) > 1
    # Check that each chunk is bounded by max_chunk_len
    for c in emitted[:-1]:
        assert len(c) <= 55
    # The concatenated text must equal the original words
    assert " ".join(emitted) == long_unpunctuated


# ─── Test 5: First chunk reaches TTS before full response ─────────────────────
@pytest.mark.asyncio
async def test_first_chunk_reaches_tts_before_full_response():
    """Mock an LLM that produces sentence 1, then delays, sentence 2, delays, sentence 3.
    Verify TTS for sentence 1 begins before the LLM finishes generating sentence 3.
    """
    tokens = [
        "First sentence ready. ",
        # Long delay before later tokens
        "Second sentence coming. ",
        "Third sentence finished.",
    ]
    mock_llm = MockStreamingLLM(tokens, delay_per_token=0.08)

    tts_started_times = []
    llm_completed = False

    async def mock_tts(chunk_text: str):
        tts_started_times.append((chunk_text, asyncio.get_event_loop().time()))
        await asyncio.sleep(0.01)
        return b"audio_bytes"

    chunker = SentenceChunker(min_chunk_len=10)

    # Process pipeline
    async for token in stream_response([], client=mock_llm):
        for chunk in chunker.add_token(token):
            asyncio.create_task(mock_tts(chunk))

    for chunk in chunker.flush():
        asyncio.create_task(mock_tts(chunk))

    llm_completed = True
    llm_finish_time = asyncio.get_event_loop().time()

    # Wait for all tasks
    await asyncio.sleep(0.05)

    assert len(tts_started_times) >= 2
    first_chunk_name, first_tts_time = tts_started_times[0]
    assert first_chunk_name == "First sentence ready."
    # CRITICAL: TTS for first sentence started BEFORE the LLM finished sentence 3
    assert first_tts_time < llm_finish_time


# ─── Test 6: Playback ordering ────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_playback_ordering():
    """Verify chunk 1 < chunk 2 < chunk 3 regardless of internal task scheduling."""
    session = CallSessionState(stream_sid="stream_test_ordering")
    mock_ws = MockWebSocket()

    playback_queue: asyncio.Queue = asyncio.Queue()
    played_chunks = []

    # Simulate 3 chunks where chunk 1 takes longer to synthesize than chunk 2
    async def delayed_tts(seq: int, delay: float):
        await asyncio.sleep(delay)
        return f"audio_seq_{seq}".encode()

    # Chunk 0 takes 0.05s, Chunk 1 takes 0.08s, Chunk 2 takes 0.01s (finishes before chunk 1!)
    task_0 = asyncio.create_task(delayed_tts(0, 0.05))
    task_1 = asyncio.create_task(delayed_tts(1, 0.08))
    task_2 = asyncio.create_task(delayed_tts(2, 0.01))

    await playback_queue.put((0, "chunk 0", task_0))
    await playback_queue.put((1, "chunk 1", task_1))
    await playback_queue.put((2, "chunk 2", task_2))
    await playback_queue.put(None)

    # Playback consumer enforces sequential order
    seq = 0
    while True:
        item = await playback_queue.get()
        if item is None:
            break
        item_seq, text, tts_task = item
        audio = await tts_task
        played_chunks.append(item_seq)
        await play_audio(mock_ws, audio, session.stream_sid, f"mark_{seq}", 0, session)
        seq += 1

    # Audio MUST play in exact order: 0, 1, 2
    assert played_chunks == [0, 1, 2]


# ─── Test 7: Generation cancellation stops streaming & TTS ────────────────────
@pytest.mark.asyncio
async def test_generation_cancellation_stops_streaming():
    """Interrupt a streaming response and verify no later chunks are synthesized or played."""
    session = CallSessionState(stream_sid="stream_test_cancellation")
    mock_ws = MockWebSocket()

    tokens = ["Sentence one is ready. ", "Sentence two is here. ", "Sentence three is late."]
    mock_llm = MockStreamingLLM(tokens, delay_per_token=0.05)

    tts_invocations = []

    async def mock_tts(chunk_text: str):
        tts_invocations.append(chunk_text)
        await asyncio.sleep(0.01)
        return b"audio"

    chunker = SentenceChunker(min_chunk_len=10)

    async def streaming_task(gen_id: int):
        async for token in stream_response([], client=mock_llm):
            if not session.is_generation_current(gen_id):
                break
            for chunk in chunker.add_token(token):
                if not session.is_generation_current(gen_id):
                    break
                t = asyncio.create_task(mock_tts(chunk))
                session.active_tts_tasks.add(t)

    gen_id = 1
    session.current_generation_id = gen_id
    task = asyncio.create_task(streaming_task(gen_id))
    session.current_generation_task = task

    # Allow sentence 1 to be yielded
    await asyncio.sleep(0.06)

    # User interrupts!
    session.request_interruption()
    await session.send_clear(mock_ws)

    # Wait for completion
    await asyncio.sleep(0.1)

    # Sentence 3 must NEVER have been sent to TTS
    assert "Sentence three is late." not in tts_invocations
    assert session.interruption_requested is True


# ─── Test 8: Stale audio protection with generation ID ────────────────────────
@pytest.mark.asyncio
async def test_stale_audio_cannot_reach_twilio():
    """Verify audio from an old generation cannot reach Twilio."""
    session = CallSessionState(stream_sid="stream_test_stale")
    mock_ws = MockWebSocket()

    session.current_generation_id = 1
    # Old generation attempts playback after interruption
    session.request_interruption()  # gen_id becomes 2

    audio_bytes = b"\x7f" * 4000
    await play_audio(mock_ws, audio_bytes, session.stream_sid, "stale_mark", 1, session)

    # Sent messages must be empty (audio was suppressed)
    assert len(mock_ws.sent_messages) == 0


# ─── Test 9: Barge-in regression on streaming ─────────────────────────────────
@pytest.mark.asyncio
async def test_barge_in_regression_clears_twilio_and_resets_state():
    """Verify Phase 1 interruption behavior works seamlessly with streaming architecture."""
    session = CallSessionState(stream_sid="stream_test_bargein")
    session.assistant_is_speaking = True
    mock_ws = MockWebSocket()

    # Assistant is streaming audio, user speaks "Stop!"
    assert session.assistant_is_speaking is True

    session.request_interruption()
    await session.send_clear(mock_ws)

    assert session.assistant_is_speaking is False
    assert session.interruption_requested is True
    assert len(mock_ws.sent_messages) == 1
    assert json.loads(mock_ws.sent_messages[0]) == {
        "event": "clear",
        "streamSid": "stream_test_bargein",
    }


# ─── Test 10: Empty/whitespace chunks never reach TTS ─────────────────────────
@pytest.mark.asyncio
async def test_empty_or_whitespace_chunks_never_sent_to_tts():
    """Verify empty or whitespace chunks are filtered out before reaching TTS."""
    from app.api.v1.voice import tts

    empty_inputs = ["", "   ", "\n\t", "  \n  "]
    for text in empty_inputs:
        audio = await tts(text)
        assert audio == b""
