"""NEXUS Supervisor Agent — LangGraph State Machine (sandbox_supervisor_v1).
Agent_Architecture_V1.md §3.1 (top-level runtime graph) + §3.2 (qualification detail).

This sandbox graph is the agentic core: a CENTRAL SUPERVISOR (not a worker)
that per cycle loads customer state, makes an NBA decision from a CLOSED SET,
dispatches exactly ONE specialised subagent (subagents.py), and routes every
subagent through a single mandatory GOVERNANCE_CHECK before any tool result is
used — the LangGraph-level implementation of the Vision Document invariant.

Graph flow (§3.1):
  START
    → deliver_disclosure     (hard-coded, never LLM)
    → load_customer_state    (deterministic normalisation, no LLM)
    → nba_decision           (LLM closed-set choice + deterministic pre/post-filter)
    → check_state            (deterministic gates: human-transfer / opt-out, no LLM)
    → supervisor_route       (PURE conditional: no LLM calls here, ever)
        ├─► qualification | property | site_visit | quotation | followup
        │       → governance_check → gov_route (PURE) → execute_tool → nba_decision
        │                                                   (halt → graceful_conclude)
        ├─► escalation       (FR-GOV-006, highest priority) → summarize_call → END
        ├─► graceful_conclude (max turns / halt) → extract_preferences ─┐
        └─► extract_preferences (nba=no_action) ────────────────────────┤
                              → summarize_call → update_memory → END ───┘

Interactive channels (cli_tester, voice_server) drive ONE supervisor cycle per
caller message via step_turn() instead of running the compiled graph end to end.
"""
import json
import re
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from agent_sandbox.config import MAX_TURNS
from agent_sandbox.llm import get_classifier_llm, get_llm, strip_thinking
from agent_sandbox.prompts import (
    DISCLOSURE_STATEMENT,
    EXTRACTION_PROMPT,
    HUMAN_TRANSFER_CHECK,
    MEMORY_SUMMARY_PROMPT,
    NBA_ACTIONS,
    STAGE_TO_AGENT,
    STAGE_TO_NBA,
    build_router_prompt,
    build_system_prompt,
)
from agent_sandbox.subagents import NODE_FNS
from agent_sandbox.tools import is_human_transfer_request, is_stop_request

# ─────────────────────────────────────────────────────────────────────────────
# STATE DEFINITION — §6 Session Memory (superset; subagents share this schema)
# ─────────────────────────────────────────────────────────────────────────────
class QualificationState(TypedDict, total=False):
    # Conversation history (LangGraph handles message accumulation)
    messages: Annotated[list[BaseMessage], add_messages]
    turn_count: int
    max_turns: int
    voice_style: bool  # True on the voice channel (short spoken replies)

    # Lead context — injected at start, READ-ONLY for all nodes
    lead_name: str
    lead_stage: str
    prior_memory_summary: str | None
    existing_preferences: dict  # {budget_min, budget_max, configuration, location}

    # Supervisor fields (§3.1)
    active_agent: str  # qualification | property | site_visit | quotation | followup | escalation
    nba_action: str  # closed set NBA_ACTIONS
    rag_context: str
    property_matches: str
    followup_draft: str
    escalation_reason: str | None
    pending_tool: str | None
    governance_decision: str  # allowed | allowed_ungated | halted_opt_out | halted_no_consent

    # Extracted by LLM at call end — written only by extract_preferences node
    extracted_budget_min: float | None
    extracted_budget_max: float | None
    extracted_configuration: str | None
    extracted_location: str | None
    extracted_timeline: str | None
    extracted_objections: list[str]

    # Control flags (set ONLY by deterministic code — never by LLM output)
    disclosure_delivered: bool
    human_transfer_requested: bool
    stop_requested: bool
    qualification_complete: bool

    # Final results written at end of call
    outcome: str  # qualification_completed | human_transferred | opted_out | graceful_exit
    memory_summary: str | None


