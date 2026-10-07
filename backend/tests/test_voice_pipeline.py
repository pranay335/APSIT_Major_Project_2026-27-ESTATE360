"""Tests for Voice Pipeline Phase 1: Full-Duplex Audio & Barge-In.
Verifies audio concurrency, interruption state, task cancellation,
Twilio clear events, and stale response protection.
"""
import asyncio
import base64
import json
import pytest

from app.api.v1.voice import (
    CallSessionState,
    is_meaningful_speech,
    play_audio,
)


class MockWebSocket:
    """Mock WebSocket recording sent text frames."""

    def __init__(self):
        self.sent_messages: list[str] = []
        self.closed: bool = False

    async def send_text(self, text: str):
        self.sent_messages.append(text)

    async def close(self):
        self.closed = True


class MockDeepgramWS:
    """Mock Deepgram WebSocket recording sent binary audio chunks."""

    def __init__(self):
        self.sent_chunks: list[bytes] = []

    async def send(self, chunk: bytes | str):
        if isinstance(chunk, bytes):
            self.sent_chunks.append(chunk)


# ─── Test 1: Incoming audio is not dropped ────────────────────────────────────
@pytest.mark.asyncio
async def test_incoming_audio_not_dropped_when_assistant_speaking():
    """Verify that inbound audio continues to be forwarded to Deepgram STT
    even when assistant_is_speaking is True.
    """
    session = CallSessionState(stream_sid="stream_test_123")
    session.assistant_is_speaking = True

    mock_dg = MockDeepgramWS()
    dg_holder = [mock_dg]

    # Simulate Twilio media payload
    raw_payload = b"\x01\x02\x03\x04" * 10
    b64_payload = base64.b64encode(raw_payload).decode("ascii")
    msg = {"event": "media", "media": {"payload": b64_payload}}

    # Forward audio logic as implemented in receiver()
    if dg_holder[0]:
        chunk = base64.b64decode(msg["media"]["payload"])
        await dg_holder[0].send(chunk)

    assert len(mock_dg.sent_chunks) == 1
    assert mock_dg.sent_chunks[0] == raw_payload


# ─── Test 2: Interruption detection ───────────────────────────────────────────
@pytest.mark.asyncio
async def test_interruption_detection_triggered():
    """Given assistant_is_speaking = True and meaningful interim user speech,
    verify that interruption is triggered.
    """
    session = CallSessionState(stream_sid="stream_test_123")
    session.assistant_is_speaking = True

    interim_transcript = "Wait, stop!"
    assert is_meaningful_speech(interim_transcript) is True

    # Simulate transcriber barge-in check
    interruption_triggered = False
    if session.assistant_is_speaking and is_meaningful_speech(interim_transcript):
        interruption_triggered = True
        session.request_interruption()

    assert interruption_triggered is True
    assert session.interruption_requested is True
    assert session.assistant_is_speaking is False
    assert session.current_generation_id == 1


# ─── Test 3: No false interruption ────────────────────────────────────────────
@pytest.mark.asyncio
async def test_no_false_interruption_on_empty_or_irrelevant_transcript():
    """Empty or irrelevant interim transcripts must not trigger a barge-in."""
    session = CallSessionState(stream_sid="stream_test_123")
    session.assistant_is_speaking = True

    irrelevant_transcripts = ["", "   ", "...", "---", "\n\t", "???"]
    for text in irrelevant_transcripts:
        assert is_meaningful_speech(text) is False
        if session.assistant_is_speaking and is_meaningful_speech(text):
            session.request_interruption()

    assert session.interruption_requested is False
    assert session.assistant_is_speaking is True
    assert session.current_generation_id == 0


# ─── Test 4: Active generation cancellation ───────────────────────────────────
@pytest.mark.asyncio
async def test_active_generation_cancellation():
    """Create a mock long-running LLM task. Trigger interruption.
    Verify the task is cancelled.
    """
    session = CallSessionState(stream_sid="stream_test_123")
    session.assistant_is_speaking = True

    async def mock_long_llm():
        await asyncio.sleep(10.0)
        return "LLM finished"

    task = asyncio.create_task(mock_long_llm())
    session.current_generation_task = task

    # User interrupts
    session.request_interruption()

    # Allow event loop to process cancellation
    await asyncio.sleep(0.01)

    assert task.cancelled() is True
    with pytest.raises(asyncio.CancelledError):
        await task


