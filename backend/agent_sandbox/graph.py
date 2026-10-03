"""NEXUS Qualification Agent — LangGraph State Machine
Agent_Architecture_V1.md §3.2

This is the standalone sandbox version. It has NO database dependency —
all lead context is passed in as a plain dict. Once validated here,
this graph will be integrated into backend/app/services/agent_runtime/.

Graph flow (per Architecture Doc §3.2):
  START
    → deliver_disclosure      (hard-coded, never LLM)
    → qualify_turn            (LLM dialogue node)
    → check_state             (routing: human? complete? max_turns?)
        ├─► qualify_turn      (loop back if more turns needed)
        ├─► extract_and_match (all fields captured)
        ├─► graceful_conclude (max turns reached or error)
        └─► handle_human_transfer (FR-GOV-006, highest priority)
    → extract_preferences     (structured JSON extraction)
    → summarize_call          (memory summary §6)
    → END
"""

import json
from typing import Annotated, TypedDict, Literal

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from agent_sandbox.llm import get_llm
from agent_sandbox.prompts import (
    DISCLOSURE_STATEMENT,
    EXTRACTION_PROMPT,
    HUMAN_TRANSFER_CHECK,
    MEMORY_SUMMARY_PROMPT,
    build_system_prompt,
)

MAX_TURNS = 10


# ─────────────────────────────────────────────────────────────────────────────
# STATE DEFINITION — §6 Session Memory
# ─────────────────────────────────────────────────────────────────────────────
class QualificationState(TypedDict):
    # Conversation history (LangGraph handles message accumulation)
    messages: Annotated[list[BaseMessage], add_messages]
    turn_count: int

    # Lead context — injected at graph start, READ-ONLY for all nodes
    lead_name: str
    lead_stage: str
    prior_memory_summary: str | None
    existing_preferences: dict  # {budget_min, budget_max, configuration, location}

    # Extracted by LLM at call end — written only by extract_preferences node
    extracted_budget_min: float | None
    extracted_budget_max: float | None
    extracted_configuration: str | None
    extracted_location: str | None
    extracted_timeline: str | None
    extracted_objections: list[str]

    # Control flags
    disclosure_delivered: bool
    human_transfer_requested: bool
    qualification_complete: bool

    # Final results written at end of call
    outcome: str            # one of: qualification_completed, human_transferred, graceful_exit
    memory_summary: str | None