# ─────────────────────────────────────────────────────────────────────────────
# NODE — DELIVER DISCLOSURE (§5.2: hard-coded, NEVER LLM-generated)
# ─────────────────────────────────────────────────────────────────────────────
def deliver_disclosure(state: QualificationState) -> dict:
    """Delivers the mandatory AI disclosure statement verbatim."""
    if state.get("disclosure_delivered"):
        return {}
    return {
        "messages": [AIMessage(content=DISCLOSURE_STATEMENT)],
        "disclosure_delivered": True,
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE — LOAD CUSTOMER STATE (§3.1: deterministic pre-filter, no LLM)
# ─────────────────────────────────────────────────────────────────────────────
def load_customer_state(state: QualificationState) -> dict:
    """Normalises stage, picks the stage-default subagent, ensures prefs shape."""
    stage = str(state.get("lead_stage", "New") or "New")
    default_agent = STAGE_TO_AGENT.get(stage.strip().lower(), "qualification")
    prefs = dict(state.get("existing_preferences", {}) or {})
    for key in ("budget_min", "budget_max", "configuration", "location"):
        prefs.setdefault(key, None)
    return {
        "lead_stage": stage,
        "active_agent": state.get("active_agent") or default_agent,
        "existing_preferences": prefs,
        "max_turns": int(state.get("max_turns", 0) or MAX_TURNS),
        "nba_action": state.get("nba_action") or STAGE_TO_NBA.get(stage.strip().lower(), "qualify"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# NODE — QUALIFY TURN (delegates to the Qualification subagent)
# Kept under its historic name so cli/voice callers keep working.
# ─────────────────────────────────────────────────────────────────────────────
def qualify_turn(state: QualificationState) -> dict:
    """One Qualification-subagent dialogue turn (LLM language work only)."""
    return NODE_FNS["qualification"](state, voice_style=bool(state.get("voice_style")))


def property_node(state: QualificationState) -> dict:
    return NODE_FNS["property"](state, voice_style=bool(state.get("voice_style")))


def site_visit_node(state: QualificationState) -> dict:
    return NODE_FNS["site_visit"](state, voice_style=bool(state.get("voice_style")))


def quotation_node(state: QualificationState) -> dict:
    return NODE_FNS["quotation"](state, voice_style=bool(state.get("voice_style")))


def followup_node(state: QualificationState) -> dict:
    return NODE_FNS["followup"](state, voice_style=bool(state.get("voice_style")))


def escalation_node(state: QualificationState) -> dict:
    return NODE_FNS["escalation"](state)


# ─────────────────────────────────────────────────────────────────────────────
# NODE — NBA DECISION (§3.3 hybrid: deterministic pre-filter + LLM closed-set)
# Nodes MAY call the LLM — only conditional-edge functions must stay pure.
# ─────────────────────────────────────────────────────────────────────────────
def nba_decision(state: QualificationState) -> dict:
    """Selects the next action from the closed NBA set.

    1. Deterministic pre-filter: max turns / human / stop short-circuit (no LLM).
    2. LLM reasoning step over the closed set only.
    3. Post-filter: unknown tokens fall back to the stage default (never free text).
    """
    stage = str(state.get("lead_stage", "New"))
    stage_key = stage.strip().lower()
    fallback = STAGE_TO_NBA.get(stage_key, "qualify")

    if state.get("human_transfer_requested") or state.get("stop_requested"):
        return {"nba_action": "escalate_to_human"}
    if int(state.get("turn_count", 0)) >= int(state.get("max_turns", MAX_TURNS)):
        return {"nba_action": "no_action"}

    try:
        prompt = build_router_prompt(
            lead_name=state.get("lead_name", "there"),
            stage=stage,
            memory_summary=state.get("prior_memory_summary"),
            existing_preferences=state.get("existing_preferences", {}),
            turn_count=int(state.get("turn_count", 0)),
            max_turns=int(state.get("max_turns", MAX_TURNS)),
            conversation=_format_conversation(state.get("messages", [])),
        )
        llm = get_classifier_llm()
        result = llm.invoke([HumanMessage(content=prompt)])
        choice = strip_thinking(str(result.content)).strip().lower().split()[0].strip(".,:\"'")
        if choice in NBA_ACTIONS:
            return {"nba_action": choice}
    except Exception:
        pass
    return {"nba_action": fallback}


# ─────────────────────────────────────────────────────────────────────────────
# NODE — CHECK STATE (deterministic gates; LLM classifier is fallback only)
# FR-GOV-006: the human-transfer gate must work even if the model is down.
# ─────────────────────────────────────────────────────────────────────────────
def check_state(state: QualificationState) -> dict:
    """Sets human_transfer_requested / stop_requested from the latest buyer msg.

    Primary: deterministic regex (mirrors orchestrator + conversation brain).
    Fallback: one LLM binary classification ONLY if regex says nothing.
    """
    latest_human_msg = None
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            latest_human_msg = str(msg.content)
            break
    if not latest_human_msg:
        return {}

    if is_stop_request(latest_human_msg):
        return {"stop_requested": True, "human_transfer_requested": True}
    if is_human_transfer_request(latest_human_msg):
        return {"human_transfer_requested": True}

    # LLM fallback (never the primary gate).
    try:
        llm = get_classifier_llm()
        check_prompt = HUMAN_TRANSFER_CHECK.format(message=latest_human_msg)
        result = llm.invoke([HumanMessage(content=check_prompt)])
        wants_human = strip_thinking(str(result.content)).strip().lower().startswith("yes")
        return {"human_transfer_requested": bool(wants_human)}
    except Exception:
        return {"human_transfer_requested": False}


# ─────────────────────────────────────────────────────────────────────────────
# PURE ROUTERS — no LLM calls, no side effects (LangGraph requirement)
# ─────────────────────────────────────────────────────────────────────────────
_NBA_TO_NODE = {
    "qualify": "qualification",
    "property_search": "property",
    "schedule_site_visit": "site_visit",
    "prepare_quotation": "quotation",
    "followup": "followup",
    "escalate_to_human": "escalation",
    "no_action": "extract_preferences",
}


def supervisor_route(
    state: QualificationState,
) -> Literal[
    "qualification", "property", "site_visit", "quotation", "followup",
    "escalation", "graceful_conclude", "extract_preferences",
]:
    """Routes after check_state. Priority: human/stop > max_turns > NBA choice."""
    if state.get("human_transfer_requested") or state.get("stop_requested"):
        return "escalation"
    if int(state.get("turn_count", 0)) >= int(state.get("max_turns", MAX_TURNS)):
        return "graceful_conclude"
    return _NBA_TO_NODE.get(state.get("nba_action", "qualify"), "qualification")  # type: ignore[return-value]


def route_after_check(
    state: QualificationState,
) -> Literal["escalation", "graceful_conclude", "extract_preferences", "qualification"]:
    """Backward-compatible router (pre-supervisor shape). Pure: flags only."""
    if state.get("human_transfer_requested") or state.get("stop_requested"):
        return "escalation"
    if int(state.get("turn_count", 0)) >= int(state.get("max_turns", MAX_TURNS)):
        return "graceful_conclude"
    if state.get("qualification_complete"):
        return "extract_preferences"
    return "qualification"


def gov_route(state: QualificationState) -> Literal["escalation", "graceful_conclude", "execute_tool"]:
    """Routes after governance_check. Pure: flags only.

    Allowed turns flow through EXECUTE_TOOL (dispatches any parked tool
    request, no-op when none) before the next NBA cycle — §3.1 ordering:
    every tool runs only after the governance checkpoint.
    """
    if state.get("stop_requested"):
        return "graceful_conclude"
    if state.get("human_transfer_requested"):
        return "escalation"
    if int(state.get("turn_count", 0)) >= int(state.get("max_turns", MAX_TURNS)):
        return "graceful_conclude"
    return "execute_tool"


# ─────────────────────────────────────────────────────────────────────────────
# NODE — GOVERNANCE CHECK (§3.1: single mandatory checkpoint, deterministic)
# Production writes an audit row via governance.service.evaluate (needs Mongo);
# the sandbox records the same decision in-state and NEVER lets a flagged
# action continue to tool execution.
# ─────────────────────────────────────────────────────────────────────────────
def governance_check(state: QualificationState) -> dict:
    """Allow / halt the pending subagent result. Deterministic, no LLM."""
    if state.get("stop_requested"):
        # Opt-out: revoke further agent turns (prod: revoke call consent, Lost).
        return {"governance_decision": "halted_opt_out"}
    if state.get("human_transfer_requested"):
        # Ungated per §4: human opt-out is never blocked.
        return {"governance_decision": "allowed_ungated"}
    return {"governance_decision": "allowed"}


# ─────────────────────────────────────────────────────────────────────────────
# NODE — EXECUTE TOOL (§3.1: runs only after governance_check allowed)
# Subagent node functions already invoked their read-only tools inline; this
# node dispatches anything parked in state["pending_tool"] (voice/CLI flows).
# ─────────────────────────────────────────────────────────────────────────────
def execute_tool(state: QualificationState) -> dict:
    """Dispatches a parked tool request. No-op when none is pending."""
    from agent_sandbox.tools import TOOL_MAP as _tools

    pending = state.get("pending_tool")
    if not pending:
        return {}
    if state.get("governance_decision", "allowed").startswith("halted"):
        return {"pending_tool": None}  # LOG_AND_HALT: never retry a halted action
    fn = _tools.get(pending)
    if fn is None:
        return {"pending_tool": None}
    try:
        result = fn.invoke({})
        return {"pending_tool": None, "rag_context": str(result)}
    except Exception:
        return {"pending_tool": None}


# ─────────────────────────────────────────────────────────────────────────────
# NODE — HANDLE HUMAN TRANSFER (FR-GOV-006: ungated, immediate)
# ─────────────────────────────────────────────────────────────────────────────
def handle_human_transfer(state: QualificationState) -> dict:
    """Warm-transfer path used by the compiled graph (interactive flows use
    escalation_node directly). FR-GOV-006: cannot be deferred or ignored."""
    update = escalation_node(state)
    if state.get("stop_requested"):
        update["outcome"] = "opted_out"
        update["escalation_reason"] = "opt_out"
    return update


# ─────────────────────────────────────────────────────────────────────────────
# NODE — GRACEFUL CONCLUDE (max turns or halt fallback)
# ─────────────────────────────────────────────────────────────────────────────
def graceful_conclude(state: QualificationState) -> dict:
    """Politely ends the call. Still attempts extraction of captured prefs."""
    if state.get("stop_requested"):
        conclude_msg = (
            "I'm sorry to have bothered you. I've noted that you don't want to be "
            "contacted, and we won't call again. Take care."
        )
        return {"messages": [AIMessage(content=conclude_msg)], "outcome": "opted_out"}
    conclude_msg = (
        f"Thank you so much for your time, {state.get('lead_name', 'there')}! "
        "I've noted your requirements and our team will be in touch with the best matching "
        "properties for you. Have a wonderful day!"
    )
    return {
        "messages": [AIMessage(content=conclude_msg)],
        "outcome": "graceful_exit",
    }


# ─────────────────────────────────────────────────────────────────────────────
# JSON fence helper (fixes the old .strip("```json") char-strip bug)
# ─────────────────────────────────────────────────────────────────────────────
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def _strip_fences(text: str) -> str:
    text = (text or "").strip()
    m = _FENCE_RE.search(text)
    if m:
        return m.group(1).strip()
    return text


# ─────────────────────────────────────────────────────────────────────────────
# NODE — EXTRACT PREFERENCES (structured JSON, fill-only, never overwrites)
# ─────────────────────────────────────────────────────────────────────────────
def extract_preferences(state: QualificationState) -> dict:
    """Extracts structured preferences from the full conversation.

    Fill-only: only populates fields missing from existing_preferences.
    Preserves an already-set terminal outcome (graceful_exit/opt_out win)."""
    convo_text = _format_conversation(state.get("messages", []))

    llm = get_llm(temperature=0.0)
    extraction_prompt = EXTRACTION_PROMPT.format(conversation=convo_text)
    try:
        response = llm.invoke([HumanMessage(content=extraction_prompt)])
        data = json.loads(_strip_fences(strip_thinking(str(response.content))))
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}  # never crash the call on an extraction failure

    existing = state.get("existing_preferences", {}) or {}

    def _fill(extracted_val, existing_val):
        return extracted_val if (extracted_val is not None and existing_val is None) else None

    budget_min = _fill(data.get("budget_min"), existing.get("budget_min"))
    budget_max = _fill(data.get("budget_max"), existing.get("budget_max"))
    configuration = _fill(data.get("configuration"), existing.get("configuration"))
    location = _fill(data.get("location"), existing.get("location"))

    valid_configs = {"1BHK", "2BHK", "3BHK", "Villa", "Studio"}
    if configuration and configuration not in valid_configs:
        configuration = None

    update: dict = {
        "extracted_budget_min": budget_min,
        "extracted_budget_max": budget_max,
        "extracted_configuration": configuration,
        "extracted_location": location,
        "extracted_timeline": data.get("timeline"),
        "extracted_objections": data.get("objections", []) or [],
        "human_transfer_requested": bool(
            state.get("human_transfer_requested") or data.get("human_transfer_requested", False)
        ),
        "qualification_complete": bool(data.get("qualification_complete", False)),
    }
    if not state.get("outcome"):
        update["outcome"] = "qualification_completed"
    return update


# ─────────────────────────────────────────────────────────────────────────────
# NODE — SUMMARIZE CALL (§6 Memory Architecture: running summary fold-in)
# ─────────────────────────────────────────────────────────────────────────────
def summarize_call(state: QualificationState) -> dict:
    """Generates the LLM memory summary, folding in any prior summary."""
    prior = state.get("prior_memory_summary")
    prior_context = (
        f"Previous summary:\n{prior}\n\nNew call details:"
        if prior else "First interaction with this buyer."
    )

    prefs = state.get("existing_preferences", {}) or {}
    bmin = state.get("extracted_budget_min") or prefs.get("budget_min")
    bmax = state.get("extracted_budget_max") or prefs.get("budget_max")
    config = state.get("extracted_configuration") or prefs.get("configuration")
    loc = state.get("extracted_location") or prefs.get("location")

    budget_str = f"₹{bmin:,.0f}–₹{bmax:,.0f}" if bmin and bmax else (f"max ₹{bmax:,.0f}" if bmax else "not captured")
    config_str = config or "not captured"
    loc_str = loc or "not captured"
    objections_str = ", ".join(state.get("extracted_objections", []) or []) or "none"

    summary_prompt = MEMORY_SUMMARY_PROMPT.format(
        prior_context=prior_context,
        outcome=state.get("outcome", "unknown"),
        budget=budget_str,
        config=config_str,
        location=loc_str,
        objections=objections_str,
    )

    try:
        llm = get_llm(temperature=0.3)
        response = llm.invoke([HumanMessage(content=summary_prompt)])
        return {"memory_summary": strip_thinking(str(response.content)).strip()}
    except Exception:
        return {"memory_summary": None}


# ─────────────────────────────────────────────────────────────────────────────
# NODE — UPDATE MEMORY & EMIT (§3.1 terminal bookkeeping)
# ─────────────────────────────────────────────────────────────────────────────
def update_memory(state: QualificationState) -> dict:
    """Terminal bookkeeping: freezes the outcome for the CRM write-back."""
    return {"outcome": state.get("outcome") or "graceful_exit"}


# ─────────────────────────────────────────────────────────────────────────────
# HELPER UTILITIES
# ─────────────────────────────────────────────────────────────────────────────
def _format_conversation(messages: list[BaseMessage]) -> str:
    """Converts message list to a readable transcript for LLM context."""
    lines = []
    for msg in messages or []:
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
    """Constructs the initial supervisor state for a new call."""
    return {
        "messages": [],
        "turn_count": 0,
        "max_turns": MAX_TURNS,
        "voice_style": False,
        "lead_name": lead_name,
        "lead_stage": lead_stage,
        "prior_memory_summary": prior_memory_summary,
        "existing_preferences": existing_preferences or {
            "budget_min": None,
            "budget_max": None,
            "configuration": None,
            "location": None,
        },
        "active_agent": STAGE_TO_AGENT.get(lead_stage.strip().lower(), "qualification"),
        "nba_action": STAGE_TO_NBA.get(lead_stage.strip().lower(), "qualify"),
        "rag_context": "",
        "property_matches": "",
        "followup_draft": "",
        "escalation_reason": None,
        "pending_tool": None,
        "governance_decision": "",
        "extracted_budget_min": None,
        "extracted_budget_max": None,
        "extracted_configuration": None,
        "extracted_location": None,
        "extracted_timeline": None,
        "extracted_objections": [],
        "disclosure_delivered": False,
        "human_transfer_requested": False,
        "stop_requested": False,
        "qualification_complete": False,
        "outcome": "",
        "memory_summary": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# INTERACTIVE TURN — one supervisor cycle per caller message.
# Used by cli_tester.py and voice_server.py (no compiled-graph run needed).
# Returns (reply_text, call_ended).
# ─────────────────────────────────────────────────────────────────────────────
def step_turn(state: QualificationState, user_text: str) -> tuple[str, bool]:
    """Runs a single supervisor cycle: human msg → gates → ONE subagent turn.

    Mutates `state` in place (message history, flags, counters) so voice/CLI
    callers keep one long-lived state dict per call.
    """
    state["messages"] = list(state.get("messages", [])) + [HumanMessage(content=user_text)]

    gate = check_state(state)
    state.update(gate)  # type: ignore[typeddict-item]

    if state.get("stop_requested"):
        update = handle_human_transfer(state)
        state.update(update)  # type: ignore[typeddict-item]
        state.update(governance_check(state))  # type: ignore[typeddict-item]
        reply = str(update["messages"][-1].content)
        return reply, True

    if state.get("human_transfer_requested"):
        update = escalation_node(state)
        state.update(update)  # type: ignore[typeddict-item]
        state.update(governance_check(state))  # type: ignore[typeddict-item]
        reply = str(update["messages"][-1].content)
        return reply, True

    if int(state.get("turn_count", 0)) >= int(state.get("max_turns", MAX_TURNS)):
        update = graceful_conclude(state)
        state.update(update)  # type: ignore[typeddict-item]
        update = extract_preferences(state)
        state.update(update)  # type: ignore[typeddict-item]
        reply = str(state["messages"][-1].content)
        return reply, True

    nba = nba_decision(state)
    state.update(nba)  # type: ignore[typeddict-item]
    node = _NBA_TO_NODE.get(state.get("nba_action", "qualify"), "qualification")

    if node == "extract_preferences":
        update = extract_preferences(state)
        state.update(update)  # type: ignore[typeddict-item]
        summary_msg = (
            f"Wonderful! Based on our conversation, I've noted your requirements. "
            f"Our team will match these with the best available properties and get "
            f"back to you shortly. Thank you, {state.get('lead_name', 'there')}!"
        )
        state["messages"] = list(state["messages"]) + [AIMessage(content=summary_msg)]
        state.update(governance_check(state))  # type: ignore[typeddict-item]
        return summary_msg, True

    agent_update = NODE_FNS[node](state, voice_style=bool(state.get("voice_style")))
    state.update(agent_update)  # type: ignore[typeddict-item]
    state.update(governance_check(state))  # type: ignore[typeddict-item]
    reply = str(agent_update["messages"][-1].content)

    if int(state.get("turn_count", 0)) >= int(state.get("max_turns", MAX_TURNS)):
        end_update = graceful_conclude(state)
        state.update(end_update)  # type: ignore[typeddict-item]
        reply = str(end_update["messages"][-1].content)
        return reply, True
    return reply, False


# ─────────────────────────────────────────────────────────────────────────────
# GRAPH ASSEMBLY — supervisor (§3.1) with subagent nodes (§2)
# ─────────────────────────────────────────────────────────────────────────────
def _build_graph() -> StateGraph:
    graph = StateGraph(QualificationState)

    graph.add_node("deliver_disclosure", deliver_disclosure)
    graph.add_node("load_customer_state", load_customer_state)
    graph.add_node("nba_decision", nba_decision)
    graph.add_node("check_state", check_state)
    graph.add_node("qualification", qualify_turn)
    graph.add_node("property", property_node)
    graph.add_node("site_visit", site_visit_node)
    graph.add_node("quotation", quotation_node)
    graph.add_node("followup", followup_node)
    graph.add_node("escalation", handle_human_transfer)
    graph.add_node("governance_check", governance_check)
    graph.add_node("execute_tool", execute_tool)
    graph.add_node("graceful_conclude", graceful_conclude)
    graph.add_node("extract_preferences", extract_preferences)
    graph.add_node("summarize_call", summarize_call)
    graph.add_node("update_memory", update_memory)

    graph.add_edge(START, "deliver_disclosure")
    graph.add_edge("deliver_disclosure", "load_customer_state")
    graph.add_edge("load_customer_state", "nba_decision")
    graph.add_edge("nba_decision", "check_state")

    graph.add_conditional_edges(
        "check_state",
        supervisor_route,
        {
            "qualification": "qualification",
            "property": "property",
            "site_visit": "site_visit",
            "quotation": "quotation",
            "followup": "followup",
            "escalation": "escalation",
            "graceful_conclude": "graceful_conclude",
            "extract_preferences": "extract_preferences",
        },
    )

    for agent_node in ("qualification", "property", "site_visit", "quotation", "followup"):
        graph.add_edge(agent_node, "governance_check")
    graph.add_edge("escalation", "summarize_call")

    graph.add_conditional_edges(
        "governance_check",
        gov_route,
        {
            "escalation": "escalation",
            "graceful_conclude": "graceful_conclude",
            "execute_tool": "execute_tool",
        },
    )
    # Post-gate tool dispatch, then the next NBA cycle (§3.1 ordering).
    graph.add_edge("execute_tool", "nba_decision")

    graph.add_edge("graceful_conclude", "extract_preferences")
    graph.add_edge("extract_preferences", "summarize_call")
    graph.add_edge("summarize_call", "update_memory")
    graph.add_edge("update_memory", END)

    return graph


# Compiled supervisor graph — import this in other modules.
qualification_graph = _build_graph().compile()
# Alias under the architecture-doc name.
supervisor_graph = qualification_graph
