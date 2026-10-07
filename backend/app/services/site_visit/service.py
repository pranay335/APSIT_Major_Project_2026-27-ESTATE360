"""Site Visit Service — Database_Design_V1.md §4.6, FR-VIS-001 through
FR-VIS-005. Booking is the Governance-gated action the Tool Registry
(Agent_Architecture_V1.md §4) calls `calendar.book_slot` — office hours
here is real (reuses check_calling_hours), not a simulated pass-through.
Booking and a successful (attended) visit both auto-advance the linked
Deal's stage — the same "system-created side effect, not a manual step"
discipline the Deal module itself already follows.
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import DealStageUpdate
from app.services.deal.service import InvalidDealStageTransitionError, get_deal, update_deal_stage
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead, recompute_scores
from app.services.site_visit.schemas import (
    LeadVisitFeedback,
    SiteHeadReview,
    SiteVisitOut,
    VisitEvaluationOut,
    VisitFeedback,
)


class SiteVisitNotFoundError(ValueError):
    """Raised when visit_id does not reference an existing SiteVisit."""


class MismatchedDealLeadError(ValueError):
    """Raised when the Deal referenced by a booking doesn't belong to the
    Lead the booking claims it's for."""


class SiteVisitBlockedByGovernanceError(ValueError):
    """Raised when a proposed visit time falls outside the permissible
    office-hours window — a hard block, mirroring how an out-of-hours
    call is blocked (there is no override path for either)."""


async def book_site_visit(
    db: AsyncIOMotorDatabase,
    *,
    lead_id: str,
    deal_id: str,
    unit_id: str | None,
    scheduled_at: datetime,
    assigned_agent_id: str = "system",
    proposed_by: str = "system",
) -> SiteVisitOut:
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    deal = await get_deal(db, deal_id)  # raises DealNotFoundError
    if deal.lead_id != lead_id:
        raise MismatchedDealLeadError(f"Deal {deal_id!r} does not belong to Lead {lead_id!r}")

    # GOVERNANCE_CHECK — office hours, per the Tool Registry's
    # calendar.book_slot gate. Real rule reuse, not a simulated check.
    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.SITE_VISIT_BOOKING,
            proposed_by=proposed_by,
            lead_id=lead_id,
            deal_id=deal_id,
            scheduled_at=scheduled_at,
        ),
    )
    if decision.decision == Decision.BLOCKED:
        reason = next((c.reason for c in decision.rules_checked if not c.result), "Outside office hours")
        raise SiteVisitBlockedByGovernanceError(reason)

    now = datetime.now(timezone.utc)
    doc = {
        "lead_id": ObjectId(lead_id),
        "deal_id": ObjectId(deal_id),
        "unit_id": ObjectId(unit_id) if unit_id else None,
        "scheduled_at": scheduled_at,
        "assigned_agent_id": assigned_agent_id,
        "attended": None,
        "feedback": None,
        "follow_up_action_triggered": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.site_visits.insert_one(doc)
    doc["_id"] = result.inserted_id

    # Booking a visit is what actually moves the Deal forward — not a
    # separate manual step the caller must remember to also do.
    await update_deal_stage(db, deal_id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED, actor=proposed_by))

    return _to_out(doc)


async def get_site_visit(db: AsyncIOMotorDatabase, visit_id: str) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")
    return _to_out(doc)


async def list_site_visits(
    db: AsyncIOMotorDatabase,
    *,
    date_str: str | None = None,
    assigned_agent_id: str | None = None,
    lead_id: str | None = None,
) -> list[SiteVisitOut]:
    query: dict = {}
    if assigned_agent_id:
        query["assigned_agent_id"] = assigned_agent_id
    if lead_id:
        query["lead_id"] = ObjectId(lead_id)
    if date_str:
        day_start = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
        query["scheduled_at"] = {"$gte": day_start, "$lt": day_start + timedelta(days=1)}
    cursor = db.site_visits.find(query).sort("scheduled_at", 1)
    return [_to_out(doc) async for doc in cursor]


