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
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.qualified_email import SELECTION_WAIT_DAYS, shortlist_emailed_at
from app.services.agent_runtime.service import attach_matched_units
from app.services.conversation.service import (
    ConversationActiveError,
    GovernanceBlockedError,
    start_conversation,
)
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.channels.service import choose_message_channel
from app.services.followup.service import (
    DraftPendingError,
    FollowUpBlockedError,
    create_draft,
)
from app.services.followup.service import get_plan as get_follow_up_plan
from app.services.governance.mock_registries import MOCK_DNC_REGISTRY
from app.services.governance.rules import check_calling_hours, check_consent, check_dnc
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead
from app.services.llm.client import LLMClient
from app.services.booking_agent.service import run_autonomous as run_booking_agent
from app.services.quotation_agent.service import deliverable_channels
from app.services.quotation_agent.service import run_autonomous as run_quotation_agent
from app.services.visit_agent.service import run_autonomous as run_visit_agent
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
    Action.SCHEDULE_SITE_VISIT: (Agent.SITE_VISIT, True, True),
    Action.RECORD_VISIT_OUTCOME: (Agent.SITE_VISIT, False, True),
    Action.SEND_QUOTATION: (Agent.QUOTATION, True, True),
    Action.CONFIRM_QUOTATION: (Agent.HUMAN, False, True),
    Action.ESCALATE_TO_MANAGER: (Agent.HUMAN, False, True),
    Action.AWAIT_BUYER_APPROVAL: (Agent.HUMAN, False, True),
    Action.CREATE_BOOKING: (Agent.BOOKING, True, True),
    Action.CONFIRM_BOOKING: (Agent.HUMAN, False, True),
    Action.COLLECT_PAYMENT: (Agent.HUMAN, False, True),
    Action.FOLLOW_UP: (Agent.FOLLOW_UP, True, True),
    Action.REVIEW_FOLLOW_UP_DRAFT: (Agent.HUMAN, False, True),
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
        if ctx.get("engagement", {}).get("form_pending"):
            return Action.NO_ACTION, "The lead was sent a form to share what they are looking for — waiting for their answer (or the AI conversation can still be started by hand)."
        why = {
            LeadStage.NEW: "New lead that nobody has spoken to yet — start the qualification conversation.",
            LeadStage.CONTACT_ATTEMPTED: "A contact was attempted but there was no real conversation — try the qualification conversation again.",
            LeadStage.CONTACTED: "Contacted but not yet qualified — finish capturing budget, configuration and location.",
        }[stage]
        return Action.QUALIFY, why

    if stage == LeadStage.NURTURING:
        plan = ctx["followup"]
        if plan.pending_draft_id:
            return Action.REVIEW_FOLLOW_UP_DRAFT, "A follow-up draft is ready — review it, send it, and record how the lead responds."
        if plan.exhausted:
            return Action.NO_ACTION, plan.summary
        if plan.blocked_reason:
            return Action.FOLLOW_UP, f"Follow-up is due but can't go out: {plan.blocked_reason}"
        if not plan.due:
            return Action.NO_ACTION, plan.summary
        return Action.FOLLOW_UP, f"Follow-up #{plan.touches_sent + 1} is due — draft it for {plan.channel.value}."

    if stage == LeadStage.QUALIFIED:
        if ctx["has_deal"] and not ctx["deal_has_units"]:
            if ctx["has_preference"] and ctx["match_count"] > 0:
                return Action.MATCH_PROPERTIES, f"{ctx['match_count']} unit(s) fit this lead's preferences but none are attached to the deal yet."
            if not ctx["has_preference"]:
                return Action.QUALIFY, "Qualified without any captured preferences — run another conversation to learn what they want."
            return Action.NO_ACTION, "No available inventory fits the preferences yet — wait for new inventory or revisit the preferences."
        if ctx.get("visit", {}).get("pending_invitation"):
            return Action.NO_ACTION, "Site-visit time options have been sent — waiting for the lead to pick one."
        q = ctx.get("quotation", {})
        if q.get("pending_confirmation"):
            return Action.CONFIRM_QUOTATION, "A quotation for the home the lead chose is ready — a person confirms it, then it is sent."
        if q.get("home_chosen") and not q.get("quoted"):
            return Action.SEND_QUOTATION, "The lead chose a home from the shortlist — quote it before offering a visit."
        pc = ctx.get("property_call")
        if pc and pc["status"] == "calling":
            return Action.NO_ACTION, (
                f"The AI is ringing the lead about their matched properties (call {pc['attempts']} of {pc['max_attempts']}) — "
                "it confirms which home they want (the quotation and then the visit follow from that choice)."
            )
        if ctx.get("journey", {}).get("waiting_for_choice"):
            return Action.NO_ACTION, (
                "The shortlist has been emailed — waiting for the lead to choose a home (the email link, or the "
                "confirmation call). The quotation follows once they do."
            )
        return Action.SCHEDULE_SITE_VISIT, "Qualified with a shortlist ready — offer the lead site-visit time slots."

    if stage == LeadStage.SITE_VISIT_SCHEDULED:
        v = ctx.get("visit", {})
        if v.get("pending_invitation"):
            return Action.NO_ACTION, "New visit times have been sent — waiting for the lead to pick one."
        if v.get("head_reviewed"):
            return Action.NO_ACTION, "The site head has reviewed the visit — waiting for the lead's feedback or a decision."
        return Action.RECORD_VISIT_OUTCOME, "Visit is booked — the site head records how it went once it happens."

    if stage == LeadStage.SITE_VISIT_COMPLETED:
        q = ctx.get("quotation", {})
        if q.get("pending_confirmation"):
            return Action.CONFIRM_QUOTATION, "The final quotation is ready — a person confirms it, then it is sent to the lead."
        if q.get("quoted") and q.get("has_final"):
            return Action.AWAIT_BUYER_APPROVAL, "The final quotation is with the lead — follow up and record their approval."
        if q.get("quoted"):
            return Action.SEND_QUOTATION, "The visit is done and the lead holds only the negotiable quotation — send them the final quotation."
        if q.get("positive"):
            return Action.SEND_QUOTATION, "The visit went well — prepare the quotation for the flat the lead liked."
        return Action.SEND_QUOTATION, "Visit completed — raise a quotation for the unit they liked."

    if stage == LeadStage.QUOTATION_SENT:
        if ctx.get("quotation", {}).get("pending_confirmation"):
            return Action.CONFIRM_QUOTATION, "An updated quotation is ready — a person confirms it, then it is sent to the lead."
        if ctx["pending_manager_approval"]:
            return Action.ESCALATE_TO_MANAGER, "A quotation's discount is waiting for a manager's approval before it can go out."
        v = ctx.get("visit", {})
        if v.get("pending_invitation"):
            return Action.NO_ACTION, "Site-visit time options have been sent — waiting for the lead to pick one."
        if not v.get("started"):
            return Action.SCHEDULE_SITE_VISIT, "The quotation is with the lead — offer them site-visit time slots."
        return Action.AWAIT_BUYER_APPROVAL, "Quotation is with the buyer — follow up and record their approval when it comes."

    if stage == LeadStage.QUOTATION_APPROVED:
        b = ctx.get("booking", {})
        if b.get("pending_confirmation"):
            return Action.CONFIRM_BOOKING, "The lead completed the booking form — a person confirms the booking, then it is sent to them automatically."
        if b.get("form_pending"):
            return Action.NO_ACTION, "The booking form has been sent — waiting for the lead to complete it."
        return Action.CREATE_BOOKING, "Buyer approved the quotation — send the lead the booking form."

    if stage == LeadStage.BOOKED:
        return Action.COLLECT_PAYMENT, "Booked — payment reminders go out automatically; verify payments the lead reports (Inbox) through to the last instalment."

    return Action.NO_ACTION, "No action defined for this stage."


