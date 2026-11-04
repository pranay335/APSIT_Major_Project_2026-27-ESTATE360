"""Sandbox Subagents — Agent_Architecture_V1.md §2.

Each specialised agent is a LangGraph node function over the shared
SupervisorState (defined in graph.py):
  qualification → property → site_visit → quotation → followup → escalation

Behaviour mirrors the production agents in
app/services/agent_runtime/agents/ (qualification, property_search,
property_recommendation, site_visit, human_escalation) plus the
visit_agent / quotation_agent / followup services — but built ONLY with
LangChain/LangGraph primitives + the sandbox tool registry (tools.py).

Rules enforced here:
  - LLM does language work only; CODE makes every state-changing decision.
  - Subagents never invent inventory/prices (grounded in tool output).
  - Escalation is unconditional and immediate (FR-GOV-006).
"""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from agent_sandbox.llm import get_llm, strip_thinking
from agent_sandbox.prompts import build_agent_prompt
from agent_sandbox.tools import TOOL_MAP

# agent_id → definition (mirrors AgentDefinition in agent_runtime/models.py)
DEFINITIONS = {
    "qualification": {
        "agent_id": "qualification",
        "name": "Lead Qualification Agent",
        "goals": ["qualify"],
        "tools": ["retrieve_rag_context", "lookup_property_matches"],
    },
    "property": {
        "agent_id": "property",
        "name": "Property Search & Recommendation Agent",
        "goals": ["property_search"],
        "tools": ["lookup_property_matches", "retrieve_rag_context"],
    },
    "site_visit": {
        "agent_id": "site_visit",
        "name": "Site Visit Scheduling Agent",
        "goals": ["schedule_site_visit"],
        "tools": ["describe_site_visit_slots"],
    },
    "quotation": {
        "agent_id": "quotation",
        "name": "Quotation Agent",
        "goals": ["prepare_quotation"],
        "tools": ["describe_quotation_policy"],
    },
    "followup": {
        "agent_id": "followup",
        "name": "Follow-up & Re-engagement Agent",
        "goals": ["followup"],
        "tools": ["draft_followup_message"],
    },
    "escalation": {
        "agent_id": "escalation",
        "name": "Human Escalation Agent",
        "goals": ["escalate_to_human"],
        "tools": ["request_human_escalation"],
    },
}

# §3.2 allowed handoffs (supervisor enforces; subagents never self-route).
ALLOWED_TRANSITIONS = {
    "qualification": ["property", "followup", "escalation"],
    "property": ["site_visit", "followup", "escalation"],
    "site_visit": ["quotation", "followup", "escalation"],
    "quotation": ["followup", "escalation"],
    "followup": ["qualification", "escalation"],
    "escalation": [],
}


def _base_kwargs(state: dict) -> dict:
    return {
        "lead_name": state.get("lead_name", "there"),
        "stage": state.get("lead_stage", "New"),
        "memory_summary": state.get("prior_memory_summary"),
        "existing_preferences": state.get("existing_preferences", {}),
        "max_turns": state.get("max_turns", 10),
        "rag_context": state.get("rag_context", ""),
    }


# Maximum reason → act → observe iterations per turn (bounds cost/latency).
REACT_MAX_ITERS = 3


