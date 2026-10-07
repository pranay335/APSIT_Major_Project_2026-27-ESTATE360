"""NEXUS Agent CLI Tester
================================
Run this script to have a conversation with the NEXUS Qualification Agent
directly in your terminal — no server, no frontend, no database needed.

Usage (from the backend/ directory):
    & ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py

You can optionally pass a lead name:
    & ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py --name "Rahul Sharma"

Special commands during the conversation:
    /quit   — end the session without running the full graph
    /state  — print the current LangGraph state snapshot
    /help   — show available commands
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Allow running from any directory
sys.path.insert(0, str(Path(__file__).parent.parent))

from langchain_core.messages import HumanMessage

from agent_sandbox.graph import build_initial_state, qualification_graph

# ─────────────────────────────────────────────────────────
# ANSI colours for better readability in the terminal
# ─────────────────────────────────────────────────────────
RESET = "\033[0m"
BOLD = "\033[1m"
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
DIM = "\033[2m"
MAGENTA = "\033[95m"


def print_nexus(text: str):
    print(f"\n{CYAN}{BOLD}NEXUS:{RESET} {text}\n")


def print_system(text: str):
    print(f"{DIM}[system] {text}{RESET}")


def print_state_snapshot(state: dict):
    print(f"\n{YELLOW}{BOLD}── STATE SNAPSHOT ─────────────────────────────────{RESET}")
    ignore_keys = {"messages"}
    for k, v in state.items():
        if k not in ignore_keys:
            print(f"  {BOLD}{k}{RESET}: {json.dumps(v, default=str)}")
    msg_count = len(state.get("messages", []))
    print(f"  {BOLD}messages{RESET}: {msg_count} message(s) in history")
    print(f"{YELLOW}───────────────────────────────────────────────────{RESET}\n")


def print_final_report(state: dict):
    print(f"\n{MAGENTA}{BOLD}═══ CALL COMPLETE ══════════════════════════════════{RESET}")
    print(f"  Outcome:          {BOLD}{state.get('outcome', 'unknown')}{RESET}")
    print(f"  Turns taken:      {state.get('turn_count', 0)}/{10}")
    print(f"  Disclosure sent:  {'✓' if state.get('disclosure_delivered') else '✗'}")
    print(f"  Human transfer:   {'✓' if state.get('human_transfer_requested') else '✗'}")
    print(f"\n{BOLD}  Extracted Preferences:{RESET}")
    print(f"    Budget min:     {state.get('extracted_budget_min') or '—'}")
    print(f"    Budget max:     {state.get('extracted_budget_max') or '—'}")
    print(f"    Configuration:  {state.get('extracted_configuration') or '—'}")
    print(f"    Location:       {state.get('extracted_location') or '—'}")
    print(f"    Timeline:       {state.get('extracted_timeline') or '—'}")
    objections = state.get("extracted_objections", [])
    print(f"    Objections:     {', '.join(objections) if objections else '—'}")
    print(f"\n{BOLD}  Memory Summary (for next call):{RESET}")
    summary = state.get("memory_summary") or "Not generated"
    print(f"    {DIM}{summary}{RESET}")
    print(f"{MAGENTA}═══════════════════════════════════════════════════{RESET}\n")


async def run_conversation(lead_name: str, lead_stage: str, prior_summary: str | None):
    """Runs an interactive qualification conversation using LangGraph streaming."""

    print(f"\n{BOLD}{'═' * 52}{RESET}")
    print(f"{BOLD}  NEXUS Real Estate CRM — Agent Sandbox Tester{RESET}")
    print(f"{BOLD}{'═' * 52}{RESET}")
    print(f"  Lead:   {GREEN}{lead_name}{RESET}")
    print(f"  Stage:  {lead_stage}")
    print(f"  Prior summary: {DIM}{prior_summary or 'None — first interaction'}{RESET}")
    print(f"\n  {DIM}Type your responses below. Special commands: /quit /state /help{RESET}\n")

    # Build initial state
    state = build_initial_state(
        lead_name=lead_name,
        lead_stage=lead_stage,
        prior_memory_summary=prior_summary,
    )

    # ── STEP 1: Run the disclosure node only ──────────────────────────────
    print_system("Delivering mandatory AI disclosure...")
    current_state = state.copy()

    # Stream through the graph turn by turn using a config checkpoint
    config = {"configurable": {"thread_id": f"sandbox_{lead_name.replace(' ', '_')}"}}

    # We use invoke for each user message to simulate a real-time conversation
    # The graph loops internally; we break it into human-in-the-loop steps.

    # First, deliver the disclosure (runs until the first qualify_turn output)
    # We'll simulate this by interrupting after deliver_disclosure.

    # For the sandbox, run the FULL graph at once with simulated user messages.
    # A more realistic approach would use LangGraph interrupts (checkpointing).
    # For now we collect user input between turns manually.

    print_system("Starting call... (the agent will open with the disclosure)\n")

    # ── Interactive conversation loop ────────────────────────────────────────
    # We manually manage turns: agent speaks first (disclosure + first question),
    # then alternate with user input.

    # Use the streaming interface to get per-node updates
    conversation_messages = []
    final_state = state.copy()
    call_ended = False

    # Kick off with disclosure only by running to first AI turn
    from langchain_core.messages import AIMessage
    from agent_sandbox.graph import (
        deliver_disclosure,
        qualify_turn,
        check_state,
        route_after_check,
        handle_human_transfer,
        graceful_conclude,
        extract_preferences,
        summarize_call,
        _format_conversation,
    )
    from agent_sandbox.prompts import build_system_prompt
    from agent_sandbox.llm import get_llm

    # Manual step-through for interactive I/O
    # Node: deliver_disclosure
    result = deliver_disclosure(final_state)
    final_state.update(result)
    for msg in result.get("messages", []):
        print_nexus(msg.content)

    # Node: qualify_turn (first question)
    result = qualify_turn(final_state)
    final_state.update(result)
    for msg in result.get("messages", []):
        print_nexus(msg.content)

    # Conversation loop
    while not call_ended:
        # Get user input
        try:
            user_input = input(f"{GREEN}{BOLD}You:{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{DIM}[Session interrupted]{RESET}")
            break

        if not user_input:
            continue

        # Handle special commands
        if user_input.lower() == "/quit":
            print_system("Session ended by user.")
            break
        elif user_input.lower() == "/state":
            print_state_snapshot(final_state)
            continue
        elif user_input.lower() == "/help":
            print(f"\n  {BOLD}Commands:{RESET}")
            print("    /quit   — end the session")
            print("    /state  — show current agent state")
            print("    /help   — show this help\n")
            continue

        # Add user message to state
        human_msg = HumanMessage(content=user_input)
        final_state["messages"] = final_state.get("messages", []) + [human_msg]

        # Node: check_state (classifies the user message)
        result = check_state(final_state)
        final_state.update(result)

        # Routing decision
        next_node = route_after_check(final_state)
        print_system(f"Routing → {next_node}")

        if next_node == "handle_human_transfer":
            result = handle_human_transfer(final_state)
            final_state.update(result)
            for msg in result.get("messages", []):
                print_nexus(msg.content)
            call_ended = True

        elif next_node == "graceful_conclude":
            result = graceful_conclude(final_state)
            final_state.update(result)
            for msg in result.get("messages", []):
                print_nexus(msg.content)
            # Still extract what we have
            result = extract_preferences(final_state)
            final_state.update(result)
            call_ended = True

        elif next_node == "extract_preferences":
            print_system("All key fields captured — extracting preferences...")
            result = extract_preferences(final_state)
            final_state.update(result)

            # Let agent present a summary to the buyer before ending
            close_msg = (
                f"Wonderful! Based on our conversation, I've noted your requirements. "
                f"Our team will match these with the best available properties and get "
                f"back to you shortly. Thank you, {lead_name}!"
            )
            from langchain_core.messages import AIMessage as AI
            final_state["messages"] = final_state.get("messages", []) + [AI(content=close_msg)]
            print_nexus(close_msg)
            call_ended = True

        elif next_node == "qualify_turn":
            # Continue the conversation
            result = qualify_turn(final_state)
            final_state.update(result)
            for msg in result.get("messages", []):
                print_nexus(msg.content)

            # Check if max turns reached after this turn
            if final_state["turn_count"] >= 10:
                print_system("Max turns reached — concluding gracefully.")
                result = graceful_conclude(final_state)
                final_state.update(result)
                for msg in result.get("messages", []):
                    print_nexus(msg.content)
                result = extract_preferences(final_state)
                final_state.update(result)
                call_ended = True

    # ── Post-call: generate memory summary ──────────────────────────────────
    if final_state.get("outcome"):
        print_system("Generating memory summary...")
        result = summarize_call(final_state)
        final_state.update(result)

    # Print final report
    print_final_report(final_state)


def main():
    parser = argparse.ArgumentParser(description="NEXUS Agent CLI Tester")
    parser.add_argument("--name", default="Test Lead", help="Lead name (default: 'Test Lead')")
    parser.add_argument(
        "--stage",
        default="New",
        choices=["New", "AttemptedContact", "Connected"],
        help="Lead stage",
    )
    parser.add_argument(
        "--prior-summary",
        default=None,
        help="Prior memory summary (simulates a returning lead)",
    )
    args = parser.parse_args()

    asyncio.run(run_conversation(
        lead_name=args.name,
        lead_stage=args.stage,
        prior_summary=args.prior_summary,
    ))


if __name__ == "__main__":
    main()
