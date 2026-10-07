"""Text-to-Speech (TTS) Provider Abstraction and Implementations.
Phase 21B — Standalone TTS providers supporting ElevenLabs (primary) and Deepgram Aura (fallback).
"""
from abc import ABC, abstractmethod
import logging
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings

logger = logging.getLogger(__name__)


# ─── Exceptions ───────────────────────────────────────────────────────────────

class TTSError(Exception):
    """Base exception for all text-to-speech failures."""
    pass


class TTSAuthenticationError(TTSError):
    """Raised when authentication with the TTS provider fails."""
    pass


class TTSTimeoutError(TTSError):
    """Raised when the TTS request times out."""
    pass


class TTSNetworkError(TTSError):
    """Raised when network connection to the TTS provider fails."""
    pass


# ─── Data Models ─────────────────────────────────────────────────────────────

class TTSResult(BaseModel):
    """Standardized text-to-speech synthesis result."""
    audio_bytes: bytes = Field(description="Raw synthesized audio bytes")
    content_type: str = Field(default="audio/mpeg", description="MIME type of the audio")
    format: str = Field(default="mp3", description="Audio format identifier (mp3, wav, mulaw, etc.)")
    size_bytes: int = Field(description="Size of the audio payload in bytes")
    provider: str = Field(description="Name of the TTS provider")
    model: str | None = Field(default=None, description="Model ID used for synthesis")
    voice_id: str | None = Field(default=None, description="Voice ID used for synthesis")


# ─── Abstract Interface ───────────────────────────────────────────────────────

class TTSProvider(ABC):
    """Abstract interface for text-to-speech providers."""

    @abstractmethod
    async def synthesize(self, text: str, **kwargs: Any) -> TTSResult:
        """Synthesize text to audio bytes.

        Args:
            text: Text to synthesize.
            **kwargs: Optional provider-specific overrides.

        Returns:
            TTSResult containing audio bytes and format metadata.
        """
        pass


# ─── ElevenLabs Implementation ────────────────────────────────────────────────