def _dry_run_governance(action: Action, lead_doc: dict, now: datetime, ctx: dict | None = None) -> list[GovernanceCheck]:
    """Pure rule checks, no audit-log write. Mirrors what the real
    governance evaluation will check when the specialist actually acts."""
    if action == Action.CREATE_BOOKING:
        if not deliverable_channels(lead_doc):
            return [GovernanceCheck(rule="consent_check", passed=False, reason="No consent on WhatsApp or email (or no address) to send the booking form to")]
        return []
    if action == Action.SEND_QUOTATION and ctx is not None and (ctx.get("quotation", {}).get("positive") or ctx.get("quotation", {}).get("home_chosen")):
        if not deliverable_channels(lead_doc):
            return [GovernanceCheck(rule="consent_check", passed=False, reason="No consent on WhatsApp or email (or no address) to send a quotation to")]
        return []
    if action == Action.SCHEDULE_SITE_VISIT:
        channel = choose_message_channel(lead_doc)
        if channel is None:
            return [GovernanceCheck(rule="consent_check", passed=False, reason="No consent on WhatsApp or email (or no email address)")]
        c = check_consent(channel.value, lead_doc.get("consent", {}))
        return [GovernanceCheck(rule=c.rule, passed=c.result, reason=c.reason)]
    if action == Action.FOLLOW_UP and ctx is not None:
        plan = ctx["followup"]
        if plan.channel is None:
            return [GovernanceCheck(rule="consent_check", passed=False, reason="No consent on any channel")]
        c = check_consent(plan.channel.value, lead_doc.get("consent", {}))
        return [GovernanceCheck(rule=c.rule, passed=c.result, reason=c.reason)]
    if action not in _OUTBOUND_CALL_ACTIONS:
        return []
    checks = [
        check_dnc(lead_doc.get("phone"), MOCK_DNC_REGISTRY),
        check_calling_hours(now),
        check_consent("call", lead_doc.get("consent", {})),
    ]
    return [GovernanceCheck(rule=c.rule, passed=c.result, reason=c.reason) for c in checks]


