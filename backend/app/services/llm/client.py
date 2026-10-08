"""Provider-agnostic LLM access for the agents.

Groq and OpenRouter both speak the OpenAI chat-completions protocol, so one
client class covers both — a provider is just (base URL, key, model). Agents
depend only on `LLMClient.complete_json`, so another provider (or a test fake)
can be swapped in without touching agent code.

The model is only ever asked for a JSON object; callers validate that object
against a schema before using it. Nothing here makes a business decision.
"""
import json
import logging
import re
from typing import Protocol

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class LLMError(Exception):
    """A provider call failed or returned something unusable."""


class LLMClient(Protocol):
    async def complete_json(self, messages: list[dict]) -> dict: ...


def _extract_json(text: str) -> dict:
    """Parse a JSON object out of a model reply. JSON mode makes a clean
    object the norm, but free-tier models sometimes wrap it in code fences or
    add a sentence around it, so be tolerant before giving up."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("model reply contained no JSON object")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as e:
            raise LLMError(f"model reply was not valid JSON: {e}") from e
    if not isinstance(data, dict):
        raise LLMError("model reply JSON was not an object")
    return data


from langsmith import traceable

class OpenAICompatClient:
    def __init__(
        self, *, name: str, base_url: str, api_key: str, model: str, timeout: float,
        extra_headers: dict | None = None, extra_payload: dict | None = None,
    ):
        self.name = name
        self._base_url = base_url
        self._model = model
        self._timeout = timeout
        self._extra_payload = extra_payload or {}
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", **(extra_headers or {})}

    @traceable(name="LLM JSON Completion")
    async def complete_json(self, messages: list[dict]) -> dict:
        payload = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.3,
            # Generous: a reasoning model spends part of this on hidden thinking
            # before it writes the JSON, and a too-small cap makes it fail
            # with "max completion tokens reached before generating a valid document".
            "max_tokens": 2000,
            "response_format": {"type": "json_object"},
            **self._extra_payload,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as http:
                resp = await http.post(f"{self._base_url}/chat/completions", json=payload, headers=self._headers)
        except httpx.HTTPError as e:
            raise LLMError(f"{self.name}: request failed: {type(e).__name__}") from e
        if resp.status_code != 200:
            # Status only — the body can echo prompt content, which is lead PII.
            raise LLMError(f"{self.name}: HTTP {resp.status_code}")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LLMError(f"{self.name}: unexpected response shape") from e
        return _extract_json(content or "")


class FallbackLLM:
    """Tries each client in order; the first one that answers wins."""

    def __init__(self, clients: list[OpenAICompatClient]):
        self._clients = clients

    async def complete_json(self, messages: list[dict]) -> dict:
        errors: list[str] = []
        for client in self._clients:
            try:
                return await client.complete_json(messages)
            except LLMError as e:
                log.warning("LLM provider failed, trying next: %s", e)
                errors.append(str(e))
        raise LLMError("all LLM providers failed: " + "; ".join(errors))


def get_llm() -> LLMClient | None:
    """FastAPI dependency. None means no provider key is configured."""
    available: dict[str, OpenAICompatClient] = {}
    if settings.estate360_groq_api_key:
        available["groq"] = OpenAICompatClient(
            name="groq", base_url=GROQ_BASE_URL, api_key=settings.estate360_groq_api_key,
            model=settings.estate360_groq_model, timeout=settings.estate360_llm_timeout_seconds,
            # Short, structured replies don't need deep reasoning; keep it quick and within budget.
            extra_payload={"reasoning_effort": "low"} if "gpt-oss" in settings.estate360_groq_model else None,
        )
    if settings.estate360_openrouter_api_key:
        available["openrouter"] = OpenAICompatClient(
            name="openrouter", base_url=OPENROUTER_BASE_URL, api_key=settings.estate360_openrouter_api_key,
            model=settings.estate360_openrouter_model, timeout=settings.estate360_llm_timeout_seconds,
            extra_headers={"X-Title": "Estate360"},
        )
    if not available:
        return None
    first = settings.estate360_llm_provider
    ordered = sorted(available.values(), key=lambda c: c.name != first)
    return FallbackLLM(ordered)
