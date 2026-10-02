"""LLM factory — Agent_Architecture_V1.md §5.
Lazily constructs the ChatGroq client. Cached so repeated imports reuse the same
connection. All agent code imports from here — never from langchain_groq directly.
"""
from functools import lru_cache
from langchain_groq import ChatGroq
from app.core.config import settings


@lru_cache(maxsize=None)
def get_llm(temperature: float = 0.3) -> ChatGroq:
    """Returns a cached ChatGroq instance.

    Model: qwen/qwen3.8-27b  ← fast Groq model, good for structured tasks.
    Upgrade if dialogue quality is insufficient.
    """
    return ChatGroq(
        model="qwen/qwen3.8-27b",
        temperature=temperature,
        api_key=settings.estate360_groq_api_key,
    )