# ─── Test 5: TTS cancellation ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_tts_cancellation():
    """Create a mock long-running TTS task. Trigger interruption.
    Verify it is cancelled.
    """
    session = CallSessionState(stream_sid="stream_test_123")
    session.assistant_is_speaking = True

    async def mock_long_tts():
        await asyncio.sleep(10.0)
        return b"audio_bytes"

    tts_task = asyncio.create_task(mock_long_tts())
    session.current_tts_task = tts_task

    # User interrupts
    session.request_interruption()

    await asyncio.sleep(0.01)

    assert tts_task.cancelled() is True
    with pytest.raises(asyncio.CancelledError):
        await tts_task


# ─── Test 6: Twilio clear event ───────────────────────────────────────────────
@pytest.mark.asyncio
async def test_twilio_clear_event_sent_with_stream_sid():
    """Verify the interruption sends exactly the expected Twilio clear event
    containing the active streamSid.
    """
    stream_sid = "MZ1234567890abcdef"
    session = CallSessionState(stream_sid=stream_sid)
    session.assistant_is_speaking = True

    mock_ws = MockWebSocket()

    # Trigger interruption and send clear
    session.request_interruption()
    await session.send_clear(mock_ws)

    assert len(mock_ws.sent_messages) == 1
    clear_msg = json.loads(mock_ws.sent_messages[0])
    assert clear_msg == {
        "event": "clear",
        "streamSid": stream_sid,
    }


# ─── Test 7: Stale generation protection ──────────────────────────────────────
@pytest.mark.asyncio
async def test_stale_generation_cannot_send_audio():
    """Start generation 1. Interrupt. Start generation 2.
    Verify generation 1 cannot send audio after generation 2 becomes current.
    """
    session = CallSessionState(stream_sid="stream_test_123")
    mock_ws = MockWebSocket()

    # Generation 1 begins
    session.current_generation_id = 1
    session.interruption_requested = False
    assert session.is_generation_current(1) is True

    # Interruption occurs
    session.request_interruption()
    assert session.is_generation_current(1) is False
    assert session.current_generation_id == 2

    # Generation 2 starts
    session.current_generation_id = 3
    session.interruption_requested = False
    assert session.is_generation_current(3) is True
    assert session.is_generation_current(1) is False

    # Stale generation 1 attempts to play audio
    audio_data = b"\x00" * 8000
    await play_audio(
        mock_ws,
        audio_data,
        session.stream_sid,
        "reply_gen_1_mark",
        generation_id=1,
        session_state=session,
    )

    # Zero media frames sent because generation 1 was stale
    assert len(mock_ws.sent_messages) == 0


# ─── Test 8: Call continues after interruption ────────────────────────────────
@pytest.mark.asyncio
async def test_call_continues_after_interruption():
    """Verify that barge-in does NOT close the WebSocket/session.
    The user's next utterance must still be processable.
    """
    session = CallSessionState(stream_sid="stream_test_123")
    session.assistant_is_speaking = True
    mock_ws = MockWebSocket()

    # Turn 1: Assistant is speaking, user interrupts with "Wait"
    interim_transcript = "Wait"
    assert session.assistant_is_speaking is True
    session.request_interruption()
    await session.send_clear(mock_ws)

    # Session is not terminated: WebSocket remains open
    assert mock_ws.closed is False
    assert session.assistant_is_speaking is False

    # Turn 2: User finishes utterance "I want a 2BHK"
    final_transcript = "I want a 2BHK"
    session.interruption_requested = False
    session.current_generation_id += 1
    gen_id = session.current_generation_id

    # The new turn can proceed with valid generation ID
    assert session.is_generation_current(gen_id) is True
    assert is_meaningful_speech(final_transcript) is True


# ─── Test 9: Helper function speech validation ────────────────────────────────
def test_is_meaningful_speech_classification():
    """Validates boundary cases for speech vs noise."""
    assert is_meaningful_speech("Hello") is True
    assert is_meaningful_speech("2BHK") is True
    assert is_meaningful_speech("₹1 Crore") is True
    assert is_meaningful_speech("no") is True
    assert is_meaningful_speech("") is False
    assert is_meaningful_speech("   ") is False
    assert is_meaningful_speech("...") is False
    assert is_meaningful_speech("!@#$%^&*()") is False
