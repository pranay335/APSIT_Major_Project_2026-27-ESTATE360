"""Local Voice Session for Real-Time Microphone-to-Speaker Agent Loop.
Phase 21C — Local real-time voice loop on development workstation.

Architecture:
  MICROPHONE (16kHz mono linear16 PCM)
      ↓
  Deepgram STT (nova-2)
      ↓
  Estate360 AgentRuntime / AgentOrchestrator
      ↓
  Groq IntelligenceProvider (qwen/qwen3.8-27b)
      ↓
  Response Text (with MongoDB Property Search)
      ↓
  ElevenLabs TTS (eleven_turbo_v2_5)
      ↓
  SPEAKER (Windows MCI / Sound Device Playback)

Security:
  NEVER logs, prints, or exposes API keys or authorization secrets.
"""
import asyncio
import ctypes
import io
import logging
import os
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Optional
import wave

from app.cli import CLISession
from app.core.config import settings
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.voice.stt import DeepgramSTTProvider, STTProvider, STTResult
from app.services.voice.tts import ElevenLabsTTSProvider, TTSProvider, TTSResult

logger = logging.getLogger(__name__)


# ─── Audio Recording (Microphone) ─────────────────────────────────────────────

class LocalAudioRecorder:
    """Captures 16kHz mono 16-bit linear PCM audio from the local microphone."""

    def __init__(self, sample_rate: int = 16000, channels: int = 1):
        self.sample_rate = sample_rate
        self.channels = channels
        self.sample_width = 2  # 16-bit PCM = 2 bytes per sample

    def pcm_to_wav(self, pcm_bytes: bytes) -> bytes:
        """Encodes raw 16-bit linear PCM bytes into a standard WAV container."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sample_width)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm_bytes)
        return buf.getvalue()

    def record_fixed_duration(self, duration_seconds: float = 3.0) -> bytes:
        """Records from default microphone for a fixed duration.

        Returns:
            Standard WAV audio bytes (16kHz mono 16-bit).
        """
        try:
            import sounddevice as sd
            import numpy as np
        except ImportError as e:
            raise RuntimeError(
                "sounddevice and numpy are required for microphone capture. "
                "Install with: pip install sounddevice numpy"
            ) from e

        num_frames = int(duration_seconds * self.sample_rate)
        try:
            recording = sd.rec(
                num_frames,
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
            )
            sd.wait()
            pcm_bytes = recording.tobytes()
            return self.pcm_to_wav(pcm_bytes)
        except Exception as e:
            logger.error("Microphone recording failed: %s", type(e).__name__)
            raise RuntimeError(f"Microphone capture error: {e}") from e

    def record_push_to_talk(self, stop_event: Optional[threading.Event] = None) -> bytes:
        """Records from default microphone until stop_event is set or ENTER is pressed.

        Returns:
            Standard WAV audio bytes (16kHz mono 16-bit).
        """
        try:
            import sounddevice as sd
            import numpy as np
        except ImportError as e:
            raise RuntimeError(
                "sounddevice and numpy are required for microphone capture."
            ) from e

        chunks: list[np.ndarray] = []
        is_recording = threading.Event()
        is_recording.set()

        def audio_callback(indata, frames, time_info, status):
            if status:
                logger.debug("SoundDevice status: %s", status)
            if is_recording.is_set():
                chunks.append(indata.copy())

        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
                callback=audio_callback,
            ):
                if stop_event is not None:
                    # External event-controlled recording
                    stop_event.wait()
                else:
                    # Console prompt: wait for user to press ENTER
                    input(" [🔴 Recording... Press ENTER to stop] ")
        except Exception as e:
            logger.error("Microphone recording failed: %s", type(e).__name__)
            raise RuntimeError(f"Microphone capture error: {e}") from e
        finally:
            is_recording.clear()

        if not chunks:
            return b""

        recording_array = np.concatenate(chunks, axis=0)
        pcm_bytes = recording_array.tobytes()
        return self.pcm_to_wav(pcm_bytes)


# ─── Audio Playback (Speaker) ─────────────────────────────────────────────────

class LocalAudioPlayer:
    """Plays audio through the local speaker.

    Uses Windows MCI (winmm.dll) for native MP3 playback with zero external dependencies.
    """

    def __init__(self):
        self.is_windows = sys.platform == "win32"

    def play_mp3_bytes(self, audio_bytes: bytes) -> bool:
        """Plays MP3 audio bytes through the local default speaker.

        Returns:
            True if playback succeeded, False otherwise.
        """
        if not audio_bytes:
            return False

        # Create a temporary MP3 file for playback
        fd, temp_path = tempfile.mkstemp(suffix=".mp3", prefix="estate360_tts_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(audio_bytes)

            if self.is_windows:
                return self._play_windows_mci(temp_path)
            else:
                return self._play_cross_platform(temp_path)
        finally:
            # Clean up temporary file immediately after playback completes
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception as e:
                logger.debug("Failed to remove temporary playback file: %s", e)

    def _play_windows_mci(self, file_path: str) -> bool:
        """Native Windows MP3 playback via winmm.dll mciSendStringW."""
        try:
            mci = ctypes.windll.winmm.mciSendStringW
            alias = f"estate360_{int(time.time() * 1000)}"
            abs_path = os.path.abspath(file_path)

            mci(f"close {alias}", None, 0, 0)
            res_open = mci(f'open "{abs_path}" type mpegvideo alias {alias}', None, 0, 0)
            if res_open != 0:
                logger.warning("Windows MCI open returned error code %d", res_open)
                return False

            res_play = mci(f"play {alias} wait", None, 0, 0)
            mci(f"close {alias}", None, 0, 0)
            return res_play == 0
        except Exception as e:
            logger.warning("Windows MCI playback error: %s", e)
            return False

    def _play_cross_platform(self, file_path: str) -> bool:
        """Fallback player for non-Windows platforms."""
        logger.info("Non-Windows playback simulated for %s", file_path)
        return True


# ─── Local Voice Session ──────────────────────────────────────────────────────

class LocalVoiceSession:
    """Coordinates the full local voice loop:
    Microphone → STT (Deepgram) → AgentRuntime/Groq → TTS (ElevenLabs) → Speaker.
    """

    def __init__(
        self,
        cli_session: Optional[CLISession] = None,
        stt_provider: Optional[STTProvider] = None,
        tts_provider: Optional[TTSProvider] = None,
        recorder: Optional[LocalAudioRecorder] = None,
        player: Optional[LocalAudioPlayer] = None,
    ):
        self.cli_session = cli_session or CLISession()
        self.stt_provider = stt_provider or DeepgramSTTProvider()
        self.tts_provider = tts_provider or ElevenLabsTTSProvider()
        self.recorder = recorder or LocalAudioRecorder()
        self.player = player or LocalAudioPlayer()

    @property
    def session_id(self) -> str:
        return self.cli_session.session_id

    @property
    def state(self):
        return self.cli_session.state

    async def deliver_disclosure(self, play_audio: bool = True) -> dict[str, Any]:
        """Delivers the mandatory AI disclosure statement and plays audio."""
        disclosure_text = self.cli_session.deliver_disclosure()
        audio_bytes = b""
        if play_audio:
            try:
                tts_result = await self.tts_provider.synthesize(disclosure_text)
                audio_bytes = tts_result.audio_bytes
                self.player.play_mp3_bytes(audio_bytes)
            except Exception as e:
                logger.warning("Disclosure TTS playback failed: %s", e)

        return {
            "text": disclosure_text,
            "audio_bytes_len": len(audio_bytes),
        }

    async def process_turn_audio(
        self,
        audio_bytes: bytes,
        play_audio: bool = True,
    ) -> dict[str, Any]:
        """Executes a single turn given captured audio bytes.

        1. Transcribes audio via STTProvider (Deepgram).
        2. Feeds transcript into AgentRuntime via CLISession.stream_turn.
        3. Synthesizes assistant response via TTSProvider (ElevenLabs).
        4. Plays response audio through local speaker.

        Returns:
            Dictionary containing transcript, response_text, state, and metrics.
        """
        if not audio_bytes:
            return {
                "status": "empty_audio",
                "transcript": "",
                "response_text": "",
            }

        # 1. Transcribe audio via STT
        try:
            stt_result: STTResult = await self.stt_provider.transcribe(audio_bytes)
        except Exception as e:
            logger.error("STT transcription failed: %s", type(e).__name__)
            raise

        transcript = (stt_result.text or "").strip()
        if not transcript:
            return {
                "status": "empty_transcript",
                "transcript": "",
                "response_text": "",
                "confidence": stt_result.confidence or 0.0,
            }

        # 2. Execute turn in AgentRuntime through existing CLISession
        reply_parts: list[str] = []
        async for event in self.cli_session.stream_turn(transcript):
            if event.event_type == AgentRuntimeEventType.TEXT_DELTA and event.text:
                reply_parts.append(event.text)

        response_text = "".join(reply_parts).strip()
        if not response_text:
            response_text = self.cli_session.state.last_assistant_response or ""

        # 3. Synthesize assistant response via TTS
        tts_audio = b""
        tts_size = 0
        if response_text:
            try:
                tts_result: TTSResult = await self.tts_provider.synthesize(response_text)
                tts_audio = tts_result.audio_bytes
                tts_size = tts_result.size_bytes
            except Exception as e:
                logger.error("TTS synthesis failed: %s", type(e).__name__)
                raise

        # 4. Play audio through local speaker
        played = False
        if play_audio and tts_audio:
            played = self.player.play_mp3_bytes(tts_audio)

        return {
            "status": "success",
            "transcript": transcript,
            "response_text": response_text,
            "confidence": stt_result.confidence,
            "tts_size_bytes": tts_size,
            "played": played,
            "turn_count": self.cli_session.state.turn_count,
            "stage": str(self.cli_session.state.stage),
            "goal": self.cli_session.state.goal,
            "selected_property_id": self.cli_session.state.selected_property_id,
        }

    async def record_and_process_turn(self, play_audio: bool = True) -> dict[str, Any]:
        """Convenience method: records from microphone using push-to-talk and processes turn."""
        print("\nPress ENTER and speak into your microphone...")
        input(" [Ready? Press ENTER to begin recording] ")
        audio_bytes = self.recorder.record_push_to_talk()
        print(" [Transcribing and thinking...] ")
        return await self.process_turn_audio(audio_bytes, play_audio=play_audio)
