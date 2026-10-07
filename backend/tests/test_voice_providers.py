"""Unit Tests for Standalone STT and TTS Providers (Phase 21B).
Verifies:
1. DeepgramSTTProvider initialization, missing credentials, request construction, error mapping, and response parsing.
2. ElevenLabsTTSProvider initialization, missing credentials, request construction, error mapping, and MP3 response parsing.
3. DeepgramAuraTTSProvider fallback compatibility.
4. Provider factory dispatching.
5. Strict isolation from live paid APIs during ordinary unit test runs.
"""
import io
import os
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.core.config import settings
from app.services.voice.stt import (
    DeepgramSTTProvider,
    STTAuthenticationError,
    STTError,
    STTNetworkError,
    STTResult,
    STTTimeoutError,
    create_stt_provider,
)
from app.services.voice.tts import (
    DeepgramAuraTTSProvider,
    ElevenLabsTTSProvider,
    TTSAuthenticationError,
    TTSError,
    TTSNetworkError,
    TTSResult,
    TTSTimeoutError,
    create_tts_provider,
)


# ─── 1. Deepgram STT Provider Unit Tests ──────────────────────────────────────

def test_deepgram_stt_missing_key_raises_value_error():
    """Verify DeepgramSTTProvider raises clean ValueError when no API key is provided."""
    with patch.object(settings, "estate360_deepgram_api_key", ""):
        with pytest.raises(ValueError) as exc:
            DeepgramSTTProvider(api_key="")
        assert "Deepgram API key is not configured" in str(exc.value)


@pytest.mark.asyncio
async def test_deepgram_stt_empty_audio_returns_empty_result():
    """Verify empty audio bytes return an empty STTResult without making network calls."""
    provider = DeepgramSTTProvider(api_key="mock_key_12345")
    result = await provider.transcribe(b"")
    assert isinstance(result, STTResult)
    assert result.text == ""
    assert result.confidence == 0.0


@pytest.mark.asyncio
async def test_deepgram_stt_transcribe_wav_success():
    """Verify successful transcription of a WAV payload using mocked httpx client."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "results": {
            "channels": [
                {
                    "alternatives": [
                        {
                            "transcript": "Hello, I want a two BHK in Thane.",
                            "confidence": 0.985,
                            "words": [{"word": "Hello", "start": 0.0, "end": 0.5}],
                        }
                    ]
                }
            ]
        },
        "metadata": {"duration": 2.5},
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response

    provider = DeepgramSTTProvider(api_key="mock_key_12345", model="nova-2")

    fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00data\x00\x00\x00\x00"

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        res = await provider.transcribe(fake_wav)

    assert isinstance(res, STTResult)
    assert res.text == "Hello, I want a two BHK in Thane."
    assert res.confidence == 0.985
    assert res.duration_seconds == 2.5
    assert res.provider == "deepgram"
    assert res.model == "nova-2"

    # Verify Content-Type was set to audio/wav for RIFF header
    mock_client.post.assert_called_once()
    _, kwargs = mock_client.post.call_args
    assert kwargs["headers"]["Content-Type"] == "audio/wav"
    assert kwargs["headers"]["Authorization"] == "Token mock_key_12345"


@pytest.mark.asyncio
async def test_deepgram_stt_transcribe_raw_pcm():
    """Verify raw linear16 PCM sets audio/raw and appropriate query params."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "results": {
            "channels": [{"alternatives": [{"transcript": "Looking for apartment", "confidence": 0.92}]}]
        }
    }

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response

    provider = DeepgramSTTProvider(api_key="mock_key_12345")
    raw_pcm = b"\x00\x00" * 800  # Non-RIFF raw bytes

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        res = await provider.transcribe(raw_pcm, sample_rate=16000, channels=1)

    assert res.text == "Looking for apartment"
    _, kwargs = mock_client.post.call_args
    assert kwargs["headers"]["Content-Type"] == "audio/raw"
    assert kwargs["params"]["encoding"] == "linear16"
    assert kwargs["params"]["sample_rate"] == "16000"


@pytest.mark.asyncio
async def test_deepgram_stt_auth_failure_raises_stt_auth_error():
    """Verify HTTP 401 raises STTAuthenticationError without leaking keys."""
    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_response.text = "Invalid credentials"

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response

    provider = DeepgramSTTProvider(api_key="bad_token_12345")

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        with pytest.raises(STTAuthenticationError) as exc:
            await provider.transcribe(b"dummy_audio")

    assert "authentication failed" in str(exc.value)
    assert "bad_token_12345" not in str(exc.value)


@pytest.mark.asyncio
async def test_deepgram_stt_timeout_raises_stt_timeout_error():
    """Verify request timeout raises STTTimeoutError."""
    import httpx

    mock_client = AsyncMock()
    mock_client.post.side_effect = httpx.TimeoutException("Read timed out")

    provider = DeepgramSTTProvider(api_key="mock_key_12345")

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        with pytest.raises(STTTimeoutError):
            await provider.transcribe(b"dummy_audio")