async def _gather_context(db: AsyncIOMotorDatabase, lead_doc: dict, now: datetime) -> dict:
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
    stage = LeadStage(state["stage"])
    return {
        "stage": stage,
        "followup": await get_follow_up_plan(db, lead_doc, now) if stage == LeadStage.NURTURING else None,
        "has_deal": deal is not None,
        "deal_has_units": bool(deal and deal.get("units_of_interest")),
        "has_preference": has_preference,
        "match_count": match_count,
        "pending_manager_approval": pending,
        "journey": await _journey_context(db, lead_doc, deal, stage, now),
        "visit": await _visit_context(db, lead_doc),
        "quotation": await _quotation_context(db, lead_doc, deal),
        "booking": await _booking_context(db, deal),
        "property_call": await _property_call_state(db, lead_doc),
        "engagement": {"form_pending": bool(await db.engagement_requests.find_one({"lead_id": lead_doc["_id"], "status": "pending"}))},
    }


async def _journey_context(db: AsyncIOMotorDatabase, lead_doc: dict, deal: dict | None, stage: LeadStage, now: datetime) -> dict:
    """Is the lead still within the time they get to choose a home from the emailed shortlist?"""
    if stage != LeadStage.QUALIFIED or not deal or deal.get("confirmed_unit_id"):
        return {"waiting_for_choice": False}
    emailed = await shortlist_emailed_at(db, lead_doc["_id"])
    return {"waiting_for_choice": bool(emailed and now < emailed + timedelta(days=SELECTION_WAIT_DAYS))}


async def _property_call_state(db: AsyncIOMotorDatabase, lead_doc: dict) -> dict | None:
    if not settings.estate360_property_call_enabled:
        return None
    from app.services.property_call.service import get_state

    return await get_state(db, str(lead_doc["_id"]))


async def _booking_context(db: AsyncIOMotorDatabase, deal: dict | None) -> dict:
    if not deal:
        return {}
    req = await db.booking_requests.find_one({"deal_id": deal["_id"], "status": {"$in": ["pending", "submitted"]}})
    return {
        "pending_confirmation": bool(req and req["status"] == "submitted"),
        "form_pending": bool(req and req["status"] == "pending"),
        "paused": bool(deal.get("booking_paused")),
    }


async def _quotation_context(db: AsyncIOMotorDatabase, lead_doc: dict, deal: dict | None) -> dict:
    pending = bool(deal and await db.quotations.find_one({"deal_id": deal["_id"], "awaiting_confirmation": True}))
    quotes = [q async for q in db.quotations.find({"deal_id": deal["_id"]})] if deal else []
    return {
        "pending_confirmation": pending,
        "positive": lead_doc.get("customer_state", {}).get("visit_outcome") == "positive",
        "paused": bool(deal and deal.get("quotation_paused")),
        # Quotation-first journey: a home was chosen from the shortlist email, and what has been quoted so far.
        "home_chosen": bool(deal and deal.get("confirmed_unit_id")),
        "quoted": any(q["status"] in ("Sent", "Accepted") for q in quotes),
        # The FINAL quotation (after the visit) is out. Before that an estimate may be with the lead already.
        "has_final": any(q.get("kind") == "final" and q["status"] in ("Sent", "Accepted") for q in quotes),
    }