def _react_turn(
    state: dict,
    agent: str,
    tool_names: list[str],
    system_prompt: str,
    temperature: float,
) -> str:
    """ReAct loop: the LLM reasons, calls tools itself, observes results.

    Falls back to a plain single-shot reply if tool-calling is unavailable
    or errors — the turn never fails because of the loop.
    """
    history = list(state.get("messages", [])[-10:])
    tools = [TOOL_MAP[name] for name in tool_names if name in TOOL_MAP]
    base_llm = get_llm(temperature=temperature)
    try:
        model = base_llm.bind_tools(tools) if tools else base_llm
    except Exception:
        model = base_llm

    messages: list = [SystemMessage(content=system_prompt)] + history
    try:
        for _ in range(REACT_MAX_ITERS):
            response = model.invoke(messages)
            messages.append(response)
            calls = list(getattr(response, "tool_calls", None) or [])
            if not calls:
                text = strip_thinking(str(response.content)).strip()
                if text:
                    return text
                break  # empty text: drop to the forced final answer below
            for call in calls:
                fn = TOOL_MAP.get(call.get("name", ""))
                args = call.get("args", {}) or {}
                if fn is None:
                    result = f"Unknown tool {call.get('name')!r} — do not invent its output."
                else:
                    try:
                        result = str(fn.invoke(args))
                    except Exception as e:
                        result = f"TOOL_ERROR ({type(e).__name__}) — tell the buyer honestly and continue."
                messages.append(ToolMessage(content=result, tool_call_id=call.get("id", "")))
        # Iteration budget spent (or empty text): force a direct final answer
        # with the SAME bound model — an unbound model chokes on tool_call history.
        final = model.invoke(
            messages
            + [HumanMessage(content="You have enough information. Reply to the buyer directly now. Do not call any more tools.")]
        )
        text = strip_thinking(str(final.content)).strip()
        if text:
            return text
    except Exception:
        pass
    # Guaranteed non-empty fallbacks: plain single-shot over clean history,
    # then a deterministic clarification line (the turn never returns empty).
    try:
        fallback = base_llm.invoke(messages[:1] + history)
        text = strip_thinking(str(fallback.content)).strip()
        if text:
            return text
    except Exception:
        pass
    return "Thanks for sharing that — could you tell me a little more about what you're looking for?"


def _dialogue_turn(state: dict, agent: str, voice_style: bool = False, temperature: float = 0.3) -> dict:
    """One LLM dialogue turn for a subagent. Returns a state update dict."""
    system_prompt = build_agent_prompt(agent=agent, voice_style=voice_style, **_base_kwargs(state))
    history = state.get("messages", [])[-10:]
    llm = get_llm(temperature=temperature)
    response = llm.invoke([SystemMessage(content=system_prompt)] + list(history))
    reply = strip_thinking(str(response.content)).strip()
    return {
        "messages": [AIMessage(content=reply)],
        "turn_count": int(state.get("turn_count", 0)) + 1,
        "active_agent": agent,
    }


def qualification_turn(state: dict, voice_style: bool = False) -> dict:
    """Qualification Agent — ReAct dialogue: reasons, calls RAG/inventory
    tools itself, observes results, then replies (max 3 tool iterations).

    Temperature 0.6 for natural phrasing; classifiers/extraction stay at 0.
    """
    system_prompt = build_agent_prompt(
        agent="qualification", voice_style=voice_style, **_base_kwargs(state)
    )
    reply = _react_turn(
        state,
        agent="qualification",
        tool_names=["retrieve_rag_context", "lookup_property_matches"],
        system_prompt=system_prompt,
        temperature=0.6,
    )
    return {
        "messages": [AIMessage(content=reply)],
        "turn_count": int(state.get("turn_count", 0)) + 1,
        "active_agent": "qualification",
    }


def property_turn(state: dict, voice_style: bool = False) -> dict:
    """Property Search & Recommendation — code pre-fetches deterministic matches
    (grounding guarantee: the LLM can never present unlisted inventory), then a
    ReAct loop lets it re-query itself (e.g. buyer asks "anything cheaper?")."""
    prefs = state.get("existing_preferences", {}) or {}
    latest_human = next(
        (m.content for m in reversed(state.get("messages", [])) if isinstance(m, HumanMessage)),
        "",
    )
    if latest_human:
        low = latest_human.lower()
        for cfg in ("1bhk", "2bhk", "3bhk", "villa", "studio"):
            if cfg in low and not prefs.get("configuration"):
                prefs = {**prefs, "configuration": cfg.upper()}
                break
    try:
        matches = TOOL_MAP["lookup_property_matches"].invoke(
            {
                "configuration": prefs.get("configuration") or "",
                "budget_min": prefs.get("budget_min") or 0,
                "budget_max": prefs.get("budget_max") or 0,
                "location": prefs.get("location") or "",
            }
        )
    except Exception as e:
        matches = f"LIVE_INVENTORY_UNAVAILABLE detail={type(e).__name__}"
    grounded_state = {**state, "rag_context": str(matches)}
    system_prompt = build_agent_prompt(
        agent="property", voice_style=voice_style, **_base_kwargs(grounded_state)
    )
    reply = _react_turn(
        grounded_state,
        agent="property",
        tool_names=["lookup_property_matches", "retrieve_rag_context"],
        system_prompt=system_prompt,
        temperature=0.5,
    )
    return {
        "messages": [AIMessage(content=reply)],
        "turn_count": int(state.get("turn_count", 0)) + 1,
        "active_agent": "property",
        "rag_context": str(matches),
        "property_matches": str(matches),
    }


