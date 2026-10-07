"""Unit tests for Estate360 Local Real-Time Voice Agent Orchestration.
Phase 21C — Tests local audio recording, playback, and voice session orchestration with mocked provider boundaries.
Does NOT make paid external API calls.
"""
from typing import Any, AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch
import wave
import io
import pytest

from app.cli import CLISession
from app.services.agent_runtime.runtime import AgentRuntimeEvent, AgentRuntimeEventType
from app.services.voice.local_voice import (
    LocalAudioPlayer,
    LocalAudioRecorder,
    LocalVoiceSession,
)
from app.services.voice.stt import STTProvider, STTResult
from app.services.voice.tts import TTSProvider, TTSResult


class DummySTT(STTProvider):
    def __init__(self, text: str = "Test transcript", confidence: float = 0.95):
        self.text = text
        self.confidence = confidence

    async def transcribe(self, audio_data: bytes, **kwargs: Any) -> STTResult:
        return STTResult(
            text=self.text,
            confidence=self.confidence,
            duration_seconds=1.5,
            model="nova-2",
            provider="dummy",
        )


class DummyTTS(TTSProvider):
    def __init__(self, audio_bytes: bytes = b"\xff\xfb\x90\x44DUMMY_MP3_PAYLOAD"):
        self.audio_bytes = audio_bytes

    async def synthesize(self, text: str, **kwargs: Any) -> TTSResult:
        return TTSResult(
            audio_bytes=self.audio_bytes,
            content_type="audio/mpeg",
            format="mp3",
            size_bytes=len(self.audio_bytes),
            provider="dummy",
            model="eleven_turbo_v2_5",
        )


@pytest.fixture
def dummy_audio_recorder():
    recorder = LocalAudioRecorder(sample_rate=16000, channels=1)
    return recorder


@pytest.fixture
def dummy_audio_player():
    player = LocalAudioPlayer()
    player.play_mp3_bytes = MagicMock(return_value=True)
    return player


@pytest.mark.asyncio
async def test_audio_recorder_pcm_to_wav(dummy_audio_recorder):
    """Verifies that pcm_to_wav encodes raw PCM into a valid WAV header."""
    raw_pcm = b"\x00\x00" * 1600  # 0.1s of silence
    wav_bytes = dummy_audio_recorder.pcm_to_wav(raw_pcm)

    assert wav_bytes.startswith(b"RIFF")
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 16000
        assert wf.getnframes() == 1600


@pytest.mark.asyncio
async def test_audio_player_empty_bytes():
    """Empty audio bytes should return False without errors."""
    player = LocalAudioPlayer()
    assert player.play_mp3_bytes(b"") is False


@pytest.mark.asyncio
async def test_audio_player_cleanup():
    """Verifies temporary MP3 file is removed after playback."""
    player = LocalAudioPlayer()
    with patch.object(player, "_play_windows_mci", return_value=True) as mock_mci:
        with patch("os.remove") as mock_remove:
            success = player.play_mp3_bytes(b"dummy audio")
            assert success is True
            assert mock_mci.called
            assert mock_remove.called


@pytest.mark.asyncio
async def test_local_voice_session_deliver_disclosure(dummy_audio_player):
    """Verifies mandatory disclosure delivery and playback."""
    mock_cli = MagicMock(spec=CLISession)
    mock_cli.deliver_disclosure.return_value = "Estate360 AI disclosure"
    mock_cli.session_id = "test_cli_123"

    stt = DummySTT()
    tts = DummyTTS()

    session = LocalVoiceSession(
        cli_session=mock_cli,
        stt_provider=stt,
        tts_provider=tts,
        player=dummy_audio_player,
    )

    res = await session.deliver_disclosure(play_audio=True)
    assert res["text"] == "Estate360 AI disclosure"
    assert res["audio_bytes_len"] > 0
    assert dummy_audio_player.play_mp3_bytes.called


@pytest.mark.asyncio
async def test_local_voice_session_empty_audio(dummy_audio_player):
    """Verifies handling of empty audio input."""
    session = LocalVoiceSession(
        stt_provider=DummySTT(),
        tts_provider=DummyTTS(),
        player=dummy_audio_player,
    )
    res = await session.process_turn_audio(b"")
    assert res["status"] == "empty_audio"
    assert res["transcript"] == ""


@pytest.mark.asyncio
async def test_local_voice_session_empty_transcript(dummy_audio_player):
    """Verifies handling when STT returns empty text."""
    stt = DummySTT(text="")
    session = LocalVoiceSession(
        stt_provider=stt,
        tts_provider=DummyTTS(),
        player=dummy_audio_player,
    )
    res = await session.process_turn_audio(b"dummy audio")
    assert res["status"] == "empty_transcript"
    assert res["transcript"] == ""


