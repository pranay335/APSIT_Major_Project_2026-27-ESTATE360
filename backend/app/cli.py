"""Estate360 Production-Faithful CLI Voice Agent Simulator.
Phase 19 — Interactive CLI transport adapter for the Estate360 conversational voice pipeline.

Architecture Path:
  CLI Adapter
     ↓
  AgentRuntime (DefaultAgentRuntime)
     ↓
  Orchestrator (AgentOrchestrator)
     ↓
  Agents (Qualification, PropertySearch, PropertyRecommendation, SiteVisit, HumanEscalation)
     ↓
  Tools / Services
     ↓
  IntelligenceProvider (GroqIntelligenceProvider)
     ↓
  Real Groq LLM

Security:
  NEVER logs, prints, or exposes the Groq API key or any authorization secrets.
"""
import asyncio
from datetime import datetime, timezone
import os
import sys
from typing import Any, AsyncIterator
import uuid

# Ensure stdout and stderr support UTF-8 (e.g. Rupee symbol ₹) on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from langchain_core.messages import AIMessage, HumanMessage

from app.core.config import settings
from app.services.agent_runtime.orchestrator import detect_turn_goal
from app.services.agent_runtime.runtime import (
    AgentRuntime,
    AgentRuntimeEvent,
    AgentRuntimeEventType,
    AgentRuntimeRequest,
    get_agent_runtime,
)
from app.services.lead.schemas import LeadStage
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import (
    IntelligenceProvider,
    create_intelligence_provider,
)
from app.services.voice.memory import ConversationMemoryService
from app.services.voice.prompts import DISCLOSURE_STATEMENT
from app.services.voice.state import (
    ConversationState,
    apply_state_patch,
    detect_requirement_change,
    extract_slots_from_text,
    get_next_question_target,
)