def site_visit_turn(state: dict, voice_style: bool = False) -> dict:
    """Site Visit Agent — negotiates day + time; booking needs confirmation."""
    try:
        policy = TOOL_MAP["describe_site_visit_slots"].invoke({})
    except Exception:
        policy = ""
    state = {**state, "rag_context": str(policy)}
    update = _dialogue_turn(state, "site_visit", voice_style)
    update["rag_context"] = str(policy)
    return update


def quotation_turn(state: dict, voice_style: bool = False) -> dict:
    """Quotation Agent — collects inputs; NEVER states prices (code-owned)."""
    try:
        policy = TOOL_MAP["describe_quotation_policy"].invoke({})
    except Exception:
        policy = ""
    state = {**state, "rag_context": str(policy)}
    update = _dialogue_turn(state, "quotation", voice_style)
    update["rag_context"] = str(policy)
    return update


def followup_turn(state: dict, voice_style: bool = False) -> dict:
    """Follow-up Agent — code-guarded draft; LLM only phrases the context."""
    try:
        draft = TOOL_MAP["draft_followup_message"].invoke(
            {
                "lead_name": state.get("lead_name", "there"),
                "context": (state.get("prior_memory_summary") or "")[:200],
            }
        )
    except Exception:
        draft = "Hi, just checking in on your property search. Reply STOP to opt out."
    system_prompt = build_agent_prompt(agent="followup", voice_style=voice_style, **_base_kwargs(state))
    llm = get_llm(temperature=0.3)
    response = llm.invoke(
        [
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"Draft to phrase (keep meaning, <=55 words, keep opt-out): {draft}"),
        ]
    )
    reply = strip_thinking(str(response.content)).strip() or str(draft)
    return {
        "messages": [AIMessage(content=reply)],
        "turn_count": int(state.get("turn_count", 0)) + 1,
        "active_agent": "followup",
        "followup_draft": reply,
    }


def escalation_turn(state: dict) -> dict:
    """Human Escalation Agent — warm transfer message, no LLM needed.

    Uses a fixed template + the structured escalation intent (FR-GOV-006:
    never deferred, never LLM-gated).
    """
    latest_human = next(
        (m.content for m in reversed(state.get("messages", [])) if isinstance(m, HumanMessage)),
        "",
    )
    low = (latest_human or "").lower()
    if any(w in low for w in ("discount", "negotiat", "cheaper", "price", "bargain")):
        reason = "negotiation"
    elif any(w in low for w in ("angry", "frustrat", "useless", "terrible", "stop repeating")):
        reason = "frustration"
    elif any(w in low for w in ("legal", "court", "rera", "lawyer", "stamp duty", "title")):
        reason = "complex_query"
    else:
        reason = "customer_requested_human"
    try:
        TOOL_MAP["request_human_escalation"].invoke(
            {"reason": reason, "summary": (latest_human or "")[:200]}
        )
    except Exception:
        pass
    transfer_msg = (
        "Of course! I completely understand. I'll make sure one of our human property "
        f"consultants calls you back very shortly. Thank you for your time, "
        f"{state.get('lead_name', 'there')}! Have a great day."
    )
    return {
        "messages": [AIMessage(content=transfer_msg)],
        "active_agent": "escalation",
        "outcome": "human_transferred",
        "qualification_complete": False,
        "escalation_reason": reason,
    }


# Node-name → function (wired by graph.py; voice_style injected per channel).
NODE_FNS = {
    "qualification": qualification_turn,
    "property": property_turn,
    "site_visit": site_visit_turn,
    "quotation": quotation_turn,
    "followup": followup_turn,
    "escalation": escalation_turn,
}
