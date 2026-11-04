"""LLM factory — Agent_Architecture_V1.md §5.

All sandbox agent nodes import the LLM from here — never from
langchain_groq directly. Only LangChain/LangGraph primitives are used.

- get_llm(): general dialogue (temperature ~0.3-0.4)
- get_classifier_llm(): deterministic closed-set decisions (temperature 0)
- get_extraction_llm(): structured JSON extraction (temperature 0)
- strip_thinking(): Qwen reasoning models wrap chain-of-thought in
  <think>...</think> — never speak or store that.
"""
import re
from functools import lru_cache

from langchain_groq import ChatGroq

from agent_sandbox.config import get_groq_api_key, get_groq_model

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def strip_thinking(text: str) -> str:
    """Removes <think>...</think> reasoning blocks from model output."""
    cleaned = _THINK_RE.sub("", text or "")
    # Fallback for unclosed blocks (streaming cut-off).
    if "<think>" in cleaned:
        cleaned = cleaned.split("<think>", 1)[0]
    return cleaned.strip()


@lru_cache(maxsize=None)
def _cached_llm(temperature: float) -> ChatGroq:
    return ChatGroq(
        model=get_groq_model(),
        temperature=temperature,
        api_key=get_groq_api_key(),
    )


def get_llm(temperature: float = 0.3) -> ChatGroq:
    """General dialogue LLM for agent turn nodes."""
    return _cached_llm(temperature)


def get_classifier_llm() -> ChatGroq:
    """Deterministic LLM for closed-set decisions (NBA, transfer check)."""
    return _cached_llm(0.0)


def get_extraction_llm() -> ChatGroq:
    """Deterministic LLM for structured JSON extraction."""
    return _cached_llm(0.0)
