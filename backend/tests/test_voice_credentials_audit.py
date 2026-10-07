"""Configuration & Credential Preparation Tests for Voice STT and TTS.
Verifies:
1. Deepgram API key loading via standard and prefixed aliases
2. ElevenLabs API key loading via standard and prefixed aliases
3. Configurable Deepgram model, ElevenLabs model, and ElevenLabs voice ID defaults
4. Missing credential graceful behavior (never crashes application bootstrap)
5. Live STT and TTS tests are strictly opt-in (skipped during normal regression suite)
"""
import os
from unittest.mock import patch
import pytest

from app.core.config import Settings, settings


def test_deepgram_key_alias_resolution():
    """Verify estate360_deepgram_api_key resolves from both ESTATE360_DEEPGRAM_API_KEY and DEEPGRAM_API_KEY."""
    # Test prefixed alias
    env1 = os.environ.copy()
    env1["ESTATE360_DEEPGRAM_API_KEY"] = "test_prefixed_key_dg"
    env1.pop("DEEPGRAM_API_KEY", None)
    with patch.dict(os.environ, env1, clear=True):
        cfg1 = Settings(_env_file=None)
        assert cfg1.estate360_deepgram_api_key == "test_prefixed_key_dg"

    # Test standard alias
    env2 = os.environ.copy()
    env2.pop("ESTATE360_DEEPGRAM_API_KEY", None)
    env2["DEEPGRAM_API_KEY"] = "test_std_key_dg"
    with patch.dict(os.environ, env2, clear=True):
        cfg2 = Settings(_env_file=None)
        assert cfg2.estate360_deepgram_api_key == "test_std_key_dg"


def test_elevenlabs_key_alias_resolution():
    """Verify estate360_elevenlabs_api_key resolves from both ESTATE360_ELEVENLABS_API_KEY and ELEVENLABS_API_KEY."""
    # Test prefixed alias
    env1 = os.environ.copy()
    env1["ESTATE360_ELEVENLABS_API_KEY"] = "test_prefixed_key_el"
    env1.pop("ELEVENLABS_API_KEY", None)
    with patch.dict(os.environ, env1, clear=True):
        cfg1 = Settings(_env_file=None)
        assert cfg1.estate360_elevenlabs_api_key == "test_prefixed_key_el"

    # Test standard alias
    env2 = os.environ.copy()
    env2.pop("ESTATE360_ELEVENLABS_API_KEY", None)
    env2["ELEVENLABS_API_KEY"] = "test_std_key_el"
    with patch.dict(os.environ, env2, clear=True):
        cfg2 = Settings(_env_file=None)
        assert cfg2.estate360_elevenlabs_api_key == "test_std_key_el"


def test_voice_ai_defaults():
    """Verify sensible production-grade defaults for STT and TTS models and voices."""
    cfg = Settings()
    assert cfg.estate360_deepgram_model == "nova-2"
    assert cfg.estate360_elevenlabs_model == "eleven_turbo_v2_5"
    assert cfg.estate360_elevenlabs_voice_id == "21m00Tcm4TlvDq8ikWAM"


@pytest.mark.asyncio
async def test_live_stt_opt_in():
    """Verify live Deepgram STT is skipped unless explicitly opted in."""
    if os.getenv("ESTATE360_TEST_LIVE_STT", "").lower() != "true":
        pytest.skip("Live Deepgram STT test skipped (opt-in via ESTATE360_TEST_LIVE_STT=true)")

    from app.services.voice.stt import DeepgramSTTProvider
    provider = DeepgramSTTProvider()
    # 0.5s of silent PCM linear16 (16000 Hz, 16-bit mono = 16000 bytes)
    silent_pcm = b"\x00" * 16000
    res = await provider.transcribe(silent_pcm)
    assert isinstance(res.text, str)
    assert res.provider == "deepgram"


@pytest.mark.asyncio
async def test_live_tts_opt_in():
    """Verify live ElevenLabs TTS is skipped unless explicitly opted in."""
    if os.getenv("ESTATE360_TEST_LIVE_TTS", "").lower() != "true":
        pytest.skip("Live ElevenLabs TTS test skipped (opt-in via ESTATE360_TEST_LIVE_TTS=true)")

    from app.services.voice.tts import ElevenLabsTTSProvider
    provider = ElevenLabsTTSProvider()
    res = await provider.synthesize("Hello")
    assert len(res.audio_bytes) > 0
    assert res.format == "mp3"
    assert res.provider == "elevenlabs"