class CLISession:
    """Encapsulates a single interactive CLI conversational voice session.

    Reuses the exact same runtime boundary, state management, context builder,
    and agent orchestrator as the production voice pipeline.
    """

    def __init__(
        self,
        session_id: str | None = None,
        lead_id: str | None = None,
        provider: IntelligenceProvider | None = None,
        runtime: AgentRuntime | None = None,
        memory_service: ConversationMemoryService | None = None,
    ):
        self.session_id = session_id or f"cli_{uuid.uuid4().hex[:10]}"
        self.lead_id = lead_id

        # Real Groq intelligence provider by default
        self.provider = provider or create_intelligence_provider(temperature=0.3)
        self.runtime = runtime or get_agent_runtime(provider=self.provider)
        self.context_manager = ContextManager(max_recent_turns=6)
        self.memory_service = memory_service or ConversationMemoryService()

        # Authoritative state and history
        self.state = ConversationState(session_id=self.session_id, lead_id=self.lead_id)
        self.messages: list[Any] = []
        self.transcript: list[dict[str, Any]] = []

        # Current generation tracking for cancellation support
        self.current_gen_id: int = 0
        self.active_turn_task: asyncio.Task | None = None

    def deliver_disclosure(self) -> str:
        """Delivers the mandatory initial AI disclosure verbatim."""
        self.state.disclosure_confirmed = True
        self.messages.append(AIMessage(content=DISCLOSURE_STATEMENT))
        self.transcript.append({
            "role": "assistant",
            "text": DISCLOSURE_STATEMENT,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        self.state.last_assistant_response = DISCLOSURE_STATEMENT
        return DISCLOSURE_STATEMENT

    async def stream_turn(
        self,
        user_utterance: str,
        gen_id: int | None = None,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Pipelined turn execution streaming typed events through the AgentRuntime boundary."""
        if gen_id is None:
            self.current_gen_id += 1
            gen_id = self.current_gen_id
        else:
            self.current_gen_id = gen_id

        text = user_utterance.strip()
        self.state.last_user_utterance = text

        # 1. Deterministic slot extraction (authoritative)
        patch = extract_slots_from_text(text)
        apply_state_patch(self.state, patch)

        # 2. Check for requirement change / re-search
        if detect_requirement_change(text, self.state):
            self.state.invalidate_for_requirement_change()
            if hasattr(self.runtime, "orchestrator") and getattr(self.runtime, "orchestrator"):
                self.runtime.orchestrator._last_handoff = None

        # 3. Determine next question target & ledger
        next_target = get_next_question_target(self.state)
        self.state.current_question = next_target
        if next_target:
            self.state.question_ledger.record_question_asked(
                next_target, self.state.turn_count
            )

        # 4. ContextManager builds structured context
        conv_context = self.context_manager.build_context(
            state=self.state,
            recent_messages=self.messages,
            current_user_utterance=text,
        )

        # 5. Detect turn goal: escalation, requirement change, or qualified lead goals take precedence
        detected_goal = detect_turn_goal(text, self.state, current_goal=self.state.goal)
        if detected_goal in ("human_escalation", "site_visit", "property_search") or self.state.stage == LeadStage.QUALIFIED:
            active_goal = detected_goal
        else:
            active_goal = next_target or "qualification"

        if detected_goal == "human_escalation":
            self.state.goal = "human_escalation"

        # 6. Build normalized request envelope
        req_meta: dict[str, Any] = {}
        if self.state.selected_property_id:
            req_meta["selected_property_id"] = self.state.selected_property_id
            req_meta["property_id"] = self.state.selected_property_id

        runtime_req = AgentRuntimeRequest(
            session_id=self.session_id,
            turn_id=self.state.turn_count,
            lead_id=self.lead_id,
            user_utterance=text,
            conversation_context=conv_context,
            conversation_state=self.state,
            current_goal=active_goal,
            metadata=req_meta,
        )

        # Record user turn
        self.messages.append(HumanMessage(content=text))
        self.transcript.append({
            "role": "user",
            "text": text,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        full_reply_parts: list[str] = []

        start_turn_count = self.state.turn_count

        try:
            async for event in self.runtime.run(runtime_req):
                # Verify generation freshness (logical cancellation guard)
                if gen_id != self.current_gen_id:
                    break

                if event.type == AgentRuntimeEventType.TEXT_DELTA:
                    if event.text_delta:
                        full_reply_parts.append(event.text_delta)
                    yield event

                elif event.type == AgentRuntimeEventType.FINAL:
                    if event.payload and isinstance(event.payload, dict):
                        if "handoff" in event.payload:
                            handoff = event.payload["handoff"]
                            to_agent = handoff.get("to_agent")
                            if to_agent:
                                self.state.goal = to_agent
                        if "selected_property_id" in event.payload:
                            self.state.selected_property_id = event.payload["selected_property_id"]
                        if event.payload.get("type") == "SITE_VISIT_BOOKED":
                            self.state.site_visit_status = "booked"
                        elif event.payload.get("type") == "SITE_VISIT_CANCELLED":
                            self.state.site_visit_status = "cancelled"
                    yield event

                elif event.type == AgentRuntimeEventType.TRANSFER_REQUEST:
                    self.state.goal = "human_escalation"
                    yield event

                elif event.type == AgentRuntimeEventType.ERROR:
                    yield event

            # If generation was cancelled mid-stream, discard reply and do not commit
            if gen_id != self.current_gen_id:
                return

            full_reply = "".join(full_reply_parts).strip()
            if full_reply:
                self.messages.append(AIMessage(content=full_reply))
                self.state.last_assistant_response = full_reply
                if self.state.turn_count == start_turn_count:
                    self.state.turn_count += 1
                self.transcript.append({
                    "role": "assistant",
                    "text": full_reply,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })

                # Asynchronously update memory summary if turn interval matches
                if (
                    self.state.turn_count > 0
                    and self.state.turn_count % self.memory_service.summary_interval_turns == 0
                ):
                    try:
                        asyncio.create_task(
                            self.memory_service.update_session_memory(
                                session_id=self.session_id,
                                state=self.state,
                                turns=list(self.transcript),
                                outcome="in_progress",
                                lead_id=self.lead_id,
                            )
                        )
                    except Exception:
                        pass

        except asyncio.CancelledError:
            # Clean logical cancellation
            raise

    async def execute_turn(self, user_utterance: str, gen_id: int | None = None) -> str:
        """Executes a single conversational turn and returns the full assistant reply string."""
        reply_parts: list[str] = []
        async for event in self.stream_turn(user_utterance, gen_id=gen_id):
            if event.type == AgentRuntimeEventType.TEXT_DELTA and event.text_delta:
                reply_parts.append(event.text_delta)
        return "".join(reply_parts).strip()

    def handle_command(self, cmd: str) -> tuple[bool, str]:
        """Handles local CLI control commands without sending them to the LLM.

        Returns (should_quit, output_message).
        """
        cleaned = cmd.strip().lower()

        if cleaned in ("/quit", "/exit"):
            return True, "Ending Estate360 conversation session. Goodbye!"

        elif cleaned == "/help":
            help_text = (
                "--- Estate360 CLI Commands ---\n"
                "  /help    - Show this help message\n"
                "  /status  - Show active session status, stage, and current agent\n"
                "  /state   - Show authoritative structured conversation state\n"
                "  /summary - Show durable conversation summary\n"
                "  /quit    - Exit the conversation session\n"
                "------------------------------"
            )
            return False, help_text

        elif cleaned == "/status":
            current_agent = "unknown"
            if hasattr(self.runtime, "orchestrator") and getattr(self.runtime, "orchestrator"):
                current_agent = self.runtime.orchestrator.current_agent_id

            status_lines = [
                "--- Active Session Status ---",
                f"Session ID:           {self.session_id}",
                f"Lead ID:              {self.lead_id or 'none'}",
                f"Turn Count:           {self.state.turn_count}",
                f"Lead Stage:           {getattr(self.state.stage, 'value', str(self.state.stage))}",
                f"Active Goal:          {self.state.goal}",
                f"Current Agent:        {current_agent}",
                f"Disclosure Confirmed: {self.state.disclosure_confirmed}",
                "----------------------------",
            ]
            return False, "\n".join(status_lines)

        elif cleaned == "/state":
            stage_str = getattr(self.state.stage, "value", str(self.state.stage))
            state_lines = [
                "=== Authoritative Structured State ===",
                f"Configuration:        {self.state.configuration or 'none'}",
                f"Location:             {self.state.location or 'none'}",
                f"Budget (Display):     {self.state.format_budget_display()}",
                f"Budget Min:           {f'₹{self.state.budget_min:,.0f}' if self.state.budget_min else 'none'}",
                f"Budget Max:           {f'₹{self.state.budget_max:,.0f}' if self.state.budget_max else 'none'}",
                f"Timeline:             {self.state.timeline or 'none'}",
                f"Stage:                {stage_str}",
                f"Goal:                 {self.state.goal}",
                f"Next Question Target: {self.state.current_question or 'none'}",
                f"Selected Property:    {self.state.selected_property_id or 'none'}",
                f"Site Visit Status:    {self.state.site_visit_status or 'none'}",
                f"Visit Pending Confirm:{self.state.site_visit_confirmation_pending}",
                f"Requirements Changed: {self.state.requirements_changed}",
                "=======================================",
            ]
            return False, "\n".join(state_lines)

        elif cleaned == "/summary":
            summary = self.state.conversation_summary
            if not summary:
                summary = "(No durable summary generated yet)"
            return False, f"=== Conversation Summary ===\n{summary}\n============================"

        return False, f"Unknown command: '{cmd}'. Type /help for available commands."


def print_startup_banner() -> None:
    """Displays the standardized Phase 19 CLI banner."""
    model = getattr(settings, "estate360_groq_model", "qwen/qwen3.8-27b")
    print("=" * 60)
    print("ESTATE360 CLI VOICE AGENT")
    print("=" * 60)
    print("MODE: REAL")
    print("PROVIDER: Groq via IntelligenceProvider")
    print(f"MODEL: {model}")
    print("=" * 60)
    print("Type your message or use commands: /help, /status, /state, /summary, /quit\n")


async def run_cli() -> None:
    """Main interactive REPL loop for the Estate360 CLI Voice Agent."""
    # Verify Groq LLM configuration before starting
    has_key = bool(settings.estate360_groq_api_key or os.environ.get("GROQ_API_KEY"))
    if not has_key:
        print("ERROR: Groq API key is not configured. Set ESTATE360_GROQ_API_KEY or GROQ_API_KEY in .env.")
        print("Do NOT run in mock mode when real integration is required.")
        sys.exit(1)

    print_startup_banner()

    session = CLISession()

    # Deliver mandatory initial AI disclosure statement
    disclosure = session.deliver_disclosure()
    print(f"Agent: {disclosure}\n")

    loop = asyncio.get_running_loop()

    while True:
        try:
            # Read user input asynchronously from stdin
            user_input = await loop.run_in_executor(None, lambda: input("You: "))
        except (EOFError, KeyboardInterrupt):
            print("\nExiting Estate360 CLI Voice Agent. Goodbye!")
            break

        cleaned = user_input.strip()
        if not cleaned:
            continue

        # Intercept local CLI commands
        if cleaned.startswith("/"):
            should_quit, response = session.handle_command(cleaned)
            print(f"\n{response}\n")
            if should_quit:
                break
            continue

        # Process conversational turn through the AgentRuntime boundary
        print("Agent: ", end="", flush=True)
        try:
            async for event in session.stream_turn(cleaned):
                if event.type == AgentRuntimeEventType.TEXT_DELTA:
                    if event.text_delta:
                        sys.stdout.write(event.text_delta)
                        sys.stdout.flush()
                elif event.type == AgentRuntimeEventType.ERROR:
                    sys.stdout.write(f"\n[Error: {event.text}]")
                    sys.stdout.flush()

            print("\n")

        except asyncio.CancelledError:
            print("\n[Turn cancelled]\n")
        except Exception as e:
            err_msg = str(e)
            if settings.estate360_groq_api_key and settings.estate360_groq_api_key in err_msg:
                err_msg = err_msg.replace(settings.estate360_groq_api_key, "[REDACTED]")
            print(f"\n[System Error: {err_msg}]\n")


def main() -> None:
    """Entry point for running the CLI simulator directly."""
    try:
        asyncio.run(run_cli())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