def test_create_stt_provider_factory():
    """Verify create_stt_provider instantiates DeepgramSTTProvider."""
    provider = create_stt_provider("deepgram", api_key="dummy_key")
    assert isinstance(provider, DeepgramSTTProvider)

    with pytest.raises(ValueError):
        create_stt_provider("unsupported_provider", api_key="dummy_key")


# ─── 2. ElevenLabs TTS Provider Unit Tests ────────────────────────────────────

def test_elevenlabs_tts_missing_key_raises_value_error():
    """Verify ElevenLabsTTSProvider raises ValueError when API key is missing."""
    with patch.object(settings, "estate360_elevenlabs_api_key", ""):
        with pytest.raises(ValueError) as exc:
            ElevenLabsTTSProvider(api_key="")
        assert "ElevenLabs API key is not configured" in str(exc.value)


@pytest.mark.asyncio
async def test_elevenlabs_tts_empty_text_returns_empty_result():
    """Verify empty text returns empty TTSResult without network call."""
    provider = ElevenLabsTTSProvider(api_key="mock_key_12345")
    result = await provider.synthesize("")
    assert isinstance(result, TTSResult)
    assert result.audio_bytes == b""
    assert result.size_bytes == 0


@pytest.mark.asyncio
async def test_elevenlabs_tts_synthesize_success():
    """Verify successful synthesis using mocked httpx client."""
    mock_mp3 = b"\xff\xfb\x90\x44" + b"\x00" * 500  # Valid MP3 sync header + payload

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = mock_mp3

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response

    provider = ElevenLabsTTSProvider(
        api_key="mock_el_key_123",
        model="eleven_turbo_v2_5",
        voice_id="21m00Tcm4TlvDq8ikWAM",
    )

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        res = await provider.synthesize("Hello, welcome to Estate360.")

    assert isinstance(res, TTSResult)
    assert res.audio_bytes == mock_mp3
    assert res.size_bytes == len(mock_mp3)
    assert res.format == "mp3"
    assert res.content_type == "audio/mpeg"
    assert res.provider == "elevenlabs"
    assert res.model == "eleven_turbo_v2_5"
    assert res.voice_id == "21m00Tcm4TlvDq8ikWAM"

    mock_client.post.assert_called_once()
    url, kwargs = mock_client.post.call_args
    assert "text-to-speech/21m00Tcm4TlvDq8ikWAM" in url[0]
    assert kwargs["headers"]["xi-api-key"] == "mock_el_key_123"
    assert kwargs["json"]["text"] == "Hello, welcome to Estate360."


@pytest.mark.asyncio
async def test_elevenlabs_tts_auth_failure_raises_tts_auth_error():
    """Verify HTTP 401 raises TTSAuthenticationError without exposing secret."""
    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_response.text = '{"detail": "Invalid API key"}'

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response

    provider = ElevenLabsTTSProvider(api_key="bad_el_key_secret")

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        with pytest.raises(TTSAuthenticationError) as exc:
            await provider.synthesize("Test speech")

    assert "authentication failed" in str(exc.value)
    assert "bad_el_key_secret" not in str(exc.value)


@pytest.mark.asyncio
async def test_elevenlabs_tts_timeout_raises_tts_timeout_error():
    """Verify timeout exception mapping."""
    import httpx

    mock_client = AsyncMock()
    mock_client.post.side_effect = httpx.TimeoutException("Connection timed out")

    provider = ElevenLabsTTSProvider(api_key="mock_key_12345")

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        with pytest.raises(TTSTimeoutError):
            await provider.synthesize("Test speech")


# ─── 3. Deepgram Aura TTS Provider Unit Tests ─────────────────────────────────

@pytest.mark.asyncio
async def test_deepgram_aura_tts_synthesize_success():
    """Verify DeepgramAuraTTSProvider synthesizes audio cleanly."""
    mock_audio = b"fake_aura_audio_bytes"

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = mock_audio

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response

    provider = DeepgramAuraTTSProvider(api_key="mock_dg_key_123", model="aura-asteria-en")

    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        res = await provider.synthesize("Aura fallback synthesis test")

    assert res.audio_bytes == mock_audio
    assert res.provider == "deepgram_aura"
    assert res.model == "aura-asteria-en"


def test_create_tts_provider_factory():
    """Verify create_tts_provider instantiates ElevenLabs or Deepgram Aura."""
    el_provider = create_tts_provider("elevenlabs", api_key="dummy_key")
    assert isinstance(el_provider, ElevenLabsTTSProvider)

    aura_provider = create_tts_provider("deepgram_aura", api_key="dummy_key")
    assert isinstance(aura_provider, DeepgramAuraTTSProvider)

    with pytest.raises(ValueError):
        create_tts_provider("unsupported_tts", api_key="dummy_key")
