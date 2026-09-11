"""Central Agent Runtime — Agent_Architecture_V1.md sections 2-3. First
slice (Sprint 5): loads a Lead's Customer State, makes a deterministic
NBA decision (no LLM provider is configured yet, so the LLM reasoning
step in §3.3 is not implemented — only the deterministic pre-filter is),
and — for `qualify` — runs a Qualification Agent whose "call" is mocked,
but whose Governance checkpoint is real and mandatory, exactly as
designed in §3.1's GOVERNANCE_CHECK node routing every subgraph through
one shared checkpoint before EXECUTE_TOOL.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.schemas import CallOutcome, CallRecord, NBAAction
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead

# Stages for which a qualification call is meaningful. A Lead already
# past Qualified (site visit scheduled/done, negotiation, booked,
# registered, lost) is not re-qualified by this agent — that belongs to
# Site Visit / Follow-Up / Quotation agents, none of which exist yet.
_QUALIFIABLE_STAGES = {LeadStage.NEW, LeadStage.ATTEMPTED_CONTACT, LeadStage.CONNECTED}

# Deterministic per-call stage progression — a placeholder for the real
# LLM-driven qualification dialogue (Agent_Architecture_V1.md §3.2), which
# needs a configured LLM + voice pipeline (Sprint 6) to actually exist.
_NEXT_STAGE = {
    LeadStage.NEW: LeadStage.ATTEMPTED_CONTACT,
    LeadStage.ATTEMPTED_CONTACT: LeadStage.CONNECTED,
    LeadStage.CONNECTED: LeadStage.QUALIFIED,
}


class LeadNotQualifiableError(ValueError):
    """Raised when the Lead's current stage isn't one the Qualification
    Agent is meant to act on."""


def decide_next_best_action(lead_doc: dict) -> NBAAction:
    """Deterministic pre-filter only (Agent_Architecture_V1.md §3.3 step 1)
    — the LLM reasoning step is not implemented since no LLM provider key
    is configured. Returns from the closed NBAAction set."""
    stage = LeadStage(lead_doc["customer_state"]["stage"])
    if stage in _QUALIFIABLE_STAGES:
        return NBAAction.QUALIFY
    return NBAAction.NO_ACTION


async def run_qualification_agent(
    db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None
) -> CallRecord:
    """`now` is injectable (rather than always datetime.now()) so callers —
    and tests — can control the calling-hours check deterministically,
    the same pattern test_governance_service.py already relies on for
    GovernanceCheckRequest.scheduled_at."""
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    action = decide_next_best_action(lead_doc)
    if action != NBAAction.QUALIFY:
        raise LeadNotQualifiableError(
            f"Lead is in stage {lead_doc['customer_state']['stage']!r}; not eligible for the Qualification Agent"
        )

    started_at = now or datetime.now(timezone.utc)

    # GOVERNANCE_CHECK — mandatory before any tool execution, per
    # Agent_Architecture_V1.md §3.1. This is the real rule engine (DNC,
    # calling hours, consent), not a simulated pass-through.
    governance_decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.OUTBOUND_CALL,
            proposed_by="QualificationAgent",
            lead_id=lead_id,
            phone=lead_doc.get("phone"),
            channel="call",
            scheduled_at=started_at,
        ),
        consent=lead_doc.get("consent", {}),
    )

    ended_at = datetime.now(timezone.utc)

    if governance_decision.decision == Decision.BLOCKED:
        outcome = CallOutcome.BLOCKED_BY_GOVERNANCE
        disclosure_confirmed = False
    elif governance_decision.decision == Decision.ESCALATED:
        outcome = CallOutcome.ESCALATED_BY_GOVERNANCE
        disclosure_confirmed = False
    else:
        outcome = CallOutcome.MOCK_QUALIFICATION_COMPLETED
        # Hard-coded disclosure delivery, per Agent_Architecture_V1.md §5.2
        # — not LLM-generated, so it can never drift or be skipped.
        disclosure_confirmed = True
        next_stage = _NEXT_STAGE.get(LeadStage(lead_doc["customer_state"]["stage"]))
        if next_stage:
            await db.leads.update_one(
                {"_id": ObjectId(lead_id)},
                {
                    "$set": {
                        "customer_state.stage": next_stage.value,
                        "customer_state.last_interaction_at": ended_at,
                        "updated_at": ended_at,
                    }
                },
            )

    doc = {
        "lead_id": ObjectId(lead_id),
        "direction": "outbound",
        "nba_action": action.value,
        "disclosure_confirmed": disclosure_confirmed,
        "outcome": outcome.value,
        "mocked": True,
        "governance_decision": governance_decision.decision.value,
        "started_at": started_at,
        "ended_at": ended_at,
        "created_at": ended_at,
    }
    result = await db.call_records.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _to_call_record(doc)


async def list_call_records(db: AsyncIOMotorDatabase, lead_id: str) -> list[CallRecord]:
    cursor = db.call_records.find({"lead_id": ObjectId(lead_id)}).sort("created_at", -1)
    return [_to_call_record(doc) async for doc in cursor]


def _to_call_record(doc: dict) -> CallRecord:
    return CallRecord(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        direction=doc["direction"],
        nba_action=NBAAction(doc["nba_action"]),
        disclosure_confirmed=doc["disclosure_confirmed"],
        outcome=CallOutcome(doc["outcome"]),
        mocked=doc["mocked"],
        governance_decision=doc["governance_decision"],
        started_at=doc["started_at"],
        ended_at=doc["ended_at"],
        created_at=doc["created_at"],
    )
