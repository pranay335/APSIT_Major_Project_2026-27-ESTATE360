"""Lead lifecycle — the one place that defines which stage moves are legal,
which stages count as "qualified or beyond"/"booked", how a stage change is
recorded, and how data written before the lifecycle redesign is migrated.

    New → Contact Attempted → Contacted → Qualified → Site Visit Scheduled
        → Site Visit Completed → Quotation Sent → Quotation Approved
        → Booked → Won

    Nurturing (not ready now — follow up) and Lost are side exits.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.lead.schemas import LEGACY_STAGE_NAMES, LeadStage

S = LeadStage

# Legal moves. Forward progress is normally triggered by a real event
# (a call, a match, a visit, a quotation, a booking) — this map only says
# what is *allowed*, not what happens automatically.
ALLOWED_STAGE_TRANSITIONS: dict[LeadStage, set[LeadStage]] = {
    S.NEW: {S.CONTACT_ATTEMPTED, S.CONTACTED, S.NURTURING, S.LOST},
    S.CONTACT_ATTEMPTED: {S.CONTACTED, S.NURTURING, S.LOST},
    S.CONTACTED: {S.QUALIFIED, S.NURTURING, S.LOST},
    # Qualified -> Quotation Sent: the lead chose a home and was quoted before any visit (quotation-first journey).
    S.QUALIFIED: {S.SITE_VISIT_SCHEDULED, S.QUOTATION_SENT, S.NURTURING, S.LOST},
    S.SITE_VISIT_SCHEDULED: {S.SITE_VISIT_COMPLETED, S.NURTURING, S.LOST},
    # A visit after a quotation resumes the quotation (Quotation Sent) or its approval (Quotation Approved).
    S.SITE_VISIT_COMPLETED: {S.QUOTATION_SENT, S.QUOTATION_APPROVED, S.NURTURING, S.LOST},
    # Quotation Sent -> Site Visit Scheduled: the meeting is booked after the quotation went out.
    S.QUOTATION_SENT: {S.QUOTATION_APPROVED, S.SITE_VISIT_SCHEDULED, S.NURTURING, S.LOST},
    # A revised quotation goes back out, which withdraws the earlier approval.
    S.QUOTATION_APPROVED: {S.BOOKED, S.QUOTATION_SENT, S.NURTURING, S.LOST},
    S.BOOKED: {S.WON, S.LOST},
    S.WON: set(),
    S.NURTURING: {S.CONTACTED, S.QUALIFIED, S.LOST},
    S.LOST: set(),
}

# The happy path, in order — used by the UI stepper.
PIPELINE_PATH: list[LeadStage] = [
    S.NEW, S.CONTACT_ATTEMPTED, S.CONTACTED, S.QUALIFIED,
    S.SITE_VISIT_SCHEDULED, S.SITE_VISIT_COMPLETED, S.QUOTATION_SENT, S.QUOTATION_APPROVED, S.BOOKED, S.WON,
]

# A Lead has been qualified at some point once it reaches any of these.
QUALIFIED_OR_BEYOND: set[str] = {
    s.value for s in (
        S.QUALIFIED, S.SITE_VISIT_SCHEDULED, S.SITE_VISIT_COMPLETED,
        S.QUOTATION_SENT, S.QUOTATION_APPROVED, S.BOOKED, S.WON,
    )
}
BOOKED_STAGES: set[str] = {S.BOOKED.value, S.WON.value}
CLOSED_STAGES: set[str] = {S.WON.value, S.LOST.value}


def can_transition(current: LeadStage, target: LeadStage) -> bool:
    return target in ALLOWED_STAGE_TRANSITIONS.get(current, set())


async def set_lead_stage(
    db: AsyncIOMotorDatabase,
    lead_id: str | ObjectId,
    stage: LeadStage,
    *,
    reason: str,
    actor: str = "system",
    touch_interaction: bool = True,
    now: datetime | None = None,
) -> bool:
    """Write a Lead's stage and record the change in `lead_stage_events`.
    Does NOT validate the move — callers (the deal service, the lifecycle
    endpoint, the agents) check `can_transition` first, so each can raise its
    own error type. Returns True if the stage actually changed."""
    oid = lead_id if isinstance(lead_id, ObjectId) else ObjectId(lead_id)
    lead = await db.leads.find_one({"_id": oid}, {"customer_state.stage": 1})
    if not lead:
        return False
    previous = LeadStage(lead.get("customer_state", {}).get("stage", S.NEW.value))
    if previous == stage:
        return False

    now = now or datetime.now(timezone.utc)
    updates = {"customer_state.stage": stage.value, "updated_at": now}
    if touch_interaction:
        updates["customer_state.last_interaction_at"] = now
    await db.leads.update_one({"_id": oid}, {"$set": updates})
    await db.lead_stage_events.insert_one(
        {"lead_id": oid, "from_stage": previous.value, "to_stage": stage.value, "reason": reason, "actor": actor, "at": now}
    )
    return True


async def list_stage_events(db: AsyncIOMotorDatabase, lead_id: str) -> list[dict]:
    cursor = db.lead_stage_events.find({"lead_id": ObjectId(lead_id)}).sort("at", 1)
    return [doc async for doc in cursor]


async def migrate_legacy_stages(db: AsyncIOMotorDatabase) -> dict[str, int]:
    """Rewrite stage values stored before the lifecycle redesign to their
    current names. Idempotent — once nothing carries an old value it does
    nothing — so it is safe to run on every startup."""
    counts = {"leads": 0, "deals": 0}

    # Negotiation / Quotation no longer exist. A deal there is placed by what
    # it actually has: an accepted quotation → Quotation Approved, a sent one
    # → Quotation Sent, otherwise (nothing has gone to the buyer) back to
    # Site Visit Completed. The lead mirrors its deal.
    for old in ("Negotiation", "Quotation"):
        async for deal in db.deals.find({"stage": old}):
            statuses = {q.get("status") async for q in db.quotations.find({"deal_id": deal["_id"]})}
            if "Accepted" in statuses:
                new = "QuotationApproved"
            elif "Sent" in statuses:
                new = "QuotationSent"
            else:
                new = "SiteVisitCompleted"
            await db.deals.update_one({"_id": deal["_id"]}, {"$set": {"stage": new}})
            counts["deals"] += 1
            moved = await db.leads.update_one(
                {"_id": deal["lead_id"], "customer_state.stage": old}, {"$set": {"customer_state.stage": new}}
            )
            counts["leads"] += moved.modified_count

    # Everything else is a straight rename (and catches any lead with no deal).
    for old, new in LEGACY_STAGE_NAMES.items():
        leads = await db.leads.update_many({"customer_state.stage": old}, {"$set": {"customer_state.stage": new}})
        deals = await db.deals.update_many({"stage": old}, {"$set": {"stage": new}})
        counts["leads"] += leads.modified_count
        counts["deals"] += deals.modified_count
    return counts
