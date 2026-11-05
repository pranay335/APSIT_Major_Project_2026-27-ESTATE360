"""The start-up warm-up pays the agent's cold-start cost before a caller does, and can never break startup."""
from app.core.config import settings
from app.services.agent_runtime import runtime as runtime_module
from app.services.voice.warmup import warm_up_voice_agent


async def test_it_does_nothing_when_switched_off(monkeypatch):
    monkeypatch.setattr(settings, "estate360_voice_warmup", False)
    monkeypatch.setattr(settings, "estate360_groq_api_key", "k")
    assert await warm_up_voice_agent() is False


async def test_it_does_nothing_without_a_language_model_key(monkeypatch):
    monkeypatch.setattr(settings, "estate360_voice_warmup", True)
    monkeypatch.setattr(settings, "estate360_groq_api_key", "")
    monkeypatch.setattr(settings, "estate360_openrouter_api_key", "")
    assert await warm_up_voice_agent() is False


async def test_it_runs_one_turn_through_the_real_runtime_path(monkeypatch):
    monkeypatch.setattr(settings, "estate360_voice_warmup", True)
    monkeypatch.setattr(settings, "estate360_groq_api_key", "k")
    seen = []

    class FakeRuntime:
        async def run(self, request):
            seen.append(request.user_utterance)
            yield runtime_module.AgentRuntimeEvent(event_type=runtime_module.AgentRuntimeEventType.TEXT_DELTA, text="Hi")

    monkeypatch.setattr(runtime_module, "DefaultAgentRuntime", FakeRuntime)
    assert await warm_up_voice_agent() is True
    assert seen == ["Hello"]


async def test_a_failing_warm_up_is_swallowed(monkeypatch):
    monkeypatch.setattr(settings, "estate360_voice_warmup", True)
    monkeypatch.setattr(settings, "estate360_groq_api_key", "k")

    class Broken:
        async def run(self, request):
            raise RuntimeError("provider down")
            yield

    monkeypatch.setattr(runtime_module, "DefaultAgentRuntime", Broken)
    assert await warm_up_voice_agent() is False
