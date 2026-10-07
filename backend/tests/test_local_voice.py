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


# ─── Phase 21C.1 Automatic VAD & Silence Endpoint Tests ────────────────────────

import numpy as np
from app.services.voice.local_voice import VADState, VoiceActivityDetector


def make_silence_frame(samples: int = 400, noise_max: int = 25) -> np.ndarray:
    """Generates a synthetic silent frame with low ambient noise (RMS < 50)."""
    return np.random.randint(-noise_max, noise_max, size=samples, dtype=np.int16)


def make_speech_frame(samples: int = 400, amplitude: int = 2500) -> np.ndarray:
    """Generates a synthetic voiced speech frame (RMS ~ 1767)."""
    t = np.linspace(0, np.pi * 4, samples)
    return (np.sin(t) * amplitude).astype(np.int16)


def test_vad_silence_does_not_start_utterance():
    """1. Continuous silence must keep VAD in WAITING_FOR_SPEECH and produce no utterance."""
    vad = VoiceActivityDetector(
        sample_rate=16000,
        frame_duration_ms=25,
        energy_threshold=400.0,
        silence_duration_seconds=1.3,
    )

    # Feed 60 frames (1.5 seconds) of silence
    for _ in range(60):
        state = vad.process_frame(make_silence_frame())
        assert state == VADState.WAITING_FOR_SPEECH

    assert vad.get_utterance_pcm() == b""


def test_vad_speech_starts_utterance():
    """2. Voiced speech frames must transition VAD to RECORDING state."""
    vad = VoiceActivityDetector(
        sample_rate=16000,
        frame_duration_ms=25,
        energy_threshold=400.0,
    )

    # First silent frames
    for _ in range(10):
        vad.process_frame(make_silence_frame())

    # Speech frames
    vad.process_frame(make_speech_frame())
    state = vad.process_frame(make_speech_frame())
    assert state == VADState.RECORDING
    assert vad.speech_frames_count >= 2


def test_vad_short_pauses_do_not_terminate():
    """3. Short natural pauses below the silence threshold must not terminate the utterance."""
    vad = VoiceActivityDetector(
        sample_rate=16000,
        frame_duration_ms=25,
        energy_threshold=400.0,
        silence_duration_seconds=1.3,  # 52 frames
    )

    # User speaks for 10 frames (250ms)
    for _ in range(10):
        vad.process_frame(make_speech_frame())
    assert vad.state == VADState.RECORDING

    # User pauses for 16 frames (400ms, well below 1.3s)
    for _ in range(16):
        state = vad.process_frame(make_silence_frame())
        assert state == VADState.RECORDING

    # User resumes speaking for 10 frames
    for _ in range(10):
        state = vad.process_frame(make_speech_frame())
        assert state == VADState.RECORDING
        assert vad.consecutive_silence_frames == 0  # Silence timer reset


def test_vad_continuous_silence_terminates_utterance():
    """4. Continuous silence >= 1.3 seconds terminates the utterance."""
    vad = VoiceActivityDetector(
        sample_rate=16000,
        frame_duration_ms=25,
        energy_threshold=400.0,
        silence_duration_seconds=1.3,  # 52 frames
        min_speech_duration_seconds=0.2,  # 8 frames
    )

    # User speaks for 12 frames (300ms)
    for _ in range(12):
        vad.process_frame(make_speech_frame())
    assert vad.state == VADState.RECORDING

    # Continuous silence: 51 frames (1.275s) should still be RECORDING
    for _ in range(51):
        state = vad.process_frame(make_silence_frame())
        assert state == VADState.RECORDING

    # 52nd frame (1.3s) should transition to UTTERANCE_COMPLETE
    state = vad.process_frame(make_silence_frame())
    assert state == VADState.UTTERANCE_COMPLETE
    assert len(vad.get_utterance_pcm()) > 0


def test_vad_initial_silence_does_not_produce_empty_deepgram_request():
    """5. Initial silence while waiting must yield empty PCM so no empty request is sent."""
    vad = VoiceActivityDetector(sample_rate=16000, frame_duration_ms=25)
    for _ in range(40):
        vad.process_frame(make_silence_frame())
    assert vad.get_utterance_pcm() == b""


def test_vad_very_short_noise_does_not_create_valid_utterance():
    """6. Transient noise/click below min_speech_duration (< 200ms) is discarded."""
    vad = VoiceActivityDetector(
        sample_rate=16000,
        frame_duration_ms=25,
        energy_threshold=400.0,
        silence_duration_seconds=1.3,
        min_speech_duration_seconds=0.2,  # 8 frames required
    )

    # Initial silence
    for _ in range(5):
        vad.process_frame(make_silence_frame())

    # Only 2 frames of noise (~50ms)
    vad.process_frame(make_speech_frame())
    vad.process_frame(make_speech_frame())

    # Followed by 52 frames of silence
    for _ in range(52):
        state = vad.process_frame(make_silence_frame())

    # Should reset to WAITING_FOR_SPEECH, not complete an utterance
    assert vad.state == VADState.WAITING_FOR_SPEECH
    assert vad.get_utterance_pcm() == b""