@pytest.mark.asyncio
async def test_local_voice_session_full_turn_orchestration(dummy_audio_player):
    """Verifies complete turn pipeline: STT -> AgentRuntime -> TTS -> Speaker."""
    mock_cli = MagicMock(spec=CLISession)
    mock_cli.session_id = "test_session_456"
    mock_cli.state = MagicMock()
    mock_cli.state.turn_count = 1
    mock_cli.state.stage = "QUALIFIED"
    mock_cli.state.goal = "property_search"
    mock_cli.state.selected_property_id = "prop_789"
    mock_cli.state.last_assistant_response = "I found 3 properties in Thane."

    async def mock_stream_turn(utterance: str) -> AsyncIterator[AgentRuntimeEvent]:
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text="I found 3 properties in Thane.",
        )
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.FINAL,
            payload={"selected_property_id": "prop_789"},
        )

    mock_cli.stream_turn = mock_stream_turn

    stt = DummySTT(text="Looking for 2 BHK in Thane", confidence=0.98)
    tts = DummyTTS(audio_bytes=b"MP3_SYNTHESIZED_AUDIO")

    session = LocalVoiceSession(
        cli_session=mock_cli,
        stt_provider=stt,
        tts_provider=tts,
        player=dummy_audio_player,
    )

    res = await session.process_turn_audio(b"dummy_wav_bytes", play_audio=True)

    assert res["status"] == "success"
    assert res["transcript"] == "Looking for 2 BHK in Thane"
    assert res["response_text"] == "I found 3 properties in Thane."
    assert res["confidence"] == 0.98
    assert res["tts_size_bytes"] == len(b"MP3_SYNTHESIZED_AUDIO")
    assert res["played"] is True
    assert res["turn_count"] == 1
    assert dummy_audio_player.play_mp3_bytes.called


@pytest.mark.asyncio
async def test_local_voice_session_multi_turn_state(dummy_audio_player):
    """Verifies conversation state persists across multiple voice turns."""
    mock_cli = MagicMock(spec=CLISession)
    mock_cli.session_id = "test_multi_turn"
    state_mock = MagicMock()
    state_mock.turn_count = 0
    state_mock.stage = "QUALIFICATION"
    state_mock.goal = "qualification"
    state_mock.selected_property_id = None
    mock_cli.state = state_mock

    turn_counter = [0]

    async def mock_stream_turn(utterance: str) -> AsyncIterator[AgentRuntimeEvent]:
        turn_counter[0] += 1
        state_mock.turn_count = turn_counter[0]
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text=f"Response for turn {turn_counter[0]}",
        )

    mock_cli.stream_turn = mock_stream_turn

    session = LocalVoiceSession(
        cli_session=mock_cli,
        stt_provider=DummySTT(text="Turn query"),
        tts_provider=DummyTTS(),
        player=dummy_audio_player,
    )

    turn1 = await session.process_turn_audio(b"audio_1")
    assert turn1["turn_count"] == 1

    turn2 = await session.process_turn_audio(b"audio_2")
    assert turn2["turn_count"] == 2
    assert session.cli_session.state.turn_count == 2


@pytest.mark.asyncio
async def test_local_voice_session_stt_error(dummy_audio_player):
    """Verifies that STT exceptions are propagated cleanly without secret exposure."""
    from app.services.voice.stt import STTNetworkError

    mock_stt = MagicMock(spec=STTProvider)
    mock_stt.transcribe = AsyncMock(side_effect=STTNetworkError("Network connection failed"))

    session = LocalVoiceSession(
        stt_provider=mock_stt,
        tts_provider=DummyTTS(),
        player=dummy_audio_player,
    )

    with pytest.raises(STTNetworkError) as exc_info:
        await session.process_turn_audio(b"audio_payload")
    assert "Network connection failed" in str(exc_info.value)


@pytest.mark.asyncio
async def test_local_voice_session_tts_error(dummy_audio_player):
    """Verifies that TTS exceptions are propagated cleanly without secret exposure."""
    from app.services.voice.tts import TTSNetworkError

    mock_cli = MagicMock(spec=CLISession)
    mock_cli.session_id = "test_tts_err"
    mock_cli.state = MagicMock()
    mock_cli.state.turn_count = 1
    mock_cli.state.stage = "QUALIFIED"
    mock_cli.state.goal = "qualification"
    mock_cli.state.selected_property_id = None
    mock_cli.state.last_assistant_response = "Here is some text"

    async def mock_stream_turn(utterance: str) -> AsyncIterator[AgentRuntimeEvent]:
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text="Here is some text",
        )

    mock_cli.stream_turn = mock_stream_turn

    mock_tts = MagicMock(spec=TTSProvider)
    mock_tts.synthesize = AsyncMock(side_effect=TTSNetworkError("TTS connection timed out"))

    session = LocalVoiceSession(
        cli_session=mock_cli,
        stt_provider=DummySTT(text="Hello"),
        tts_provider=mock_tts,
        player=dummy_audio_player,
    )

    with pytest.raises(TTSNetworkError) as exc_info:
        await session.process_turn_audio(b"audio_payload")
    assert "TTS connection timed out" in str(exc_info.value)

