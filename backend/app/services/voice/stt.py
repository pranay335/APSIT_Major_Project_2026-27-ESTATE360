"""Speech-to-Text (STT) Provider Abstraction and Implementations.
Phase 21B — Standalone, provider-oriented STT service independent of Twilio.
"""
from abc import ABC, abstractmethod
import io
import logging
from typing import Any
import wave

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings

logger = logging.getLogger(__name__)


# ─── Exceptions ───────────────────────────────────────────────────────────────

class STTError(Exception):
    """Base exception for all speech-to-text failures."""
    pass


class STTAuthenticationError(STTError):
    """Raised when authentication with the STT provider fails."""
    pass


class STTTimeoutError(STTError):
    """Raised when the STT request times out."""
    pass


class STTNetworkError(STTError):
    """Raised when network connection to the STT provider fails."""
    pass


# ─── Data Models ─────────────────────────────────────────────────────────────

class STTResult(BaseModel):
    """Clean, standardized transcription result."""
    text: str = Field(description="Transcribed text output")
    confidence: float | None = Field(default=None, description="Confidence score between 0.0 and 1.0")
    duration_seconds: float | None = Field(default=None, description="Audio duration in seconds")
    words: list[dict[str, Any]] | None = Field(default=None, description="Word-level timestamps if available")
    model: str | None = Field(default=None, description="Model used for transcription")
    provider: str = Field(default="deepgram", description="STT provider name")


# ─── Abstract Interface ───────────────────────────────────────────────────────

class STTProvider(ABC):
    """Abstract interface for speech-to-text providers."""

    @abstractmethod
    async def transcribe(self, audio_data: bytes, **kwargs: Any) -> STTResult:
        """Transcribe audio bytes to text.

        Args:
            audio_data: Raw audio bytes (WAV, PCM linear16, MP3, etc.).
            **kwargs: Optional provider-specific overrides.

        Returns:
            STTResult containing transcribed text and metadata.
        """
        pass


# ─── Deepgram Implementation ──────────────────────────────────────────────────

class DeepgramSTTProvider(STTProvider):
    """Deepgram Speech-to-Text provider using the REST API.
    Supports audio files (WAV, MP3, FLAC) and raw linear16 PCM bytes.
    Independent of Twilio telephony streams.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = "https://api.deepgram.com",
        timeout_seconds: float = 15.0,
    ):
        self._api_key = api_key or settings.estate360_deepgram_api_key
        self._model = model or settings.estate360_deepgram_model or "nova-2"
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

        if not self._api_key:
            raise ValueError(
                "Deepgram API key is not configured. Set ESTATE360_DEEPGRAM_API_KEY in environment."
            )

    @property
    def model(self) -> str:
        return self._model

    async def transcribe(
        self,
        audio_data: bytes,
        *,
        model: str | None = None,
        smart_format: bool = True,
        sample_rate: int = 16000,
        channels: int = 1,
        language: str = "en",
        **kwargs: Any,
    ) -> STTResult:
        """Transcribes audio data using Deepgram's REST API.

        Detects container format:
        - If WAV header (starts with b'RIFF'), sends as audio/wav.
        - If MP3 header (starts with b'ID3' or b'\\xff\\xfb'), sends as audio/mpeg.
        - Otherwise defaults to raw audio (audio/raw, linear16, sample_rate, channels).
        """
        if not audio_data:
            return STTResult(
                text="",
                confidence=0.0,
                duration_seconds=0.0,
                model=model or self._model,
                provider="deepgram",
            )

        selected_model = model or self._model

        # Query parameters
        params: dict[str, str] = {
            "model": selected_model,
            "smart_format": "true" if smart_format else "false",
            "language": language,
        }

        # Content-Type and encoding detection
        if audio_data.startswith(b"RIFF") and len(audio_data) >= 12 and audio_data[8:12] == b"WAVE":
            content_type = "audio/wav"
        elif audio_data.startswith(b"ID3") or (len(audio_data) >= 2 and audio_data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
            content_type = "audio/mpeg"
        else:
            # Raw linear16 PCM
            content_type = "audio/raw"
            params["encoding"] = "linear16"
            params["sample_rate"] = str(sample_rate)
            params["channels"] = str(channels)

        url = f"{self._base_url}/v1/listen"
        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": content_type,
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                resp = await client.post(url, params=params, headers=headers, content=audio_data)

            if resp.status_code == 200:
                data = resp.json()
                return self._parse_deepgram_response(data, selected_model)

            elif resp.status_code in (401, 403):
                logger.error("Deepgram authentication failed with status %d", resp.status_code)
                raise STTAuthenticationError(
                    f"Deepgram authentication failed (HTTP {resp.status_code}). Verify ESTATE360_DEEPGRAM_API_KEY."
                )
            else:
                sanitized_body = resp.text[:200]
                logger.error("Deepgram API error status=%d body=%s", resp.status_code, sanitized_body)
                raise STTError(
                    f"Deepgram STT API returned status {resp.status_code}: {sanitized_body}"
                )

        except httpx.TimeoutException as e:
            logger.error("Deepgram STT request timed out: %s", type(e).__name__)
            raise STTTimeoutError(f"Deepgram STT request timed out after {self._timeout_seconds}s") from e

        except (httpx.ConnectError, httpx.NetworkError) as e:
            logger.error("Deepgram STT network connection error: %s", type(e).__name__)
            raise STTNetworkError("Deepgram STT network connection failure") from e

        except STTError:
            raise

        except Exception as e:
            logger.error("Unexpected Deepgram STT failure: %s", type(e).__name__, exc_info=True)
            raise STTError(f"Unexpected Deepgram STT error: {str(e)}") from e

    def _parse_deepgram_response(self, data: dict[str, Any], model: str) -> STTResult:
        """Parses clean text and metadata from Deepgram's JSON response."""
        try:
            results = data.get("results", {})
            channels = results.get("channels", [])
            if not channels:
                return STTResult(text="", confidence=None, model=model, provider="deepgram")

            alternatives = channels[0].get("alternatives", [])
            if not alternatives:
                return STTResult(text="", confidence=None, model=model, provider="deepgram")

            top_alt = alternatives[0]
            transcript = top_alt.get("transcript", "").strip()
            confidence = top_alt.get("confidence")
            words = top_alt.get("words")

            duration = None
            metadata = data.get("metadata", {})
            if "duration" in metadata:
                duration = float(metadata["duration"])

            return STTResult(
                text=transcript,
                confidence=float(confidence) if confidence is not None else None,
                duration_seconds=duration,
                words=words,
                model=model,
                provider="deepgram",
            )
        except Exception as e:
            logger.warning("Error parsing Deepgram response structure: %s", e)
            return STTResult(text="", confidence=None, model=model, provider="deepgram")


# ─── Factory ──────────────────────────────────────────────────────────────────

def create_stt_provider(provider_type: str = "deepgram", **kwargs: Any) -> STTProvider:
    """Factory function for instantiating an STTProvider."""
    norm = (provider_type or "deepgram").lower().strip()
    if norm == "deepgram":
        return DeepgramSTTProvider(**kwargs)
    raise ValueError(f"Unsupported STT provider: '{provider_type}'. Supported: ['deepgram'].")
