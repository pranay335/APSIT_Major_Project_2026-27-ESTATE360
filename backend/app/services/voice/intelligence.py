"""Intelligence Provider Abstraction & Adapters.
Phase 5 — Framework-agnostic intelligence interface separating conversation intelligence
from the voice transport pipeline.
"""
from abc import ABC, abstractmethod
import asyncio
from typing import Any, AsyncIterator

from pydantic import BaseModel, Field

from app.services.voice.context import ConversationContext
from app.services.voice.llm import get_llm, stream_response
from app.services.voice.state import ConversationState


class IntelligenceRequest(BaseModel):
    """Standardized request envelope passed to an IntelligenceProvider."""
    session_id: str | None = None
    turn_id: int | None = None
    user_utterance: str
    conversation_context: ConversationContext
    conversation_state: ConversationState | None = None


class IntelligenceChunk(BaseModel):
    """Streaming chunk yielded by an IntelligenceProvider."""
    text_delta: str = ""
    is_final: bool = False

    def __str__(self) -> str:
        return self.text_delta


class IntelligenceProvider(ABC):
    """Abstract interface for conversational intelligence backends."""

    @abstractmethod
    async def stream(self, request: IntelligenceRequest) -> AsyncIterator[IntelligenceChunk]:
        """Streams text response deltas asynchronously given an IntelligenceRequest.

        Must propagate asyncio.CancelledError on interruption.
        """
        ...


class GroqIntelligenceProvider(IntelligenceProvider):
    """Groq / Qwen implementation adapter for streaming conversational intelligence."""

    def __init__(self, temperature: float = 0.3, client: Any = None):
        self.temperature = temperature
        self._client = client

    async def stream(self, request: IntelligenceRequest) -> AsyncIterator[IntelligenceChunk]:
        """Streams response tokens from Groq LLM using the prepared ConversationContext."""
        messages = request.conversation_context.to_messages()
        client = self._client or get_llm(temperature=self.temperature)

        try:
            async for token in stream_response(messages, temperature=self.temperature, client=client):
                if token:
                    yield IntelligenceChunk(text_delta=token, is_final=False)

            yield IntelligenceChunk(text_delta="", is_final=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            raise


def create_intelligence_provider(
    provider_type: str = "groq",
    temperature: float = 0.3,
    **kwargs: Any,
) -> IntelligenceProvider:
    """Factory returning an initialized IntelligenceProvider instance."""
    normalized_type = provider_type.strip().lower()
    if normalized_type == "groq":
        return GroqIntelligenceProvider(temperature=temperature, **kwargs)

    raise ValueError(f"Unsupported intelligence provider type: {provider_type!r}")
