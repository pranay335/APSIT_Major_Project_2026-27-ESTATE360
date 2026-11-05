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

from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.qualified_email import send_qualified_email
from app.services.agent_runtime.schemas import CallOutcome, CallRecord, MatchedUnit, NBAAction
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.deal.service import get_or_create_deal
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.lifecycle import set_lead_stage
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead, recompute_scores
from app.services.lead.stage_actions import change_lead_stage

# Stages for which a qualification call is meaningful. A Lead already
# past Qualified (site visit scheduled/done, negotiation, booked,
# registered, lost) is not re-qualified by this agent — that belongs to
# Site Visit / Follow-Up / Quotation agents, none of which exist yet.
_QUALIFIABLE_STAGES = {
    LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED, LeadStage.CONTACTED, LeadStage.NURTURING,
}

# Deterministic per-call stage progression — a placeholder for the real
# LLM-driven qualification dialogue (Agent_Architecture_V1.md §3.2), which
# needs a configured LLM + voice pipeline (Sprint 6) to actually exist.
# A Nurturing lead that gets a call goes back to Contacted (re-engaged).
_NEXT_STAGE = {
    LeadStage.NEW: LeadStage.CONTACT_ATTEMPTED,
    LeadStage.CONTACT_ATTEMPTED: LeadStage.CONTACTED,
    LeadStage.CONTACTED: LeadStage.QUALIFIED,
    LeadStage.NURTURING: LeadStage.CONTACTED,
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

    next_stage = None
    if governance_decision.decision == Decision.BLOCKED:
        outcome = CallOutcome.BLOCKED_BY_GOVERNANCE
        disclosure_confirmed = False
    elif governance_decision.decision == Decision.ESCALATED:
        outcome = CallOutcome.ESCALATED_BY_GOVERNANCE
        disclosure_confirmed = False
    else:
        from app.core.config import settings
        
        if settings.estate360_public_url:
            from twilio.rest import Client
            import os
            
            account_sid = settings.estate360_telephony_account_sid
            auth_token = settings.estate360_telephony_auth_token
            twilio_number = settings.estate360_twilio_from_number
            my_number = lead_doc.get("phone") or settings.estate360_test_phone_number
            
            if not account_sid or not auth_token:
                raise RuntimeError("Twilio credentials missing in .env")
                
            client = Client(account_sid, auth_token)
            public = settings.estate360_public_url.rstrip('/')
            twiml_url = f"{public}/api/v1/voice/twiml?lead_id={lead_id}"
            # Twilio reports the final status here; a busy / unanswered / failed call becomes an inbox item.
            status_url = f"{public}/api/v1/voice/status?lead_id={lead_id}"

            try:
                client.calls.create(
                    from_=twilio_number, to=my_number, url=twiml_url,
                    status_callback=status_url, status_callback_event=["completed"],
                )
                outcome = CallOutcome.IN_PROGRESS
                disclosure_confirmed = False
                next_stage = None
            except Exception as e:
                raise RuntimeError(f"Twilio call failed: {e}")

            # The call is out, so a brand-new lead is now "Contact Attempted".
            from app.services.voice.outbound import mark_contact_attempted
            await mark_contact_attempted(db, lead_doc, actor="QualificationAgent", now=started_at)
        else:
            outcome = CallOutcome.MOCK_QUALIFICATION_COMPLETED
            disclosure_confirmed = True
            next_stage = _NEXT_STAGE.get(LeadStage(lead_doc["customer_state"]["stage"]))
            if next_stage:
                await set_lead_stage(
                    db, lead_id, next_stage, reason="Qualification call completed", actor="QualificationAgent", now=ended_at
                )

    # PROPERTY_MATCH_CALL — Agent_Architecture_V1.md §3.2: invoked
    # synchronously within a Qualification Agent turn once the call
    # completes. Only runs on a completed (allowed) call, and only
    # returns matches if the Lead has captured preferences — never on a
    # blocked/escalated call, where no qualification conversation happened.
    matched_units: list[MatchedUnit] = []
    if outcome == CallOutcome.MOCK_QUALIFICATION_COMPLETED:
        matched_units = await find_matching_units(db, lead_doc)

    # "Created when a Lead reaches Qualified" (Database_Design_V1.md §4.4)
    # — a Deal is a system-created side effect of qualification succeeding,
    # not a separate manual step. Whatever the Property Matching Agent
    # just shortlisted seeds the Deal's units of interest.
    if next_stage == LeadStage.QUALIFIED:
        await get_or_create_deal(db, lead_id, unit_ids=[m.unit_id for m in matched_units])
        await send_qualified_email(db, lead_id, matches=matched_units)

    # FR-LEAD-006/007 — every qualification attempt is a logged
    # interaction (even a blocked one), and a stage advance is exactly
    # the "stage transition" trigger FR-LEAD-007 names.
    await recompute_scores(db, lead_id)

    doc = {
        "lead_id": ObjectId(lead_id),
        "direction": "outbound",
        "nba_action": action.value,
        "disclosure_confirmed": disclosure_confirmed,
        "outcome": outcome.value,
        "mocked": True,
        "governance_decision": governance_decision.decision.value,
        "matched_units": [m.model_dump() for m in matched_units],
        "started_at": started_at,
        "ended_at": ended_at,
        "created_at": ended_at,
    }
    result = await db.call_records.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _to_call_record(doc)


async def qualify_lead_manually(db: AsyncIOMotorDatabase, lead_id: str, *, actor: str = "Manual") -> dict:
    """A person has spoken to the lead and confirms they are qualified.

    No call is placed and nothing is sent to the lead, so — like the other manual stage moves —
    there is no governance check. Everything else a successful qualification call does still
    happens: the lead walks the normal lifecycle (New / Contact Attempted pass through Contacted),
    inventory is matched, the Deal is created and the scores are recomputed."""
    if not ObjectId.is_valid(lead_id or ""):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    stage = LeadStage(lead_doc["customer_state"]["stage"])
    if stage not in _QUALIFIABLE_STAGES:
        raise LeadNotQualifiableError(f"Lead is in stage {stage.value!r}; it can't be qualified manually from there")

    if stage in (LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED):
        await change_lead_stage(db, lead_id, LeadStage.CONTACTED, actor=actor)
    await change_lead_stage(db, lead_id, LeadStage.QUALIFIED, actor=actor)

    lead_doc = await get_lead(db, lead_id)
    matched_units = await find_matching_units(db, lead_doc)
    deal = await get_or_create_deal(db, lead_id, unit_ids=[m.unit_id for m in matched_units])
    await recompute_scores(db, lead_id)
    email = await send_qualified_email(db, lead_id, matches=matched_units)
    return {"stage": LeadStage.QUALIFIED.value, "matched_units": len(matched_units), "deal_id": deal.id, "email": email}


async def get_matches_for_lead(db: AsyncIOMotorDatabase, lead_id: str) -> list[MatchedUnit]:
    """Standalone Property Matching Agent invocation — Agent_Architecture_V1.md
    §2's "independently on new-inventory proactive-match events" path,
    e.g. re-checking matches after new inventory is added, without
    running a full (governance-gated) qualification call."""
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    return await find_matching_units(db, lead_doc)


async def attach_matched_units(db: AsyncIOMotorDatabase, lead_id: str) -> bool:
    """When preferences are captured or changed after a Deal already exists,
    attach the inventory that now fits as the Deal's units of interest (only
    if it has none yet — a unit already chosen is never overwritten). Needed
    to raise a quotation or booking. No stage change: matching real
    inventory isn't a lifecycle stage. Returns True if units were attached."""
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        return False
    deal = await db.deals.find_one(
        {"lead_id": ObjectId(lead_id), "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}}
    )
    if not deal or deal.get("units_of_interest"):
        return False
    matches = await find_matching_units(db, lead_doc)
    if not matches:
        return False
    await db.deals.update_one(
        {"_id": deal["_id"]},
        {"$set": {"units_of_interest": [m.unit_id for m in matches], "updated_at": datetime.now(timezone.utc)}},
    )

    await send_qualified_email(db, lead_id, matches=matches)
    return True


async def list_call_records(db: AsyncIOMotorDatabase, lead_id: str) -> list[CallRecord]:
    cursor = db.call_records.find({"lead_id": ObjectId(lead_id)}).sort("created_at", -1)
    return [_to_call_record(doc) async for doc in cursor]


def _to_call_record(doc: dict) -> CallRecord:
    """Call records come from two writers: the simulated Qualification Agent (has `nba_action`,
    `matched_units`) and the voice pipeline (inbound calls: no `nba_action`, but a transcript,
    duration, call/stream SIDs …). Read whichever fields are present — a record from either
    writer must never break the page that lists them."""
    special = {"id", "lead_id", "nba_action", "matched_units"}
    data = {k: doc[k] for k in CallRecord.model_fields if k in doc and k not in special}
    if not data.get("outcome"):
        data["outcome"] = "completed" if doc.get("ended_at") else "in_progress"   # a record still being written, or closed without one
    return CallRecord(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]) if doc.get("lead_id") else None,
        nba_action=NBAAction(doc["nba_action"]) if doc.get("nba_action") else None,
        matched_units=[MatchedUnit(**m) for m in doc.get("matched_units", [])],
        **data,
    )