async def _visit_context(db: AsyncIOMotorDatabase, lead_doc: dict) -> dict:
    inv = await db.visit_invitations.find_one({"lead_id": lead_doc["_id"], "status": "pending"})
    visit = await db.site_visits.find_one({"lead_id": lead_doc["_id"]}, sort=[("created_at", -1)])
    return {
        "pending_invitation": inv is not None,
        "head_reviewed": bool(visit and visit.get("site_head_review") and not visit.get("evaluation")),
        "started": inv is not None or visit is not None or bool(await db.visit_invitations.find_one({"lead_id": lead_doc["_id"]})),
    }


async def decide_next_action(
    db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None
) -> NextAction:
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    now = now or datetime.now(timezone.utc)

    ctx = await _gather_context(db, lead_doc, now)
    action, reason = choose_action(ctx)
    agent, auto, available = _ROUTING[action]
    q_ctx = ctx.get("quotation", {})
    if action == Action.CREATE_BOOKING and ctx.get("booking", {}).get("paused"):
        auto = False
    if action == Action.SEND_QUOTATION and (not (q_ctx.get("positive") or q_ctx.get("home_chosen")) or q_ctx.get("paused")):
        auto = False  # only a positive visit, or a home the lead chose, is turned into a quotation automatically
    checks = _dry_run_governance(action, lead_doc, now, ctx)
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
    db: AsyncIOMotorDatabase, lead_id: str, *, llm: LLMClient | None = None, now: datetime | None = None
) -> RunResult:
    """Decide, then execute only what is safe to execute automatically. Every
    run is written to `orchestrator_runs` as an audit trail."""
    now = now or datetime.now(timezone.utc)
    decision = await decide_next_action(db, lead_id, now=now)
    result = await _execute(db, lead_id, decision, now, llm)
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


async def _execute(
    db: AsyncIOMotorDatabase, lead_id: str, d: NextAction, now: datetime, llm: LLMClient | None = None
) -> RunResult:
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

    if d.action == Action.CREATE_BOOKING:
        status = await run_booking_agent(db, llm, lead_id, now=now)
        if status in ("form_sent", "form_resent"):
            return res(RunStatus.EXECUTED, "Booking form sent to the lead — a person confirms the booking once they complete it.")
        return res(RunStatus.NOTHING_TO_DO, f"Nothing was done ({status.removeprefix('skipped:').replace('_', ' ')}).")

    if d.action == Action.SEND_QUOTATION:
        status = await run_quotation_agent(db, llm, lead_id, now=now)
        if status == "drafted":
            return res(RunStatus.EXECUTED, "Quotation drafted — a person confirms the PDF in the Inbox, then it is sent to the lead.")
        if status == "unit_requested":
            return res(RunStatus.EXECUTED, "Asked the lead which flat they want a quotation for.")
        return res(RunStatus.NOTHING_TO_DO, f"Nothing was done ({status.removeprefix('skipped:').replace('_', ' ')}).")

    if d.action == Action.SCHEDULE_SITE_VISIT:
        status = await run_visit_agent(db, llm, lead_id, now=now)
        if status == "booked_preferred":
            return res(RunStatus.EXECUTED, "Site visit booked at the time the lead asked for — the confirmation email is on its way.")
        if status in ("invited", "reinvited"):
            return res(RunStatus.EXECUTED, "Site-visit time options sent to the lead — they pick one from the link.")
        return res(RunStatus.NOTHING_TO_DO, f"Nothing was sent ({status.removeprefix('skipped:').replace('_', ' ')}).")

    if d.action == Action.FOLLOW_UP:
        try:
            draft = await create_draft(db, llm, lead_id, now=now)
        except DraftPendingError:
            return res(RunStatus.NOTHING_TO_DO, "A follow-up draft is already waiting for review.")
        except FollowUpBlockedError as e:
            return res(RunStatus.BLOCKED, str(e))
        return res(
            RunStatus.EXECUTED,
            f"Follow-up #{draft.sequence} drafted for {draft.channel.value} — a person reviews and sends it.",
        )

    return res(RunStatus.NEEDS_HUMAN, d.reason)
