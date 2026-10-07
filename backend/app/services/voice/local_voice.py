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
from collections import deque
import ctypes
from enum import Enum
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


# ─── Voice Activity & Silence Detection (VAD) ──────────────────────────────────

class VADState(str, Enum):
    """Lifecycle states for local voice activity and utterance detection."""
    WAITING_FOR_SPEECH = "waiting_for_speech"
    RECORDING = "recording"
    UTTERANCE_COMPLETE = "utterance_complete"


class VoiceActivityDetector:
    """Lightweight energy/RMS-based voice activity and silence endpoint detector.

    Processes 16-bit linear PCM audio frames and manages the utterance lifecycle:
    - Pre-roll buffer preservation: rolling history prepended to avoid clipping first syllable.
    - Energy/RMS thresholding: distinguishes ambient silence from human speech.
    - Continuous silence endpointing: finishes recording after continuous silence >= threshold.
    - Short pause tolerance: preserves natural pauses within an utterance.
    - Noise gating: ignores transient spikes/clicks shorter than min_speech_duration.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_duration_ms: int = 25,
        energy_threshold: float = 400.0,
        silence_duration_seconds: float = 1.3,
        min_speech_duration_seconds: float = 0.2,
        pre_roll_duration_seconds: float = 0.25,
        max_record_seconds: float = 30.0,
    ):
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.frame_duration_seconds = frame_duration_ms / 1000.0
        self.frame_size = int(self.sample_rate * self.frame_duration_seconds)

        self.energy_threshold = energy_threshold
        self.silence_duration_seconds = silence_duration_seconds
        self.min_speech_duration_seconds = min_speech_duration_seconds
        self.pre_roll_duration_seconds = pre_roll_duration_seconds
        self.max_record_seconds = max_record_seconds

        # Frame thresholds
        self.max_silence_frames = max(1, int(self.silence_duration_seconds / self.frame_duration_seconds))
        self.min_speech_frames = max(1, int(self.min_speech_duration_seconds / self.frame_duration_seconds))
        self.pre_roll_frames = max(1, int(self.pre_roll_duration_seconds / self.frame_duration_seconds))
        self.max_record_frames = int(self.max_record_seconds / self.frame_duration_seconds)

        # Internal state
        self.state = VADState.WAITING_FOR_SPEECH
        self.pre_roll_buffer: deque = deque(maxlen=self.pre_roll_frames)
        self.recorded_frames: list[Any] = []

        self.consecutive_silence_frames = 0
        self.speech_frames_count = 0
        self.onset_speech_frames = 0
        self.total_frames_recorded = 0

    def reset(self) -> None:
        """Resets detector state for the next utterance."""
        self.state = VADState.WAITING_FOR_SPEECH
        self.pre_roll_buffer.clear()
        self.recorded_frames.clear()
        self.consecutive_silence_frames = 0
        self.speech_frames_count = 0
        self.onset_speech_frames = 0
        self.total_frames_recorded = 0

    @staticmethod
    def calculate_rms(samples: Any) -> float:
        """Calculates Root Mean Square (RMS) energy for 16-bit linear PCM samples."""
        import numpy as np

        if len(samples) == 0:
            return 0.0
        float_samples = samples.astype(np.float64)
        return float(np.sqrt(np.mean(float_samples ** 2)))

    def process_frame(self, frame: Any) -> VADState:
        """Processes a single audio frame of 16-bit PCM samples.

        Returns:
            Current VADState.
        """
        rms = self.calculate_rms(frame)
        is_speech = rms >= self.energy_threshold

        if self.state == VADState.WAITING_FOR_SPEECH:
            self.pre_roll_buffer.append(frame.copy())
            if is_speech:
                self.onset_speech_frames += 1
                # Require 2 consecutive speech frames (~50ms) to trigger speech onset
                if self.onset_speech_frames >= 2:
                    self.state = VADState.RECORDING
                    self.recorded_frames = list(self.pre_roll_buffer)
                    self.speech_frames_count = self.onset_speech_frames
                    self.consecutive_silence_frames = 0
                    self.total_frames_recorded = len(self.recorded_frames)
            else:
                self.onset_speech_frames = 0

        elif self.state == VADState.RECORDING:
            self.recorded_frames.append(frame.copy())
            self.total_frames_recorded += 1

            if is_speech:
                self.speech_frames_count += 1
                self.consecutive_silence_frames = 0
            else:
                self.consecutive_silence_frames += 1

            # Check continuous silence endpoint
            if self.consecutive_silence_frames >= self.max_silence_frames:
                # Ensure minimum speech duration was reached to filter transient clicks
                if self.speech_frames_count >= self.min_speech_frames:
                    self.state = VADState.UTTERANCE_COMPLETE
                else:
                    # Transient noise below minimum speech duration: discard and return to waiting
                    self.reset()

            # Max duration cutoff
            elif self.total_frames_recorded >= self.max_record_frames:
                if self.speech_frames_count >= self.min_speech_frames:
                    self.state = VADState.UTTERANCE_COMPLETE
                else:
                    self.reset()

        return self.state

    def get_utterance_pcm(self) -> bytes:
        """Returns concatenated 16-bit PCM bytes for the completed utterance."""
        import numpy as np

        if not self.recorded_frames:
            return b""
        combined = np.concatenate(self.recorded_frames, axis=0)
        return combined.astype(np.int16).tobytes()

    def get_utterance_duration_seconds(self) -> float:
        """Returns total recorded duration in seconds."""
        return len(self.recorded_frames) * self.frame_duration_seconds

    def get_speech_duration_seconds(self) -> float:
        """Returns active speech duration in seconds."""
        return self.speech_frames_count * self.frame_duration_seconds


# ─── Audio Recording (Microphone) ─────────────────────────────────────────────

class LocalAudioRecorder:
    """Captures 16kHz mono 16-bit linear PCM audio from the local microphone.
    Supports automatic energy/silence-based voice activity detection (VAD),
    push-to-talk, and ambient noise calibration.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        silence_duration_seconds: float = 1.3,
        energy_threshold: float = 400.0,
        min_speech_duration_seconds: float = 0.2,
        pre_roll_duration_seconds: float = 0.25,
        frame_duration_ms: int = 25,
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.sample_width = 2  # 16-bit PCM = 2 bytes per sample
        self.silence_duration_seconds = silence_duration_seconds
        self.energy_threshold = energy_threshold
        self.min_speech_duration_seconds = min_speech_duration_seconds
        self.pre_roll_duration_seconds = pre_roll_duration_seconds
        self.frame_duration_ms = frame_duration_ms

    def pcm_to_wav(self, pcm_bytes: bytes) -> bytes:
        """Encodes raw 16-bit linear PCM bytes into a standard WAV container."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sample_width)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm_bytes)
        return buf.getvalue()

    def calibrate_ambient(self, duration_seconds: float = 0.5) -> float:
        """Samples ambient microphone noise to calibrate an adaptive energy threshold.

        Returns:
            Calibrated energy threshold.
        """
        try:
            import sounddevice as sd
            import numpy as np
        except ImportError as e:
            raise RuntimeError("sounddevice and numpy are required for calibration.") from e

        num_frames = int(duration_seconds * self.sample_rate)
        try:
            recording = sd.rec(
                num_frames,
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
            )
            sd.wait()
            samples = recording.flatten()
            ambient_rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
            # Set threshold comfortably above ambient baseline noise floor
            self.energy_threshold = max(ambient_rms * 2.5, 300.0)
            logger.info(
                "Calibrated ambient RMS: %.1f -> Energy threshold: %.1f",
                ambient_rms,
                self.energy_threshold,
            )
            return self.energy_threshold
        except Exception as e:
            logger.warning("Ambient calibration failed, using default: %s", e)
            return self.energy_threshold

    def record_auto_vad(
        self,
        on_speech_detected: Optional[Callable[[], None]] = None,
        on_silence_progress: Optional[Callable[[float, float], None]] = None,
        stop_event: Optional[threading.Event] = None,
        timeout_seconds: Optional[float] = None,
    ) -> bytes:
        """Listens continuously on microphone and automatically captures utterance using VAD.

        - Discards ambient silence while waiting for speech.
        - Preserves pre-roll audio (~250ms) to ensure the opening syllable is intact.
        - Records while user speaks, ignoring short inter-word pauses.
        - Automatically completes utterance once user pauses for silence_duration_seconds (~1.3s).

        Returns:
            Standard WAV audio bytes (16kHz mono 16-bit).
        """
        import queue
        try:
            import sounddevice as sd
            import numpy as np
        except ImportError as e:
            raise RuntimeError(
                "sounddevice and numpy are required for microphone capture."
            ) from e

        detector = VoiceActivityDetector(
            sample_rate=self.sample_rate,
            frame_duration_ms=self.frame_duration_ms,
            energy_threshold=self.energy_threshold,
            silence_duration_seconds=self.silence_duration_seconds,
            min_speech_duration_seconds=self.min_speech_duration_seconds,
            pre_roll_duration_seconds=self.pre_roll_duration_seconds,
        )

        audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        is_stream_open = threading.Event()
        is_stream_open.set()

        def audio_callback(indata, frames, time_info, status):
            if status:
                logger.debug("SoundDevice status: %s", status)
            if is_stream_open.is_set():
                audio_queue.put(indata.copy())

        speech_detected_notified = False
        start_time = time.time()

        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="int16",
                blocksize=detector.frame_size,
                callback=audio_callback,
            ):
                while is_stream_open.is_set():
                    if stop_event and stop_event.is_set():
                        break
                    if timeout_seconds and (time.time() - start_time) > timeout_seconds:
                        break

                    try:
                        chunk = audio_queue.get(timeout=0.1)
                    except queue.Empty:
                        continue

                    flat_frame = chunk.flatten()
                    state = detector.process_frame(flat_frame)

                    if state == VADState.RECORDING and not speech_detected_notified:
                        speech_detected_notified = True
                        if on_speech_detected:
                            on_speech_detected()

                    if state == VADState.RECORDING and on_silence_progress and detector.consecutive_silence_frames > 0:
                        cur_silence_sec = detector.consecutive_silence_frames * detector.frame_duration_seconds
                        on_silence_progress(cur_silence_sec, self.silence_duration_seconds)

                    if state == VADState.UTTERANCE_COMPLETE:
                        break

        except Exception as e:
            logger.error("VAD microphone capture failed: %s", type(e).__name__)
            raise RuntimeError(f"VAD capture error: {e}") from e
        finally:
            is_stream_open.clear()

        pcm_bytes = detector.get_utterance_pcm()
        if not pcm_bytes:
            return b""
        return self.pcm_to_wav(pcm_bytes)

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

    async def run_auto_turn(
        self,
        play_audio: bool = True,
        on_listening: Optional[Callable[[], None]] = None,
        on_speech_detected: Optional[Callable[[], None]] = None,
        on_utterance_complete: Optional[Callable[[float], None]] = None,
        stop_event: Optional[threading.Event] = None,
        timeout_seconds: Optional[float] = None,
    ) -> dict[str, Any]:
        """Waits for user speech, automatically detects utterance end (~1.3s silence),
        and streams the turn through STT, AgentRuntime, TTS, and local speaker.
        No Enter key is required to start or finish speaking.
        """
        if on_listening:
            on_listening()
        else:
            print("\n [Listening... Speak naturally] ")

        def speech_cb():
            if on_speech_detected:
                on_speech_detected()
            else:
                print(" [🔴 Speech detected... Recording] ")

        audio_bytes = self.recorder.record_auto_vad(
            on_speech_detected=speech_cb,
            stop_event=stop_event,
            timeout_seconds=timeout_seconds,
        )

        if not audio_bytes:
            return {
                "status": "empty_audio",
                "transcript": "",
                "response_text": "",
            }

        duration_sec = len(audio_bytes) / (self.recorder.sample_rate * 2)
        if on_utterance_complete:
            on_utterance_complete(duration_sec)
        else:
            print(f" [✓ Utterance complete (~{duration_sec:.1f}s). Transcribing...] ")

        return await self.process_turn_audio(audio_bytes, play_audio=play_audio)

    async def record_and_process_turn(self, play_audio: bool = True) -> dict[str, Any]:
        """Convenience method: records from microphone using push-to-talk and processes turn."""
        print("\nPress ENTER and speak into your microphone...")
        input(" [Ready? Press ENTER to begin recording] ")
        audio_bytes = self.recorder.record_push_to_talk()
        print(" [Transcribing and thinking...] ")
        return await self.process_turn_audio(audio_bytes, play_audio=play_audio)

