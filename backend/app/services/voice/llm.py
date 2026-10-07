import asyncio
from functools import lru_cache
import os
from typing import Any, AsyncIterator
from langchain_groq import ChatGroq
from app.core.config import settings


@lru_cache(maxsize=16)
def _create_cached_llm(model: str, temperature: float, api_key: str, request_timeout: float) -> ChatGroq:
    """Internal cached ChatGroq instance constructor."""
    return ChatGroq(
        model=model,
        temperature=temperature,
        api_key=api_key,
        request_timeout=request_timeout,
    )


def get_llm(
    temperature: float = 0.3,
    api_key: str | None = None,
    model: str | None = None,
    request_timeout: float | None = None,
) -> ChatGroq:
    """Returns a ChatGroq instance.

    Model: ESTATE360_VOICE_LLM_MODEL (default qwen/qwen3.8-27b), kept separate from the
    text-channel model because phone turns need low latency.
    Raises ValueError with a sanitized error message if no API key is configured.
    """
    key = (api_key or settings.estate360_groq_api_key or os.environ.get("GROQ_API_KEY", "")).strip()
    if not key:
        raise ValueError("Groq API key is not configured. Set ESTATE360_GROQ_API_KEY or GROQ_API_KEY.")

    mdl = model or settings.estate360_voice_llm_model
    timeout = request_timeout if request_timeout is not None else getattr(settings, "estate360_external_timeout_seconds", 5.0)

    return _create_cached_llm(model=mdl, temperature=temperature, api_key=key, request_timeout=timeout)


get_llm.cache_clear = _create_cached_llm.cache_clear


async def stream_response(
    messages: list[Any],
    temperature: float = 0.3,
    client: Any = None,
) -> AsyncIterator[str]:
    """Streams token strings from Groq LLM, isolating LangChain-specific types.

    Preserves cancellation and handles <think> reasoning tag filtering.
    """
    llm = client or get_llm(temperature=temperature)
    in_think_block = False
    think_buffer = ""

    try:
        async for chunk in llm.astream(messages):
            text = chunk.content if hasattr(chunk, "content") else str(chunk)
            if not text:
                continue

            if "<think>" in text:
                in_think_block = True
            if in_think_block:
                think_buffer += text
                if "</think>" in think_buffer:
                    in_think_block = False
                    text = think_buffer.split("</think>", 1)[-1]
                    think_buffer = ""
                else:
                    continue

            if text:
                yield text
    except asyncio.CancelledError:
        raise

