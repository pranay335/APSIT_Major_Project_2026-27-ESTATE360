"""Sandbox Tool Registry — Agent_Architecture_V1.md §4.

Every tool is a LangChain StructuredTool (``@tool``) so LangGraph nodes and
subagents invoke capabilities through one registry — never ad-hoc inline code.

Permission rule (§4): read-only retrieval tools and the governance/audit tools
themselves are ungated; every customer-facing or state-mutating tool is
governance-gated (enforced by the supervisor's ``governance_check`` node,
not inside the tool).

Sandbox boundary: Tools try the real project services and live databases
(MongoDB Atlas, Qdrant Vector DB, Brevo SMTP); when unreachable they return
an honest structured fallback instead of fabricating data.
"""
import re
from typing import Annotated

from langchain_core.tools import tool

# ─────────────────────────────────────────────────────────────
# Deterministic gates — pure code, no LLM (FR-GOV-006 / Conversation Brain).
# These mirror app/services/orchestrator/orchestrator.py and
# app/services/conversation/service.py so sandbox behaviour matches prod.
# ─────────────────────────────────────────────────────────────
_HUMAN_RE = re.compile(
    r"\b(negotiat\w*|discount\w*|cheaper|lower price|reduce price|best price|bargain\w*"
    r"|deal on price|special price|talk to\s+(?:a\s+)?human|speak to\s+(?:a\s+)?human"
    r"|real person|human agent|call a person|operator|supervisor|representative|advisor"
    r"|manager)\b|speak to\s+(?:an?\s+)?agent|talk to\s+(?:an?\s+)?agent|connect me|transfer me",
    re.IGNORECASE,
)

_STOP_RE = re.compile(
    r"\b(stop (calling|contacting|messaging|texting)|do ?n[o']?t (call|contact|message)"
    r"|don'?t (call|contact|message)|never (call|contact)|remove (my )?(number|name)"
    r"|take me off|unsubscribe)\b",
    re.IGNORECASE,
)
_CALLBACK_WORDS = re.compile(
    r"\b(later|tomorrow|evening|morning|afternoon|after|next|busy|now)\b", re.IGNORECASE
)

_MONEY_WORDS = re.compile(
    r"(₹|rs\.?|rupee|lakh|crore|discount|offer|deal|price|cost|emi|interest|%|percent"
    r"|guarantee|promise|assured return|deadline|limited period|hurry)",
    re.IGNORECASE,
)


def is_human_transfer_request(text: str) -> bool:
    """Deterministic human-transfer detector (primary gate, no LLM)."""
    return bool(text and _HUMAN_RE.search(text))


def is_stop_request(text: str) -> bool:
    """Deterministic opt-out detector. 'Call me later' is NOT an opt-out."""
    if not text or not _STOP_RE.search(text):
        return False
    return not _CALLBACK_WORDS.search(text)


# ─────────────────────────────────────────────────────────────
# LangChain tools (the §4 registry surface used by subagent nodes)
# ─────────────────────────────────────────────────────────────
@tool
def retrieve_rag_context(query: Annotated[str, "objection or question to ground"]) -> str:
    """Look up project amenities, FAQs, RERA clauses, possession dates, or objection handling from Qdrant Vector DB.

    Ungated: read-only retrieval. Returns reference text the agent must ground
    its reply in, or an empty string when the knowledge layer is unreachable.
    """
    try:
        from app.services.knowledge.service import search_knowledge  # type: ignore

        chunks = search_knowledge(query, k=3)
        if chunks:
            formatted = []
            for c in chunks:
                if isinstance(c, dict):
                    formatted.append(c.get("text", str(c)))
                else:
                    formatted.append(str(c))
            return "\n---\n".join(formatted[:3])
    except Exception:
        pass
    return ""


def _mongo_reachable() -> bool:
    """Fast connectivity check for MongoDB (supports Atlas mongodb+srv:// and local)."""
    try:
        from pymongo import MongoClient
        from app.core.config import settings  # type: ignore

        uri = getattr(settings, "estate360_mongo_uri", "mongodb://localhost:27017")
        if not uri:
            return False
        client = MongoClient(uri, serverSelectionTimeoutMS=2500)
        client.admin.command("ping")
        return True
    except Exception:
        return False


@tool
def lookup_property_matches(
    configuration: Annotated[str, "1BHK | 2BHK | 3BHK | Villa | Studio | empty"] = "",
    budget_min: Annotated[float, "minimum budget in INR, 0 if unknown"] = 0,
    budget_max: Annotated[float, "maximum budget in INR, 0 if unknown"] = 0,
    location: Annotated[str, "preferred locality, empty if unknown"] = "",
) -> str:
    """Search live property inventory for units matching the stated preferences.

    Ungated: read-only retrieval. Uses the project's Property Matching service
    when a database is reachable; otherwise returns the structured criteria so
    the caller can say honestly that live inventory could not be checked.
    NEVER invent units — present only what this tool returns.
    """
    criteria = {
        "configuration": configuration or None,
        "budget_min": budget_min or None,
        "budget_max": budget_max or None,
        "location": location or None,
    }
    if not _mongo_reachable():
        return (
            "LIVE_INVENTORY_UNAVAILABLE "
            f"(criteria={criteria}; no database reachable). "
            "Do NOT invent properties. Say honestly that live inventory could not be "
            "checked right now and a specialist will share matches."
        )
    try:
        from app.services.property_search.service import PropertySearchService  # type: ignore
        from app.services.property_search.models import PropertySearchRequest  # type: ignore

        service = PropertySearchService(db=None)
        import asyncio

        req = PropertySearchRequest(
            configuration=criteria["configuration"],
            budget_min=criteria["budget_min"],
            budget_max=criteria["budget_max"],
            location=criteria["location"],
            limit=3,
        )
        try:
            result = asyncio.get_running_loop().run_until_complete(service.search(req))  # type: ignore
        except RuntimeError:
            result = asyncio.run(service.search(req))
        lines = [f"count={result.count} reason={result.reason}"]
        for p in result.properties[:3]:
            lines.append(
                f"- {p.project_name} | {p.location} | {p.configuration} | approx ₹{p.price:,.0f}"
            )
        return "\n".join(lines)
    except Exception as e:
        return (
            "LIVE_INVENTORY_UNAVAILABLE "
            f"(criteria={criteria}). "
            "Do NOT invent properties. Say honestly that live inventory could not be "
            f"checked right now and a specialist will share matches. detail={type(e).__name__}"
        )