class ElevenLabsTTSProvider(TTSProvider):
    """ElevenLabs Text-to-Speech provider using the official REST API.
    Synthesizes natural, high-fidelity MP3 audio for local and telephony playback.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        voice_id: str | None = None,
        base_url: str = "https://api.elevenlabs.io",
        timeout_seconds: float = 15.0,
    ):
        self._api_key = api_key or settings.estate360_elevenlabs_api_key
        self._model = model or settings.estate360_elevenlabs_model or "eleven_turbo_v2_5"
        self._voice_id = voice_id or settings.estate360_elevenlabs_voice_id or "21m00Tcm4TlvDq8ikWAM"
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

        if not self._api_key:
            raise ValueError(
                "ElevenLabs API key is not configured. Set ESTATE360_ELEVENLABS_API_KEY in environment."
            )

    @property
    def model(self) -> str:
        return self._model

    @property
    def voice_id(self) -> str:
        return self._voice_id

    async def synthesize(
        self,
        text: str,
        *,
        model: str | None = None,
        voice_id: str | None = None,
        output_format: str = "mp3_44100_128",
        stability: float = 0.5,
        similarity_boost: float = 0.75,
        **kwargs: Any,
    ) -> TTSResult:
        """Synthesizes text into MP3 audio via ElevenLabs API."""
        cleaned_text = (text or "").strip()
        if not cleaned_text:
            return TTSResult(
                audio_bytes=b"",
                content_type="audio/mpeg",
                format="mp3",
                size_bytes=0,
                provider="elevenlabs",
                model=model or self._model,
                voice_id=voice_id or self._voice_id,
            )

        selected_voice = voice_id or self._voice_id
        selected_model = model or self._model

        url = f"{self._base_url}/v1/text-to-speech/{selected_voice}"
        params = {"output_format": output_format}
        headers = {
            "xi-api-key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }
        payload = {
            "text": cleaned_text,
            "model_id": selected_model,
            "voice_settings": {
                "stability": stability,
                "similarity_boost": similarity_boost,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                resp = await client.post(url, params=params, headers=headers, json=payload)

            if resp.status_code == 200:
                audio_content = resp.content
                if not audio_content:
                    raise TTSError("ElevenLabs returned empty audio payload (0 bytes).")

                return TTSResult(
                    audio_bytes=audio_content,
                    content_type="audio/mpeg",
                    format="mp3",
                    size_bytes=len(audio_content),
                    provider="elevenlabs",
                    model=selected_model,
                    voice_id=selected_voice,
                )

            elif resp.status_code == 402 and "Free users cannot use library voices" in resp.text:
                # Library voices (like legacy Rachel) require paid tier; fallback to official premade voice (Sarah)
                fallback_voice = "EXAVITQu4vr4xnSDxMaL"
                logger.warning(
                    "Selected voice %s requires paid plan; falling back to premade voice %s",
                    selected_voice,
                    fallback_voice,
                )
                fallback_url = f"{self._base_url}/v1/text-to-speech/{fallback_voice}"
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as retry_client:
                    retry_resp = await retry_client.post(fallback_url, params=params, headers=headers, json=payload)
                if retry_resp.status_code == 200:
                    audio_content = retry_resp.content
                    return TTSResult(
                        audio_bytes=audio_content,
                        content_type="audio/mpeg",
                        format="mp3",
                        size_bytes=len(audio_content),
                        provider="elevenlabs",
                        model=selected_model,
                        voice_id=fallback_voice,
                    )
                raise TTSError(f"ElevenLabs fallback voice failed HTTP {retry_resp.status_code}: {retry_resp.text[:200]}")

            elif resp.status_code in (401, 403):
                logger.error("ElevenLabs authentication failed status=%d", resp.status_code)
                raise TTSAuthenticationError(
                    f"ElevenLabs authentication failed (HTTP {resp.status_code}). Verify ESTATE360_ELEVENLABS_API_KEY."
                )

            else:
                sanitized_error = resp.text[:200]
                logger.error("ElevenLabs API error status=%d body=%s", resp.status_code, sanitized_error)
                raise TTSError(
                    f"ElevenLabs TTS API returned status {resp.status_code}: {sanitized_error}"
                )

        except httpx.TimeoutException as e:
            logger.error("ElevenLabs TTS request timed out: %s", type(e).__name__)
            raise TTSTimeoutError(f"ElevenLabs TTS request timed out after {self._timeout_seconds}s") from e

        except (httpx.ConnectError, httpx.NetworkError) as e:
            logger.error("ElevenLabs TTS network error: %s", type(e).__name__)
            raise TTSNetworkError("ElevenLabs TTS network connection failure") from e

        except TTSError:
            raise

        except Exception as e:
            logger.error("Unexpected ElevenLabs TTS failure: %s", type(e).__name__, exc_info=True)
            raise TTSError(f"Unexpected ElevenLabs TTS error: {str(e)}") from e


# ─── Deepgram Aura Implementation (Compatibility & Fallback) ─────────────────

class DeepgramAuraTTSProvider(TTSProvider):
    """Deepgram Aura Text-to-Speech provider.
    Maintained as a fallback and telephony-compatible provider.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "aura-asteria-en",
        encoding: str = "mp3",
        base_url: str = "https://api.deepgram.com",
        timeout_seconds: float = 10.0,
    ):
        self._api_key = api_key or settings.estate360_deepgram_api_key
        self._model = model
        self._encoding = encoding
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

        if not self._api_key:
            raise ValueError(
                "Deepgram API key is not configured for Aura TTS. Set ESTATE360_DEEPGRAM_API_KEY."
            )

    async def synthesize(
        self,
        text: str,
        *,
        model: str | None = None,
        encoding: str | None = None,
        sample_rate: int = 24000,
        **kwargs: Any,
    ) -> TTSResult:
        """Synthesizes text using Deepgram Aura API."""
        cleaned_text = (text or "").strip()
        if not cleaned_text:
            return TTSResult(
                audio_bytes=b"",
                content_type="audio/mpeg",
                format=self._encoding,
                size_bytes=0,
                provider="deepgram_aura",
                model=model or self._model,
            )

        selected_model = model or self._model
        selected_encoding = encoding or self._encoding

        url = f"{self._base_url}/v1/speak"
        params = {
            "model": selected_model,
            "encoding": selected_encoding,
            "sample_rate": str(sample_rate),
        }
        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {"text": cleaned_text}

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                resp = await client.post(url, params=params, headers=headers, json=payload)

            if resp.status_code == 200:
                audio_content = resp.content
                content_type = "audio/mpeg" if selected_encoding == "mp3" else f"audio/{selected_encoding}"
                return TTSResult(
                    audio_bytes=audio_content,
                    content_type=content_type,
                    format=selected_encoding,
                    size_bytes=len(audio_content),
                    provider="deepgram_aura",
                    model=selected_model,
                )
            elif resp.status_code in (401, 403):
                raise TTSAuthenticationError(
                    f"Deepgram Aura authentication failed (HTTP {resp.status_code})."
                )
            else:
                raise TTSError(f"Deepgram Aura returned status {resp.status_code}: {resp.text[:200]}")

        except httpx.TimeoutException as e:
            raise TTSTimeoutError("Deepgram Aura TTS timed out") from e
        except (httpx.ConnectError, httpx.NetworkError) as e:
            raise TTSNetworkError("Deepgram Aura TTS network connection failure") from e
        except TTSError:
            raise
        except Exception as e:
            raise TTSError(f"Unexpected Deepgram Aura TTS error: {str(e)}") from e


# ─── Factory ──────────────────────────────────────────────────────────────────

def create_tts_provider(provider_type: str = "elevenlabs", **kwargs: Any) -> TTSProvider:
    """Factory function for instantiating a TTSProvider."""
    norm = (provider_type or "elevenlabs").lower().strip()
    if norm in ("elevenlabs", "eleven_labs"):
        return ElevenLabsTTSProvider(**kwargs)
    elif norm in ("deepgram", "deepgram_aura", "aura"):
        return DeepgramAuraTTSProvider(**kwargs)
    raise ValueError(
        f"Unsupported TTS provider: '{provider_type}'. Supported: ['elevenlabs', 'deepgram_aura']."
    )