async def mark_attendance(db: AsyncIOMotorDatabase, visit_id: str, attended: bool) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")

    now = datetime.now(timezone.utc)
    await db.site_visits.update_one({"_id": doc["_id"]}, {"$set": {"attended": attended, "updated_at": now}})

    if attended:
        # A best-effort side effect: if the Deal has already moved past
        # SiteVisitScheduled (e.g. attendance logged twice), leave its
        # stage alone rather than erroring on a redundant call.
        try:
            await update_deal_stage(
                db, str(doc["deal_id"]), DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED, actor="system")
            )
        except InvalidDealStageTransitionError:
            pass
    # FR-VIS-005's "auto-triggers re-scheduling outreach" needs the
    # Follow-Up Agent and a scheduler, neither of which exists yet
    # (Agent_Architecture_V1.md §2) — follow_up_action_triggered is left
    # null on a no-show rather than claiming an action that didn't happen.

    # FR-LEAD-007 — a site visit outcome is one of the two named triggers
    # for recomputing Win Probability.
    await recompute_scores(db, str(doc["lead_id"]))

    updated = await db.site_visits.find_one({"_id": doc["_id"]})
    return _to_out(updated)


async def log_feedback(db: AsyncIOMotorDatabase, visit_id: str, feedback: VisitFeedback) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")
    now = datetime.now(timezone.utc)
    await db.site_visits.update_one(
        {"_id": ObjectId(visit_id)}, {"$set": {"feedback": feedback.model_dump(), "updated_at": now}}
    )
    # Interest level refines Win Probability beyond the stage-only base
    # rate — real signal captured directly from the visit, not guessed.
    await recompute_scores(db, str(doc["lead_id"]), feedback_interest_level=feedback.interest_level)
    updated = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    return _to_out(updated)


async def reschedule_site_visit(
    db: AsyncIOMotorDatabase, visit_id: str, new_scheduled_at: datetime, *, proposed_by: str = "system"
) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")

    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.SITE_VISIT_BOOKING,
            proposed_by=proposed_by,
            lead_id=str(doc["lead_id"]),
            deal_id=str(doc["deal_id"]),
            scheduled_at=new_scheduled_at,
        ),
    )
    if decision.decision == Decision.BLOCKED:
        reason = next((c.reason for c in decision.rules_checked if not c.result), "Outside office hours")
        raise SiteVisitBlockedByGovernanceError(reason)

    now = datetime.now(timezone.utc)
    await db.site_visits.update_one(
        {"_id": doc["_id"]},
        {"$set": {"scheduled_at": new_scheduled_at, "attended": None, "updated_at": now}},
    )
    updated = await db.site_visits.find_one({"_id": doc["_id"]})
    return _to_out(updated)


def _visit_status(doc: dict) -> str:
    if doc.get("evaluation"):
        return "completed"
    if doc.get("attended") is False:
        return "no_show"
    if doc.get("evaluation_draft"):
        return "needs_decision"
    if doc.get("site_head_review"):
        return "awaiting_lead"
    return "scheduled"


def _to_out(doc: dict) -> SiteVisitOut:
    return SiteVisitOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        deal_id=str(doc["deal_id"]),
        unit_id=str(doc["unit_id"]) if doc.get("unit_id") else None,
        scheduled_at=doc["scheduled_at"],
        assigned_agent_id=doc["assigned_agent_id"],
        attended=doc.get("attended"),
        feedback=VisitFeedback(**doc["feedback"]) if doc.get("feedback") else None,
        follow_up_action_triggered=doc.get("follow_up_action_triggered"),
        site_head_review=SiteHeadReview(**doc["site_head_review"]) if doc.get("site_head_review") else None,
        lead_feedback=LeadVisitFeedback(**doc["lead_feedback"]) if doc.get("lead_feedback") else None,
        feedback_requested_at=doc.get("feedback_requested_at"),
        evaluation=VisitEvaluationOut(**doc["evaluation"]) if doc.get("evaluation") else None,
        evaluation_draft=VisitEvaluationOut(**doc["evaluation_draft"]) if doc.get("evaluation_draft") else None,
        status=_visit_status(doc),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
