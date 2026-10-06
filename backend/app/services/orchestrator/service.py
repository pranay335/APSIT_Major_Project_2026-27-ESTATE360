"""Orchestrator — decides the next action for a lead; never does specialist
work itself.

The decision is deterministic (stage + facts on the lead/deal), the same
"deterministic pre-filter" the architecture puts before any LLM step — and
because the legal moves are fully determined by those facts, no model is
needed to choose among them. Language work (the conversation, extraction) is
delegated to the specialists that need it.

Rules the orchestrator enforces:
  * exactly one action per call, from the closed `Action` set;
  * every outbound action is checked against governance first — a DRY RUN
    here (pure rule functions, no audit row), the real audited check runs
    when the specialist actually acts;
  * it only auto-executes what is safe without a person (matching inventory,
    opening a governed qualification conversation); sending quotations,
    booking and scheduling stay with people, per the human-in-the-loop rules.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.service import attach_matched_units
from app.services.conversation.service import (
    ConversationActiveError,
    GovernanceBlockedError,
    start_conversation,
)
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.governance.mock_registries import MOCK_DNC_REGISTRY
from app.services.governance.rules import check_calling_hours, check_consent, check_dnc
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead
from app.services.orchestrator.schemas import (
    Action,
    Agent,
    GovernanceCheck,
    NextAction,
    RunResult,
    RunStatus,
)

_PREFERENCE_FIELDS = ("budget_min", "budget_max", "configuration_preference", "location_preference")

# action -> (specialist, can the orchestrator run it itself, is that specialist built)
_ROUTING: dict[Action, tuple[Agent, bool, bool]] = {
    Action.QUALIFY: (Agent.QUALIFICATION, True, True),
    Action.MATCH_PROPERTIES: (Agent.PROPERTY_MATCHING, True, True),
    Action.SCHEDULE_SITE_VISIT: (Agent.SITE_VISIT, False, True),
    Action.RECORD_VISIT_OUTCOME: (Agent.SITE_VISIT, False, True),
    Action.SEND_QUOTATION: (Agent.QUOTATION, False, True),
    Action.ESCALATE_TO_MANAGER: (Agent.HUMAN, False, True),
    Action.AWAIT_BUYER_APPROVAL: (Agent.HUMAN, False, True),
    Action.CREATE_BOOKING: (Agent.HUMAN, False, True),
    Action.COLLECT_PAYMENT: (Agent.HUMAN, False, True),
    Action.FOLLOW_UP: (Agent.FOLLOW_UP, False, False),
    Action.NO_ACTION: (Agent.NONE, False, True),
}

# Actions that contact the lead by phone — these go through the governance dry run.
_OUTBOUND_CALL_ACTIONS = {Action.QUALIFY}


def choose_action(ctx: dict) -> tuple[Action, str]:
    """Pure policy: facts in, (action, reason) out. No I/O."""
    stage: LeadStage = ctx["stage"]

    if stage in (LeadStage.WON, LeadStage.LOST):
        return Action.NO_ACTION, f"Lead is {stage.value} — nothing further to do."

    if stage in (LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED, LeadStage.CONTACTED):
        why = {
            LeadStage.NEW: "New lead that nobody has spoken to yet — start the qualification conversation.",
            LeadStage.CONTACT_ATTEMPTED: "A contact was attempted but there was no real conversation — try the qualification conversation again.",
            LeadStage.CONTACTED: "Contacted but not yet qualified — finish capturing budget, configuration and location.",
        }[stage]
        return Action.QUALIFY, why

    if stage == LeadStage.NURTURING:
        return Action.FOLLOW_UP, "Lead is in Nurturing — re-engage them at the right time and on a consented channel."

    if stage == LeadStage.QUALIFIED:
        if ctx["has_deal"] and not ctx["deal_has_units"]:
            if ctx["has_preference"] and ctx["match_count"] > 0:
                return Action.MATCH_PROPERTIES, f"{ctx['match_count']} unit(s) fit this lead's preferences but none are attached to the deal yet."
            if not ctx["has_preference"]:
                return Action.QUALIFY, "Qualified without any captured preferences — run another conversation to learn what they want."
            return Action.NO_ACTION, "No available inventory fits the preferences yet — wait for new inventory or revisit the preferences."
        return Action.SCHEDULE_SITE_VISIT, "Qualified with a shortlist ready — book a site visit."

    if stage == LeadStage.SITE_VISIT_SCHEDULED:
        return Action.RECORD_VISIT_OUTCOME, "Visit is booked — mark attendance and capture feedback once it happens."

    if stage == LeadStage.SITE_VISIT_COMPLETED:
        return Action.SEND_QUOTATION, "Visit completed — raise a quotation for the unit they liked."

    if stage == LeadStage.QUOTATION_SENT:
        if ctx["pending_manager_approval"]:
            return Action.ESCALATE_TO_MANAGER, "A quotation's discount is waiting for a manager's approval before it can go out."
        return Action.AWAIT_BUYER_APPROVAL, "Quotation is with the buyer — follow up and record their approval when it comes."

    if stage == LeadStage.QUOTATION_APPROVED:
        return Action.CREATE_BOOKING, "Buyer approved the quotation — create the booking."

    if stage == LeadStage.BOOKED:
        return Action.COLLECT_PAYMENT, "Booked — track the payment schedule through to registration."

    return Action.NO_ACTION, "No action defined for this stage."


def _dry_run_governance(action: Action, lead_doc: dict, now: datetime) -> list[GovernanceCheck]:
    """Pure rule checks, no audit-log write. Mirrors what the real
    governance evaluation will check when the specialist actually acts."""
    if action not in _OUTBOUND_CALL_ACTIONS:
        return []
    checks = [
        check_dnc(lead_doc.get("phone"), MOCK_DNC_REGISTRY),
        check_calling_hours(now),
        check_consent("call", lead_doc.get("consent", {})),
    ]
    return [GovernanceCheck(rule=c.rule, passed=c.result, reason=c.reason) for c in checks]


async def _gather_context(db: AsyncIOMotorDatabase, lead_doc: dict) -> dict:
    state = lead_doc.get("customer_state", {})
    deal = await db.deals.find_one(
        {"lead_id": lead_doc["_id"], "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}}
    )
    has_preference = any(state.get(k) not in (None, "") for k in _PREFERENCE_FIELDS)
    match_count = len(await find_matching_units(db, lead_doc)) if has_preference else 0
    pending = False
    if deal:
        pending = bool(
            await db.quotations.find_one(
                {"deal_id": deal["_id"], "human_approval_required": True, "approved": False, "status": "Draft"}
            )
        )
    return {
        "stage": LeadStage(state["stage"]),
        "has_deal": deal is not None,
        "deal_has_units": bool(deal and deal.get("units_of_interest")),
        "has_preference": has_preference,
        "match_count": match_count,
        "pending_manager_approval": pending,
    }


async def decide_next_action(
    db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None
) -> NextAction:
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    now = now or datetime.now(timezone.utc)

    ctx = await _gather_context(db, lead_doc)
    action, reason = choose_action(ctx)
    agent, auto, available = _ROUTING[action]
    checks = _dry_run_governance(action, lead_doc, now)
    failed = [c for c in checks if not c.passed]
    return NextAction(
        lead_id=lead_id,
        stage=ctx["stage"].value,
        action=action,
        agent=agent,
        reason=reason,
        auto_executable=auto and available and not failed,
        agent_available=available,
        governance=checks,
        governance_ok=not failed,
        blocked_reason="; ".join(f"{c.rule}: {c.reason}" for c in failed) or None,
    )


async def run_next_action(
    db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None
) -> RunResult:
    """Decide, then execute only what is safe to execute automatically. Every
    run is written to `orchestrator_runs` as an audit trail."""
    now = now or datetime.now(timezone.utc)
    decision = await decide_next_action(db, lead_id, now=now)
    result = await _execute(db, lead_id, decision, now)
    await db.orchestrator_runs.insert_one(
        {
            "lead_id": ObjectId(lead_id),
            "stage": decision.stage,
            "action": decision.action.value,
            "agent": decision.agent.value,
            "reason": decision.reason,
            "status": result.status.value,
            "message": result.message,
            "at": now,
        }
    )
    return result


async def _execute(db: AsyncIOMotorDatabase, lead_id: str, d: NextAction, now: datetime) -> RunResult:
    def res(status: RunStatus, message: str, **extra) -> RunResult:
        return RunResult(status=status, decision=d, message=message, at=now, **extra)

    if d.action == Action.NO_ACTION:
        return res(RunStatus.NOTHING_TO_DO, d.reason)
    if not d.agent_available:
        return res(RunStatus.NOT_AVAILABLE, f"The {d.agent.value} isn't built yet. Recommended: {d.reason}")
    if not d.governance_ok:
        return res(RunStatus.BLOCKED, f"Governance would block this right now — {d.blocked_reason}")
    if not d.auto_executable:
        return res(RunStatus.NEEDS_HUMAN, f"{d.agent.value} to act: {d.reason}")

    if d.action == Action.MATCH_PROPERTIES:
        attached = await attach_matched_units(db, lead_id)
        return res(
            RunStatus.EXECUTED,
            "Matched inventory attached to the deal." if attached else "Nothing new to attach.",
            attached_units=attached,
        )

    if d.action == Action.QUALIFY:
        try:
            conv = await start_conversation(db, lead_id)
        except ConversationActiveError:
            return res(RunStatus.NOTHING_TO_DO, "A qualification conversation is already in progress for this lead.")
        except GovernanceBlockedError as e:  # raced with the dry run (e.g. the clock ticked past 21:00)
            return res(RunStatus.BLOCKED, str(e))
        return res(
            RunStatus.EXECUTED,
            "Qualification conversation opened — send the lead's replies to continue it.",
            conversation_id=conv.id,
        )

    return res(RunStatus.NEEDS_HUMAN, d.reason)
