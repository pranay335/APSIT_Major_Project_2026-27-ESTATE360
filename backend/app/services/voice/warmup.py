"""Start-up warm-up for the voice agent.

The first agent turn in a fresh process measured ~10s (lazy imports and the first connection to the
language model); every later turn ~0.3s. A caller who heard the greeting and then ten seconds of silence
hung up, so the cost is paid here instead, in the background, before any call arrives.
"""
import asyncio
import logging
import time

from app.core.config import settings

logger = logging.getLogger(__name__)

WARMUP_TIMEOUT_SECONDS = 45.0


async def warm_up_voice_agent() -> bool:
    """Run one throwaway turn through the real agent runtime. Never raises; True when it completed."""
    if not settings.estate360_voice_warmup:
        return False
    if not (settings.estate360_groq_api_key or settings.estate360_openrouter_api_key):
        return False  # no language model configured, so there is nothing to warm
    try:
        from langchain_core.messages import HumanMessage

        from app.services.agent_runtime.runtime import AgentRuntimeRequest, DefaultAgentRuntime
        from app.services.voice.context import ContextManager
        from app.services.voice.state import ConversationState

        started = time.perf_counter()
        utterance = "Hello"
        state = ConversationState(session_id="warmup")
        state.last_user_utterance = utterance
        context = await asyncio.to_thread(
            ContextManager().build_context, state=state, recent_messages=[HumanMessage(content=utterance)],
            current_user_utterance=utterance,
        )
        request = AgentRuntimeRequest(
            session_id="warmup", turn_id=0, user_utterance=utterance, conversation_context=context,
            conversation_state=state, current_goal=state.goal,
        )
        async with asyncio.timeout(WARMUP_TIMEOUT_SECONDS):
            async for _ in DefaultAgentRuntime().run(request):
                pass
        logger.info("Voice agent warmed up in %.1fs", time.perf_counter() - started)
        return True
    except Exception as e:
        logger.warning("Voice agent warm-up skipped: %s", e)
        return False
