"""Verification Script for Phase 19 Live CLI Voice Agent with REAL Groq LLM.
Exercises multi-turn conversational interaction, Indian budget parsing,
qualification, requirement changes, and human escalation through the real Groq LLM.

Security:
- Never prints, logs, or exposes API keys.
"""
import asyncio
import os
import sys
from pathlib import Path

# Ensure stdout and stderr support UTF-8 (e.g. Rupee symbol ₹) on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Add backend root to sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.cli import CLISession
from app.core.config import settings
from app.services.agent_runtime.runtime import AgentRuntimeEventType
from app.services.voice.intelligence import create_intelligence_provider


async def run_live_verification() -> int:
    has_key = bool(settings.estate360_groq_api_key or os.environ.get("GROQ_API_KEY"))
    if not has_key:
        print("ERROR: Groq API key is not configured. Cannot run live verification.")
        return 1

    model = getattr(settings, "estate360_groq_model", "qwen/qwen3.8-27b")
    print("=" * 60)
    print("PHASE 19 LIVE CLI SIMULATOR VERIFICATION (REAL GROQ)")
    print("=" * 60)
    print(f"MODE:     REAL")
    print(f"PROVIDER: Groq via IntelligenceProvider")
    print(f"MODEL:    {model}")
    print("=" * 60)

    # 1. Initialize Real CLI Session
    provider = create_intelligence_provider("groq", temperature=0.3)
    session = CLISession(session_id="phase19_live_verification", provider=provider)

    # 2. Deliver AI Disclosure
    disclosure = session.deliver_disclosure()
    print(f"\nAgent: {disclosure}\n")
    assert session.state.disclosure_confirmed is True

    # 3. Turn 1: Multi-slot qualification
    turn1_input = "Hello, I am looking for a 2 BHK in Thane with a budget around 80 lakhs within 6 months."
    print(f"You: {turn1_input}")
    print("Agent: ", end="", flush=True)

    turn1_chunks = []
    async for event in session.stream_turn(turn1_input):
        if event.type == AgentRuntimeEventType.TEXT_DELTA and event.text_delta:
            sys.stdout.write(event.text_delta)
            sys.stdout.flush()
            turn1_chunks.append(event.text_delta)
    print("\n")

    assert len(turn1_chunks) > 0
    assert session.state.configuration == "2BHK"
    assert session.state.location == "Thane"
    assert session.state.budget_max == 8000000.0
    assert session.state.timeline == "within 6 months"
    print(f"[State Verified] Configuration={session.state.configuration}, Location={session.state.location}, Budget={session.state.format_budget_display()}, Timeline={session.state.timeline}")

    # 4. Turn 2: Local commands
    print("\n--- Testing Local CLI Commands ---")
    _, status_out = session.handle_command("/status")
    print(status_out)
    _, state_out = session.handle_command("/state")
    print(state_out)
    _, summary_out = session.handle_command("/summary")
    print(summary_out)

    # 5. Turn 3: Requirement Change
    turn3_input = "Actually, I want a 3 BHK in Navi Mumbai and my budget is 1.2 crore."
    print(f"\nYou: {turn3_input}")
    print("Agent: ", end="", flush=True)

    turn3_chunks = []
    async for event in session.stream_turn(turn3_input):
        if event.type == AgentRuntimeEventType.TEXT_DELTA and event.text_delta:
            sys.stdout.write(event.text_delta)
            sys.stdout.flush()
            turn3_chunks.append(event.text_delta)
    print("\n")

    assert session.state.configuration == "3BHK"
    assert session.state.location == "Navi Mumbai"
    assert session.state.budget_max == 12000000.0
    print(f"[Requirement Change Verified] New Config={session.state.configuration}, New Loc={session.state.location}, New Budget={session.state.format_budget_display()}")

    # 6. Turn 4: Human Escalation
    turn4_input = "I want to speak to a human."
    print(f"\nYou: {turn4_input}")
    print("Agent: ", end="", flush=True)

    turn4_chunks = []
    async for event in session.stream_turn(turn4_input):
        if event.type == AgentRuntimeEventType.TEXT_DELTA and event.text_delta:
            sys.stdout.write(event.text_delta)
            sys.stdout.flush()
            turn4_chunks.append(event.text_delta)
    print("\n")

    assert session.state.goal == "human_escalation"
    print(f"[Escalation Verified] Goal={session.state.goal}")

    print("\n" + "=" * 60)
    print("ALL PHASE 19 LIVE CLI SCENARIOS VERIFIED SUCCESSFULLY WITH REAL GROQ LLM!")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    code = asyncio.run(run_live_verification())
    sys.exit(code)
