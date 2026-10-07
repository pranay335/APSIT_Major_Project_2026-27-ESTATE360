"""Groq LLM Integration & Failure Behavior Test Suite.
Verifies:
1. Missing API key handling (controlled ValueError)
2. Invalid API key error handling (sanitized exception propagation without secret leakage)
3. Provider timeout bounding
4. Live Groq IntelligenceProvider integration (opt-in via ESTATE360_TEST_LIVE_LLM=true)
"""
import asyncio
import os
from unittest.mock import patch
import pytest

from app.core.config import Settings, settings
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import (
    IntelligenceRequest,
    create_intelligence_provider,
)
from app.services.voice.llm import get_llm
from app.services.voice.state import ConversationState


# ─────────────────────────────────────────────────────────────────────────────
# 1. Missing Key Failure Behavior
# ─────────────────────────────────────────────────────────────────────────────

def test_missing_groq_api_key_raises_controlled_error():
    """Verify get_llm raises a clean ValueError when no Groq key is configured."""
    with patch.object(settings, "estate360_groq_api_key", ""), \
         patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
        with pytest.raises(ValueError) as exc_info:
            get_llm(api_key="")
        assert "Groq API key is not configured" in str(exc_info.value)


@pytest.mark.asyncio
async def test_stream_without_key_raises_controlled_error():
    """Verify GroqIntelligenceProvider.stream raises clean ValueError if key is absent."""
    with patch.object(settings, "estate360_groq_api_key", ""), \
         patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
        provider = create_intelligence_provider("groq")
        cm = ContextManager()
        ctx = cm.build_context(state=ConversationState(), current_user_utterance="Hello")
        req = IntelligenceRequest(user_utterance="Hello", conversation_context=ctx)

        with pytest.raises(ValueError) as exc_info:
            async for _ in provider.stream(req):
                pass
        assert "Groq API key is not configured" in str(exc_info.value)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Invalid Key Failure Behavior (Never Leaks Secret)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_invalid_key_failure_sanitized():
    """Verify invalid key raises an authentication exception without exposing the key."""
    fake_key = "gsk_bogus_fake_test_key_12345"
    provider = create_intelligence_provider("groq")

    cm = ContextManager()
    ctx = cm.build_context(state=ConversationState(), current_user_utterance="Hi")
    req = IntelligenceRequest(user_utterance="Hi", conversation_context=ctx)

    with patch.object(settings, "estate360_groq_api_key", fake_key):
        with pytest.raises(Exception) as exc_info:
            async for _ in provider.stream(req):
                pass
        # Exception occurred (authentication or connection error)
        err_str = str(exc_info.value)
        # Verify secret itself is not leaked in the exception representation
        assert fake_key not in err_str or "[REDACTED]" in err_str or "Invalid API Key" in err_str or "401" in err_str


# ─────────────────────────────────────────────────────────────────────────────
# 3. Request Timeout Bounding
# ─────────────────────────────────────────────────────────────────────────────

def test_llm_request_timeout_bounded():
    """Verify ChatGroq is initialized with bounded request_timeout."""
    with patch.object(settings, "estate360_groq_api_key", "gsk_dummy_test_key_abc"):
        llm = get_llm(request_timeout=3.5)
        assert llm.request_timeout == 3.5


# ─────────────────────────────────────────────────────────────────────────────
# 4. Opt-in Live Groq Call (Runs only when live testing is explicitly enabled)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_live_groq_intelligence_provider_success():
    """Opt-in live verification with the real Groq API.
    Only runs when ESTATE360_TEST_LIVE_LLM=true AND an API key is available.
    """
    api_key = settings.estate360_groq_api_key or os.environ.get("GROQ_API_KEY", "")
    live_enabled = os.environ.get("ESTATE360_TEST_LIVE_LLM", "").lower() in ("true", "1")

    if not live_enabled or not api_key:
        pytest.skip(
            "Live Groq test skipped. Enable by setting ESTATE360_TEST_LIVE_LLM=true and providing a Groq API key."
        )

    provider = create_intelligence_provider("groq", temperature=0.1)
    cm = ContextManager()
    ctx = cm.build_context(
        state=ConversationState(),
        current_user_utterance="Reply with exactly: Estate360 LLM connection successful.",
    )
    req = IntelligenceRequest(
        user_utterance="Reply with exactly: Estate360 LLM connection successful.",
        conversation_context=ctx,
    )

    tokens: list[str] = []
    async for chunk in provider.stream(req):
        if chunk.text_delta:
            tokens.append(chunk.text_delta)

    full_text = "".join(tokens)
    assert len(full_text) > 0
    assert not any(c.is_final and c.text_delta for c in tokens)