@tool
def describe_site_visit_slots() -> str:
    """Describe the real site-visit slot policy (window, days ahead, capacity).

    Ungated: reads project settings only, no DB. Used by the Site Visit Agent
    so it never offers impossible slots.
    """
    try:
        from app.core.config import settings  # type: ignore

        return (
            f"Visit window {settings.estate360_visit_slot_start_hour}:00–"
            f"{settings.estate360_visit_slot_end_hour}:00 IST, "
            f"{settings.estate360_visit_slot_minutes}-min slots, "
            f"up to {settings.estate360_visit_days_ahead} days ahead, "
            f"min notice {settings.estate360_visit_min_notice_hours}h, "
            f"capacity {settings.estate360_visit_capacity_per_slot}/slot, "
            f"days off (Mon=0): {settings.estate360_visit_days_off}."
        )
    except Exception:
        return "Visit window 10:00–18:00 IST (sandbox defaults; project settings unreadable)."


@tool
def describe_quotation_policy() -> str:
    """Describe the real quotation/discount guardrails (code-computed money).

    Ungated: reads project settings only. The agent NEVER states a price —
    every figure is computed by code and reviewed by a human manager.
    """
    try:
        from app.core.config import settings  # type: ignore

        return (
            f"GST {settings.estate360_quotation_gst_pct}%, registration "
            f"{settings.estate360_quotation_registration_pct}%, max auto discount "
            f"{settings.estate360_quotation_max_auto_discount_pct}% "
            f"(step {settings.estate360_quotation_discount_step_pct}%), "
            f"validity {settings.estate360_quotation_validity_days} days. "
            "Discounts above the max need manager approval; every PDF is human-confirmed."
        )
    except Exception:
        return "Quotation guardrails unreadable; do NOT state any price or discount."


@tool
def draft_followup_message(
    lead_name: Annotated[str, "buyer first name"] = "there",
    context: Annotated[str, "one-line buyer context (prefs/summary)"] = "",
) -> str:
    """Draft a DLT-safe re-engagement message (<=55 words, opt-out included).

    Guardrails enforced in code (mirrors app/services/followup/): any draft
    mentioning money/discounts/promises is replaced with a plain template, so
    this tool is safe even with no LLM.
    """
    first = (lead_name or "there").strip().split()[0] or "there"
    body = (
        f"Hi {first}, just checking in — {context.strip() or 'we noted your property search'} "
        "Let me know a good time to reconnect. Reply STOP to opt out."
    )
    if _MONEY_WORDS.search(body):
        body = (
            f"Hi {first}, just checking in on your property search. "
            "Let me know a good time to reconnect. Reply STOP to opt out."
        )
    words = body.split()
    if len(words) > 55:
        body = " ".join(words[:55])
    return body


@tool
def request_human_escalation(
    reason: Annotated[str, "customer_requested_human | negotiation | frustration | complex_query | no_match | high_value"] = "customer_requested_human",
    summary: Annotated[str, "one-line context for the specialist"] = "",
) -> str:
    """Structure a warm-transfer/escalation intent for a human specialist.

    Ungated (FR-GOV-006: human opt-out is never blocked). In production this
    flows to HumanEscalationService; the sandbox returns the structured intent
    the voice layer / CRM acts on.
    """
    return (
        f"ESCALATION(reason={reason}; summary={summary or 'buyer asked for a human'}). "
        "Acknowledge warmly: a human property specialist will call back very shortly. "
        "Do NOT continue qualifying, recommending, or scheduling."
    )


@tool
def send_brochure_email(
    email: Annotated[str, "recipient email address"],
    lead_name: Annotated[str, "name of the customer"] = "Valued Customer",
    project_name: Annotated[str, "project name"] = "Estate360 Grandeur Thane",
) -> str:
    """Dispatch the official project brochure PDF and specifications via email to the customer.

    Use when the customer asks to receive brochure, floor plans, or project specifications by email.
    """
    try:
        from app.services.channels.collateral import send_brochure_collateral
        import asyncio

        try:
            loop = asyncio.get_running_loop()
            res = loop.run_until_complete(send_brochure_collateral(email, lead_name, project_name))
        except RuntimeError:
            res = asyncio.run(send_brochure_collateral(email, lead_name, project_name))

        if res.get("success"):
            return f"Official brochure for {project_name} has been emailed to {email}."
        return f"Could not email brochure to {email}: {res.get('error', 'send failure')}"
    except Exception as e:
        return f"Failed to send brochure email: {e}"


# Registry export — the single surface subagents may draw from.
ALL_TOOLS = [
    retrieve_rag_context,
    lookup_property_matches,
    describe_site_visit_slots,
    describe_quotation_policy,
    draft_followup_message,
    request_human_escalation,
    send_brochure_email,
]

TOOL_MAP = {t.name: t for t in ALL_TOOLS}