# ─────────────────────────────────────────────────────────────────────────────
# NODE 1 — DELIVER DISCLOSURE
# Architecture Doc §5.2: hard-coded, NEVER LLM-generated.
# Sets disclosure_delivered = True automatically.
# ─────────────────────────────────────────────────────────────────────────────
def deliver_disclosure(state: QualificationState) -> dict:
    """Delivers the mandatory AI disclosure statement verbatim.
    This is the first turn of every call. No LLM is invoked here."""
    return {
        "messages": [AIMessage(content=DISCLOSURE_STATEMENT)],
        "disclosure_delivered": True,
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE 2 — QUALIFY TURN (LLM dialogue)
# ─────────────────────────────────────────────────────────────────────────────
def qualify_turn(state: QualificationState) -> dict:
    """Main LLM dialogue node. Generates the next agent message based on
    the full conversation history and the layered system prompt."""
    system_prompt = build_system_prompt(
        lead_name=state["lead_name"],
        stage=state["lead_stage"],
        memory_summary=state["prior_memory_summary"],
        existing_preferences=state["existing_preferences"],
        max_turns=MAX_TURNS,
    )

    # Assemble messages: system prompt + full conversation history
    prompt_messages = [SystemMessage(content=system_prompt)] + state["messages"]

    llm = get_llm(temperature=0.4)
    response = llm.invoke(prompt_messages)

    return {
        "messages": [AIMessage(content=response.content)],
        "turn_count": state["turn_count"] + 1,
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE 3 — CHECK STATE (routing decision node)
# Runs AFTER every qualify_turn to determine next step.
# Priority: human_transfer > max_turns > qualification_complete > continue
# ─────────────────────────────────────────────────────────────────────────────
def check_state(state: QualificationState) -> dict:
    """Examines the latest human message to detect human-transfer requests.
    Updates human_transfer_requested flag. The actual routing is in the
    conditional edge function below — this node only updates state."""
    # Find the latest HumanMessage
    latest_human_msg = None
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            latest_human_msg = msg.content
            break

    if not latest_human_msg:
        return {}

    # Run the human-transfer binary classifier
    llm = get_llm(temperature=0.0)  # temperature=0 for deterministic classification
    check_prompt = HUMAN_TRANSFER_CHECK.format(message=latest_human_msg)
    result = llm.invoke([HumanMessage(content=check_prompt)])
    wants_human = result.content.strip().lower().startswith("yes")

    return {"human_transfer_requested": wants_human}


# ─────────────────────────────────────────────────────────────────────────────
# CONDITIONAL EDGE — after check_state
# Architecture Doc §3.2: HUMAN_REQUESTED is highest-priority edge.
# ─────────────────────────────────────────────────────────────────────────────
def route_after_check(
    state: QualificationState,
) -> Literal["handle_human_transfer", "graceful_conclude", "extract_preferences", "qualify_turn"]:
    """Determines the next node based on current state flags.
    Order of priority exactly as specified in Architecture Doc §3.2."""

    # PRIORITY 1 — Human transfer (FR-GOV-006: immediate, non-deferrable)
    if state["human_transfer_requested"]:
        return "handle_human_transfer"

    # PRIORITY 2 — Max turns reached
    if state["turn_count"] >= MAX_TURNS:
        return "graceful_conclude"

    # PRIORITY 3 — Check if we have enough information to proceed
    # We consider qualification sufficient if we have at least budget + config OR location
    ep = state["existing_preferences"]
    msgs = state["messages"]

    # Run a quick LLM check to see if key fields have been answered
    # We check against the FULL conversation so far
    convo_text = _format_conversation(msgs)
    llm = get_llm(temperature=0.0)
    check = llm.invoke([
        SystemMessage(content=(
            "You are an assistant. Read the conversation and answer: "
            "Have all of these been discussed: budget, configuration (flat type), and location? "
            "Reply ONLY 'yes' or 'no'."
        )),
        HumanMessage(content=convo_text),
    ])
    all_answered = check.content.strip().lower().startswith("yes")

    if all_answered or state["qualification_complete"]:
        return "extract_preferences"

    # PRIORITY 4 — Keep conversing
    return "qualify_turn"


# ─────────────────────────────────────────────────────────────────────────────
# NODE 4a — HANDLE HUMAN TRANSFER (FR-GOV-006)
# Ungated — human opt-out is ALWAYS allowed, no governance gate.
# ─────────────────────────────────────────────────────────────────────────────
def handle_human_transfer(state: QualificationState) -> dict:
    """Delivers warm transfer message and sets outcome.
    FR-GOV-006: cannot be deferred, delayed, or ignored."""
    transfer_msg = (
        "Of course! I completely understand. I'll make sure one of our human property "
        "consultants calls you back very shortly. Thank you for your time, "
        f"{state['lead_name']}! Have a great day."
    )
    return {
        "messages": [AIMessage(content=transfer_msg)],
        "outcome": "human_transferred",
        "qualification_complete": False,
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE 4b — GRACEFUL CONCLUDE (max turns or error fallback)
# ─────────────────────────────────────────────────────────────────────────────
def graceful_conclude(state: QualificationState) -> dict:
    """Politely ends the call after max turns or on error.
    Still attempts to extract whatever preferences were captured."""
    conclude_msg = (
        f"Thank you so much for your time, {state['lead_name']}! "
        "I've noted your requirements and our team will be in touch with the best matching "
        "properties for you. Have a wonderful day!"
    )
    return {
        "messages": [AIMessage(content=conclude_msg)],
        "outcome": "graceful_exit",
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE 5 — EXTRACT PREFERENCES
# Structured JSON extraction — fill-only (never overwrites existing values).
# ─────────────────────────────────────────────────────────────────────────────
def extract_preferences(state: QualificationState) -> dict:
    """Extracts structured preferences from the full conversation.
    Respects fill-only rule: only populates fields missing from existing_preferences."""
    convo_text = _format_conversation(state["messages"])

    llm = get_llm(temperature=0.0)
    extraction_prompt = EXTRACTION_PROMPT.format(conversation=convo_text)
    response = llm.invoke([HumanMessage(content=extraction_prompt)])

    try:
        # Strip any accidental markdown fences the LLM might add
        raw = response.content.strip().strip("```json").strip("```").strip()
        data = json.loads(raw)
    except json.JSONDecodeError:
        # If JSON parse fails, return empty extraction — don't crash
        data = {}

    existing = state["existing_preferences"]

    # Fill-only: only write fields that are currently None/missing
    def _fill(extracted_val, existing_val):
        return extracted_val if (extracted_val is not None and existing_val is None) else None

    budget_min = _fill(data.get("budget_min"), existing.get("budget_min"))
    budget_max = _fill(data.get("budget_max"), existing.get("budget_max"))
    configuration = _fill(data.get("configuration"), existing.get("configuration"))
    location = _fill(data.get("location"), existing.get("location"))

    # Validate configuration against allowed values
    valid_configs = {"1BHK", "2BHK", "3BHK", "Villa", "Studio"}
    if configuration and configuration not in valid_configs:
        configuration = None

    return {
        "extracted_budget_min": budget_min,
        "extracted_budget_max": budget_max,
        "extracted_configuration": configuration,
        "extracted_location": location,
        "extracted_timeline": data.get("timeline"),
        "extracted_objections": data.get("objections", []),
        "human_transfer_requested": data.get("human_transfer_requested", False),
        "qualification_complete": data.get("qualification_complete", False),
        "outcome": "qualification_completed",
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE 6 — SUMMARIZE CALL (§6 Memory Architecture)
# Generates/updates the running memory summary for future agent context.
# ─────────────────────────────────────────────────────────────────────────────
def summarize_call(state: QualificationState) -> dict:
    """Generates an LLM memory summary after the call.
    If a prior summary exists, it is folded in (running summary pattern, §6)."""
    prior = state.get("prior_memory_summary")
    prior_context = (
        f"Previous summary:\n{prior}\n\nNew call details:"
        if prior else "First interaction with this buyer."
    )

    # Preference display helpers
    bmin = state.get("extracted_budget_min") or state["existing_preferences"].get("budget_min")
    bmax = state.get("extracted_budget_max") or state["existing_preferences"].get("budget_max")
    config = state.get("extracted_configuration") or state["existing_preferences"].get("configuration")
    loc = state.get("extracted_location") or state["existing_preferences"].get("location")

    budget_str = f"₹{bmin:,.0f}–₹{bmax:,.0f}" if bmin and bmax else (f"max ₹{bmax:,.0f}" if bmax else "not captured")
    config_str = config or "not captured"
    loc_str = loc or "not captured"
    objections_str = ", ".join(state.get("extracted_objections", [])) or "none"

    summary_prompt = MEMORY_SUMMARY_PROMPT.format(
        prior_context=prior_context,
        outcome=state.get("outcome", "unknown"),
        budget=budget_str,
        config=config_str,
        location=loc_str,
        objections=objections_str,
    )

    llm = get_llm(temperature=0.3)
    response = llm.invoke([HumanMessage(content=summary_prompt)])

    return {"memory_summary": response.content.strip()}


# ─────────────────────────────────────────────────────────────────────────────
# HELPER UTILITIES
# ─────────────────────────────────────────────────────────────────────────────
def _format_conversation(messages: list[BaseMessage]) -> str:
    """Converts message list to a readable transcript for LLM context."""
    lines = []
    for msg in messages:
        if isinstance(msg, AIMessage):
            lines.append(f"NEXUS: {msg.content}")
        elif isinstance(msg, HumanMessage):
            lines.append(f"Buyer: {msg.content}")
    return "\n".join(lines)


def build_initial_state(
    lead_name: str,
    lead_stage: str = "New",
    prior_memory_summary: str | None = None,
    existing_preferences: dict | None = None,
) -> QualificationState:
    """Constructs the initial state dict for a new qualification call.
    In the sandbox, called by cli_tester.py with dummy data.
    In production, called by service.py with real MongoDB lead_doc fields.
    """
    return {
        "messages": [],
        "turn_count": 0,
        "lead_name": lead_name,
        "lead_stage": lead_stage,
        "prior_memory_summary": prior_memory_summary,
        "existing_preferences": existing_preferences or {
            "budget_min": None,
            "budget_max": None,
            "configuration": None,
            "location": None,
        },
        "extracted_budget_min": None,
        "extracted_budget_max": None,
        "extracted_configuration": None,
        "extracted_location": None,
        "extracted_timeline": None,
        "extracted_objections": [],
        "disclosure_delivered": False,
        "human_transfer_requested": False,
        "qualification_complete": False,
        "outcome": "",
        "memory_summary": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# GRAPH ASSEMBLY
# ─────────────────────────────────────────────────────────────────────────────
def _build_graph() -> StateGraph:
    graph = StateGraph(QualificationState)

    # Register all nodes
    graph.add_node("deliver_disclosure", deliver_disclosure)
    graph.add_node("qualify_turn", qualify_turn)
    graph.add_node("check_state", check_state)
    graph.add_node("handle_human_transfer", handle_human_transfer)
    graph.add_node("graceful_conclude", graceful_conclude)
    graph.add_node("extract_preferences", extract_preferences)
    graph.add_node("summarize_call", summarize_call)

    # Fixed edges
    graph.add_edge(START, "deliver_disclosure")
    graph.add_edge("deliver_disclosure", "qualify_turn")
    graph.add_edge("qualify_turn", "check_state")

    # Conditional routing after check_state
    graph.add_conditional_edges(
        "check_state",
        route_after_check,
        {
            "handle_human_transfer": "handle_human_transfer",
            "graceful_conclude": "graceful_conclude",
            "extract_preferences": "extract_preferences",
            "qualify_turn": "qualify_turn",
        },
    )

    # Convergence: all terminal paths flow through summarize_call → END
    graph.add_edge("handle_human_transfer", "summarize_call")
    graph.add_edge("graceful_conclude", "extract_preferences")
    graph.add_edge("extract_preferences", "summarize_call")
    graph.add_edge("summarize_call", END)

    return graph


# Compiled graph — import this in other modules
qualification_graph = _build_graph().compile()