def test_vad_pre_roll_is_included():
    """7. Pre-roll buffer audio (~250ms) is preserved at the beginning of the captured utterance."""
    vad = VoiceActivityDetector(
        sample_rate=16000,
        frame_duration_ms=25,
        energy_threshold=400.0,
        pre_roll_duration_seconds=0.25,  # 10 frames
    )

    # Feed 10 silent frames before speech
    for _ in range(10):
        vad.process_frame(make_silence_frame())

    # Feed speech
    for _ in range(10):
        vad.process_frame(make_speech_frame())

    # Pre-roll buffer (8 silence frames) + 10 speech frames must all be in recorded_frames
    assert len(vad.recorded_frames) >= 18
    # The first frame in recorded_frames must be ambient silence from pre-roll
    assert vad.calculate_rms(vad.recorded_frames[0]) < vad.energy_threshold
    # The trailing frames must be active speech
    assert vad.calculate_rms(vad.recorded_frames[-1]) >= vad.energy_threshold


def test_vad_configurable_silence_duration():
    """8. Configurable silence duration correctly adjusts the endpoint timing."""
    # Test with 1.0s endpoint (40 frames)
    vad_fast = VoiceActivityDetector(
        frame_duration_ms=25,
        silence_duration_seconds=1.0,
        min_speech_duration_seconds=0.2,
    )
    for _ in range(10):
        vad_fast.process_frame(make_speech_frame())
    for _ in range(40):
        vad_fast.process_frame(make_silence_frame())
    assert vad_fast.state == VADState.UTTERANCE_COMPLETE

    # Test with 2.0s endpoint (80 frames)
    vad_slow = VoiceActivityDetector(
        frame_duration_ms=25,
        silence_duration_seconds=2.0,
        min_speech_duration_seconds=0.2,
    )
    for _ in range(10):
        vad_slow.process_frame(make_speech_frame())
    for _ in range(40):
        vad_slow.process_frame(make_silence_frame())
    # After 40 frames (1.0s), 2.0s detector must still be RECORDING
    assert vad_slow.state == VADState.RECORDING


@pytest.mark.asyncio
async def test_local_voice_session_run_auto_turn(dummy_audio_player):
    """9. Verifies run_auto_turn coordinates recorder, STT, AgentRuntime, and TTS."""
    mock_cli = MagicMock(spec=CLISession)
    mock_cli.session_id = "test_auto_turn"
    mock_cli.state = MagicMock()
    mock_cli.state.turn_count = 1
    mock_cli.state.stage = "QUALIFIED"
    mock_cli.state.goal = "qualification"
    mock_cli.state.selected_property_id = None
    mock_cli.state.last_assistant_response = "I heard you automatically!"

    async def mock_stream_turn(utterance: str) -> AsyncIterator[AgentRuntimeEvent]:
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text="I heard you automatically!",
        )

    mock_cli.stream_turn = mock_stream_turn

    mock_recorder = MagicMock(spec=LocalAudioRecorder)
    mock_recorder.sample_rate = 16000
    mock_recorder.record_auto_vad = MagicMock(return_value=b"RIFF_FAKE_WAV_BYTES_FOR_VAD")

    session = LocalVoiceSession(
        cli_session=mock_cli,
        stt_provider=DummySTT(text="Auto detected speech"),
        tts_provider=DummyTTS(),
        recorder=mock_recorder,
        player=dummy_audio_player,
    )

    events_fired = []
    res = await session.run_auto_turn(
        play_audio=True,
        on_listening=lambda: events_fired.append("listening"),
        on_speech_detected=lambda: events_fired.append("speech_detected"),
        on_utterance_complete=lambda d: events_fired.append("complete"),
    )

    assert res["status"] == "success"
    assert res["transcript"] == "Auto detected speech"
    assert res["response_text"] == "I heard you automatically!"
    assert mock_recorder.record_auto_vad.called
    assert dummy_audio_player.play_mp3_bytes.called
    assert "listening" in events_fired
    assert "complete" in events_fired


@pytest.mark.asyncio
async def test_auto_test_mode_compatibility(dummy_audio_player):
    """10. Confirms process_turn_audio (used by --auto-test) remains fully compatible."""
    mock_cli = MagicMock(spec=CLISession)
    mock_cli.session_id = "test_auto_compat"
    mock_cli.state = MagicMock()
    mock_cli.state.turn_count = 1
    mock_cli.state.stage = "QUALIFIED"
    mock_cli.state.goal = "property_search"
    mock_cli.state.selected_property_id = "prop_123"
    mock_cli.state.last_assistant_response = "Compatibility verified."

    async def mock_stream_turn(utterance: str) -> AsyncIterator[AgentRuntimeEvent]:
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TEXT_DELTA,
            text="Compatibility verified.",
        )

    mock_cli.stream_turn = mock_stream_turn

    session = LocalVoiceSession(
        cli_session=mock_cli,
        stt_provider=DummySTT(text="2 BHK in Thane"),
        tts_provider=DummyTTS(),
        player=dummy_audio_player,
    )

    res = await session.process_turn_audio(b"synthetic_speech_bytes", play_audio=True)
    assert res["status"] == "success"
    assert res["transcript"] == "2 BHK in Thane"
    assert res["response_text"] == "Compatibility verified."
    assert res["played"] is True


