"""Safe Manual LLM Smoke Test for Estate360.
Verifies connectivity to configured Groq LLM via the existing IntelligenceProvider abstraction.

Security rules:
- NEVER print, log, or expose API keys.
- NEVER dump configuration objects.
- NEVER print raw request headers.
"""
import asyncio
import os
import sys

# Ensure backend root is in Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import (
    IntelligenceRequest,
    create_intelligence_provider,
)
from app.services.voice.state import ConversationState


async def main() -> int:
    has_key = bool(
        settings.estate360_groq_api_key or os.environ.get("GROQ_API_KEY")
    )
    model = getattr(settings, "estate360_groq_model", "qwen/qwen3.8-27b")

    print("=" * 60)
    print("ESTATE360 LLM SMOKE TEST")
    print("=" * 60)
    print(f"MODE:     {'REAL' if has_key else 'UNCONFIGURED'}")
    print("PROVIDER: Groq (via IntelligenceProvider)")
    print(f"MODEL:    {model}")
    print("API KEY:  [CONFIGURED]" if has_key else "API KEY:  [MISSING]")
    print("-" * 60)

    if not has_key:
        print("ERROR: Groq API key not found in environment or .env file.")
        print("Set ESTATE360_GROQ_API_KEY or GROQ_API_KEY in .env or shell environment.")
        return 1

    prompt = "Reply with exactly: Estate360 LLM connection successful."
    print(f'User prompt: "{prompt}"')
    print("Connecting to Groq...")

    try:
        # Use existing IntelligenceProvider abstraction
        provider = create_intelligence_provider("groq", temperature=0.1)

        cm = ContextManager()
        state = ConversationState()
        context = cm.build_context(state=state, current_user_utterance=prompt)

        req = IntelligenceRequest(
            session_id="smoke_test_session",
            turn_id=1,
            user_utterance=prompt,
            conversation_context=context,
            conversation_state=state,
        )

        response_chunks: list[str] = []
        async for chunk in provider.stream(req):
            if chunk.text_delta:
                response_chunks.append(chunk.text_delta)

        full_reply = "".join(response_chunks).strip()
        print(f'Assistant:   "{full_reply}"')
        print("-" * 60)

        if "Estate360 LLM connection successful" in full_reply or len(full_reply) > 0:
            print("STATUS: SUCCESS - LLM responded successfully.")
            return 0
        else:
            print("STATUS: UNEXPECTED RESPONSE - Received empty response.")
            return 1

    except Exception as e:
        # Sanitize exception message so no secrets or keys are leaked
        err_msg = str(e)
        if settings.estate360_groq_api_key and settings.estate360_groq_api_key in err_msg:
            err_msg = err_msg.replace(settings.estate360_groq_api_key, "[REDACTED]")
        print(f"STATUS: FAILED - {type(e).__name__}: {err_msg}")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
