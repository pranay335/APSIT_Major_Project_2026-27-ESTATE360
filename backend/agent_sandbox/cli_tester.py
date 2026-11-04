"""NEXUS Agent CLI Tester — supervisor edition.
===============================================
Chat with the LangGraph SUPERVISOR in your terminal — no server, no frontend,
no database needed. Each message you type runs ONE supervisor cycle
(graph.step_turn): gates → NBA decision → exactly one subagent → governance.

Usage (from the backend/ directory):
    & ".venv\\Scripts\\python.exe" agent_sandbox/cli_tester.py
    & ".venv\\Scripts\\python.exe" agent_sandbox/cli_tester.py --name "Rahul Sharma"
    & ".venv\\Scripts\\python.exe" agent_sandbox/cli_tester.py --stage Qualified

Special commands during the conversation:
    /quit   — end the session
    /state  — print the current supervisor state snapshot
    /agent  — show the active subagent + last NBA action
    /help   — show available commands
"""

import argparse
import json
import sys
from pathlib import Path

# Allow running from any directory
sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_sandbox.config import MAX_TURNS
from agent_sandbox.graph import (
    build_initial_state,
    deliver_disclosure,
    extract_preferences,
    step_turn,
    summarize_call,
)

# ─────────────────────────────────────────────────────────
# ANSI colours for better readability in the terminal
# ─────────────────────────────────────────────────────────
RESET = "\033[0m"
BOLD = "\033[1m"
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
DIM = "\033[2m"
MAGENTA = "\033[95m"


def print_nexus(text: str, agent: str = ""):
    tag = f"[{agent}]" if agent else ""
    print(f"\n{CYAN}{BOLD}NEXUS{tag}:{RESET} {text}\n")


def print_system(text: str):
    print(f"{DIM}[system] {text}{RESET}")


def print_state_snapshot(state: dict):
    print(f"\n{YELLOW}{BOLD}── SUPERVISOR STATE ───────────────────────────────{RESET}")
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
    print(f"  Turns taken:      {state.get('turn_count', 0)}/{state.get('max_turns', MAX_TURNS)}")
    print(f"  Active agent:     {state.get('active_agent', '—')}")
    print(f"  Last NBA action:  {state.get('nba_action', '—')}")
    print(f"  Governance:       {state.get('governance_decision', '—')}")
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
    if state.get("property_matches"):
        print(f"\n{BOLD}  Property tool result:{RESET}")
        print(f"    {DIM}{state.get('property_matches')}{RESET}")
    if state.get("followup_draft"):
        print(f"\n{BOLD}  Follow-up draft:{RESET}")
        print(f"    {DIM}{state.get('followup_draft')}{RESET}")
    print(f"\n{BOLD}  Memory Summary (for next call):{RESET}")
    summary = state.get("memory_summary") or "Not generated"
    print(f"    {DIM}{summary}{RESET}")
    print(f"{MAGENTA}═══════════════════════════════════════════════════{RESET}\n")


def run_conversation(lead_name: str, lead_stage: str, prior_summary: str | None):
    """Interactive supervisor conversation — one step_turn per buyer message."""

    print(f"\n{BOLD}{'═' * 52}{RESET}")
    print(f"{BOLD}  NEXUS Real Estate CRM — Supervisor Sandbox Tester{RESET}")
    print(f"{BOLD}{'═' * 52}{RESET}")
    print(f"  Lead:   {GREEN}{lead_name}{RESET}")
    print(f"  Stage:  {lead_stage}")
    print(f"  Prior summary: {DIM}{prior_summary or 'None — first interaction'}{RESET}")
    print(f"\n  {DIM}Type your responses below. Commands: /quit /state /agent /help{RESET}\n")

    state = build_initial_state(
        lead_name=lead_name,
        lead_stage=lead_stage,
        prior_memory_summary=prior_summary,
    )

    # Mandatory disclosure first (hard-coded, never LLM).
    print_system("Delivering mandatory AI disclosure...")
    state.update(deliver_disclosure(state))
    print_nexus(str(state["messages"][-1].content), agent="supervisor")

    # First supervisor question (runs the stage-default subagent).
    print_system(f"Routing → {state.get('active_agent')} (stage default)")
    from agent_sandbox.subagents import NODE_FNS

    first = NODE_FNS.get(state.get("active_agent", "qualification"), NODE_FNS["qualification"])(
        state
    )
    state.update(first)
    print_nexus(str(first["messages"][-1].content), agent=state.get("active_agent", ""))

    call_ended = False
    while not call_ended:
        try:
            user_input = input(f"{GREEN}{BOLD}You:{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{DIM}[Session interrupted]{RESET}")
            break

        if not user_input:
            continue
        if user_input.lower() == "/quit":
            print_system("Session ended by user.")
            break
        elif user_input.lower() == "/state":
            print_state_snapshot(state)
            continue
        elif user_input.lower() == "/agent":
            print_system(
                f"active_agent={state.get('active_agent')} "
                f"nba_action={state.get('nba_action')} "
                f"governance={state.get('governance_decision')}"
            )
            continue
        elif user_input.lower() == "/help":
            print(f"\n  {BOLD}Commands:{RESET}")
            print("    /quit   — end the session")
            print("    /state  — show current supervisor state")
            print("    /agent  — show active subagent + NBA action")
            print("    /help   — show this help\n")
            continue

        # One supervisor cycle per buyer message.
        try:
            reply, call_ended = step_turn(state, user_input)
        except Exception as e:
            # LLM down (no key / no network): fail cleanly, keep state intact.
            print_system(f"Supervisor turn failed ({type(e).__name__}): {e}")
            print_system("Tip: set ESTATE360_GROQ_API_KEY in backend/.env")
            continue

        # Surface STOP as what it is (consent revoked), transfers as transfers.
        if state.get("stop_requested"):
            print_system("Routing → escalation (opt-out: no further agent turns)")
        elif state.get("human_transfer_requested"):
            print_system("Routing → escalation (FR-GOV-006)")
        else:
            print_system(
                f"Routing → {state.get('active_agent')} (nba={state.get('nba_action')})"
            )
        print_nexus(reply, agent=state.get("active_agent", ""))

    # Post-call: extract + summarise (§6) unless the call already ended dirty.
    if state.get("outcome"):
        print_system("Call already concluded by the supervisor.")
    else:
        print_system("Extracting preferences...")
        try:
            state.update(extract_preferences(state))
        except Exception as e:
            print_system(f"Extraction skipped ({type(e).__name__})")

    if not state.get("memory_summary"):
        print_system("Generating memory summary...")
        try:
            state.update(summarize_call(state))
        except Exception as e:
            print_system(f"Summary skipped ({type(e).__name__})")

    if not state.get("outcome"):
        state["outcome"] = "graceful_exit"
    print_final_report(state)


def main():
    parser = argparse.ArgumentParser(description="NEXUS Supervisor CLI Tester")
    parser.add_argument("--name", default="Test Lead", help="Lead name (default: 'Test Lead')")
    parser.add_argument(
        "--stage",
        default="New",
        help="Lead stage (e.g. New, Qualified, 'Site Visit Completed')",
    )
    parser.add_argument(
        "--prior-summary",
        default=None,
        help="Prior memory summary (simulates a returning lead)",
    )
    args = parser.parse_args()
    run_conversation(
        lead_name=args.name,
        lead_stage=args.stage,
        prior_summary=args.prior_summary,
    )


if __name__ == "__main__":
    main()
