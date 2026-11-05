"""Deal Service — Database_Design_V1.md §4.4, FR-GOV-008 high-value gate.

A Deal is created automatically when a Lead reaches Qualified
(get_or_create_deal — called from agent_runtime/service.py when the
Qualification Agent advances a Lead into that stage). There is no manual
"create deal" endpoint; API_Specification_V1.md §7 itself lists no
POST /deals.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import ALLOWED_DEAL_STAGE_TRANSITIONS, TERMINAL_DEAL_STAGES, DealOut, DealStageUpdate
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.knowledge.schemas import AvailabilityStatus
from app.services.lead.lifecycle import set_lead_stage
from app.services.lead.schemas import LeadStage
from app.services.lead.scoring import compute_win_probability
from app.services.lead.service import recompute_scores


class DealNotFoundError(ValueError):
    """Raised when deal_id does not reference an existing Deal."""


class InvalidDealStageTransitionError(ValueError):
    """Raised when a requested stage change isn't a valid pipeline
    transition — same discipline as Campaign's status lifecycle."""


class DealStageBlockedByGovernanceError(ValueError):
    """Raised when Governance ESCALATES (not outright blocks) a stage
    transition — e.g. a >₹1Cr deal moving into Negotiation — requiring
    manager review before the transition is applied. Mirrors
    API_Specification_V1.md §7's `423 governance_blocked` response."""


async def get_or_create_deal(
    db: AsyncIOMotorDatabase, lead_id: str, *, unit_ids: list[str] | None = None
) -> DealOut:
    """Idempotent only with respect to an OPEN Deal — Database_Design_V1.md's
    relationship diagram models Lead:Deal as 1-to-many ("Lead 1───* Deal"),
    so a Lead whose only Deal is Lost or Won gets a genuinely new
    one here (re-engagement, or a repeat buyer), rather than resurrecting
    a closed Deal forever."""
    existing = await db.deals.find_one(
        {"lead_id": ObjectId(lead_id), "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}}
    )
    if existing:
        return _to_out(existing)

    now = datetime.now(timezone.utc)
    doc = {
        "lead_id": ObjectId(lead_id),
        "units_of_interest": unit_ids or [],
        "deal_value": None,
        "stage": LeadStage.QUALIFIED.value,
        "win_probability": compute_win_probability(LeadStage.QUALIFIED),
        "stalled_since": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.deals.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _to_out(doc)


async def get_deal_for_lead(db: AsyncIOMotorDatabase, lead_id: str) -> DealOut | None:
    """The Lead's open Deal if one exists, else its most recent closed
    one — never an arbitrary pick across multiple Deals."""
    doc = await db.deals.find_one(
        {"lead_id": ObjectId(lead_id), "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}}
    )
    if not doc:
        doc = await db.deals.find_one({"lead_id": ObjectId(lead_id)}, sort=[("updated_at", -1)])
    return _to_out(doc) if doc else None


async def get_deal(db: AsyncIOMotorDatabase, deal_id: str) -> DealOut:
    doc = await db.deals.find_one({"_id": ObjectId(deal_id)})
    if not doc:
        raise DealNotFoundError(f"Deal {deal_id!r} does not exist")
    return _to_out(doc)


async def list_deals(
    db: AsyncIOMotorDatabase,
    *,
    stage: str | None = None,
    min_value: float | None = None,
    lead_id: str | None = None,
) -> list[DealOut]:
    query: dict = {}
    if stage:
        query["stage"] = stage
    if min_value is not None:
        query["deal_value"] = {"$gte": min_value}
    if lead_id:
        query["lead_id"] = ObjectId(lead_id)
    cursor = db.deals.find(query).sort("updated_at", -1)
    return [_to_out(doc) async for doc in cursor]


async def list_stalled_deals(db: AsyncIOMotorDatabase) -> list[DealOut]:
    """FR-AGT-005. Always empty until a stall-detection process exists
    (no scheduler is wired up yet) — a real, honestly-empty query, not a
    fabricated one; it starts surfacing results the moment something
    begins setting `stalled_since`."""
    cursor = db.deals.find({"stalled_since": {"$ne": None}}).sort("stalled_since", 1)
    return [_to_out(doc) async for doc in cursor]


async def update_deal_stage(
    db: AsyncIOMotorDatabase, deal_id: str, payload: DealStageUpdate, *, bypass_high_value_gate: bool = False
) -> DealOut:
    """`bypass_high_value_gate` is for a manager's explicit approval of a >₹1 Cr deal."""
    doc = await db.deals.find_one({"_id": ObjectId(deal_id)})
    if not doc:
        raise DealNotFoundError(f"Deal {deal_id!r} does not exist")

    current_stage = LeadStage(doc["stage"])
    target_stage = payload.stage
    if target_stage not in ALLOWED_DEAL_STAGE_TRANSITIONS.get(current_stage, set()):
        raise InvalidDealStageTransitionError(
            f"Cannot transition Deal from {current_stage.value!r} to {target_stage.value!r}"
        )

    # FR-GOV-008 — a >₹1Cr deal reaching the commercial stage (a quotation
    # going out to the buyer) is governance-gated and needs manager review.
    # This is real wiring of an already-tested rule
    # (governance/rules.py:check_high_value_deal) that had no live caller
    # until now. Later stages (Quotation Approved, Booked) aren't re-gated.
    enters_commercial_stage = target_stage == LeadStage.QUOTATION_SENT
    if enters_commercial_stage and doc.get("deal_value") and not bypass_high_value_gate:
        decision = await evaluate(
            db,
            GovernanceCheckRequest(
                action_type=ActionType.DEAL_STAGE_CHANGE,
                proposed_by=payload.actor,
                deal_id=deal_id,
                deal_value=doc["deal_value"],
            ),
        )
        if decision.decision == Decision.ESCALATED:
            raise DealStageBlockedByGovernanceError(
                f"Deal value ₹{doc['deal_value']:,.0f} exceeds the manager-review threshold — awaiting approval"
            )

    now = datetime.now(timezone.utc)
    # FR-LEAD-007 — recomputed on every stage transition (the Deal's own
    # win_probability, distinct from the Lead's — a Deal's negotiation can
    # be trending differently than the Lead's overall engagement).
    win_probability = compute_win_probability(target_stage)
    await db.deals.update_one(
        {"_id": ObjectId(deal_id)},
        {"$set": {"stage": target_stage.value, "win_probability": win_probability, "updated_at": now}},
    )

    # Database_Design_V1.md §4.4: "Deal.stage mirrors Lead.customerState.stage
    # from Qualified onward" — a Deal stage change IS a Lead stage change,
    # not a separately-tracked pipeline. Without this, a Lead's own badge
    # (Lead List/Detail) would freeze at "Qualified" forever even once the
    # Deal reaches Booked/Won.
    await set_lead_stage(
        db, doc["lead_id"], target_stage,
        reason=f"Deal moved {current_stage.value} → {target_stage.value}", actor=payload.actor, now=now,
    )
    await recompute_scores(db, str(doc["lead_id"]))

    # FR-INV-003 — booking a Deal marks its units unavailable, an
    # auto-invoked side effect, not a separate manual step the user must
    # remember to do.
    # Only the unit(s) actually booked are taken off the market — the Deal's
    # units_of_interest is just the earlier shortlist. When a Booking exists it
    # is authoritative; the shortlist is the fallback for a manual stage move
    # that has no Booking behind it.
    if target_stage == LeadStage.BOOKED:
        booked = await db.bookings.find({"deal_id": ObjectId(deal_id)}).to_list(length=None)
        unit_ids = [b["unit_id"] for b in booked] or [ObjectId(u) for u in doc.get("units_of_interest") or []]
        if unit_ids:
            await db.property_units.update_many(
                {"_id": {"$in": unit_ids}},
                {"$set": {"availability_status": AvailabilityStatus.BOOKED.value, "updated_at": now}},
            )

    updated = await db.deals.find_one({"_id": ObjectId(deal_id)})
    return _to_out(updated)


async def update_deal_value(db: AsyncIOMotorDatabase, deal_id: str, deal_value: float) -> DealOut:
    if not await db.deals.find_one({"_id": ObjectId(deal_id)}):
        raise DealNotFoundError(f"Deal {deal_id!r} does not exist")
    now = datetime.now(timezone.utc)
    await db.deals.update_one({"_id": ObjectId(deal_id)}, {"$set": {"deal_value": deal_value, "updated_at": now}})
    updated = await db.deals.find_one({"_id": ObjectId(deal_id)})
    return _to_out(updated)


class UnitSelectionError(ValueError):
    """The chosen unit can't be selected for this deal (taken, booked, or the deal is closed)."""


async def set_preferred_visit(db: AsyncIOMotorDatabase, deal_id: str, at, text: str | None, *, source: str = "call") -> bool:
    """Remember the visit time the lead asked for. It is only a preference: the visit is booked later, after the
    estimate quotation, and only if that time is still a free slot. Returns False when the deal does not exist."""
    from datetime import datetime, timezone

    from bson import ObjectId

    if not ObjectId.is_valid(deal_id or ""):
        return False
    result = await db.deals.update_one(
        {"_id": ObjectId(deal_id)},
        {"$set": {"preferred_visit_at": at, "preferred_visit_text": text, "preferred_visit_source": source,
                  "updated_at": datetime.now(timezone.utc)}},
    )
    return result.matched_count == 1


def selection_source(actor: str) -> str:
    """How a home came to be chosen, from who recorded it: the lead tapped the email link, the voice agent took
    their answer on a call, or a person set it by hand."""
    a = (actor or "").lower()
    if "email" in a or "buyer" in a:
        return "email"
    if "voice" in a or "call" in a:
        return "call"
    return "manual"


async def select_unit(db: AsyncIOMotorDatabase, deal_id: str, unit_id: str, *, actor: str = "Manual") -> dict:
    """The property this deal is about: put it first on the shortlist and remember it as the confirmed unit, so the
    site visit, quotation and booking all use it. A unit already booked or sold can't be chosen. Returns the deal and
    whether an already-sent quotation is now for a different unit."""
    from datetime import datetime, timezone

    from bson import ObjectId

    deal = await db.deals.find_one({"_id": ObjectId(deal_id)}) if ObjectId.is_valid(deal_id) else None
    if not deal:
        raise DealNotFoundError(f"Deal {deal_id!r} does not exist")
    if deal["stage"] in (LeadStage.BOOKED.value, LeadStage.WON.value, LeadStage.LOST.value):
        raise UnitSelectionError(f"This deal is already {deal['stage']}, so its property can't be changed.")
    if await db.bookings.find_one({"deal_id": deal["_id"]}):
        raise UnitSelectionError("This deal already has a booking.")
    unit = await db.property_units.find_one({"_id": ObjectId(unit_id)}) if ObjectId.is_valid(unit_id) else None
    if not unit:
        raise UnitSelectionError("That unit doesn't exist.")
    shortlisted = [str(u) for u in deal.get("units_of_interest") or []]
    status = unit.get("availability_status", "Available")
    if status in ("Booked", "Sold") or (status in ("Reserved", "OnHold") and unit_id not in shortlisted):
        raise UnitSelectionError(f"That unit is {status}, so it can't be selected.")

    now = datetime.now(timezone.utc)
    ordered = [unit_id] + [u for u in shortlisted if u != unit_id]
    await db.deals.update_one(
        {"_id": deal["_id"]},
        {"$set": {
            "units_of_interest": ordered, "confirmed_unit_id": unit_id, "updated_at": now,
            # Provenance: the CRM shows how and when the home was chosen. Re-choosing the same home by another
            # route (a call confirming the email choice) keeps the first record.
            **({} if deal.get("confirmed_unit_id") == unit_id and deal.get("confirmed_unit_source") else {
                "confirmed_unit_source": selection_source(actor), "confirmed_unit_at": now, "confirmed_unit_by": actor}),
        }},
    )
    source = selection_source(actor)
    if source != "call":
        # The lead (or a person) settled it another way, so a confirmation call still pending has nothing left to ask.
        # (A choice made BY the call is left alone: the call's own end-of-call record settles it.)
        await db.property_calls.update_many(
            {"deal_id": deal["_id"], "status": "calling"},
            {"$set": {"status": "done", "outcome": f"selected_by_{source}", "updated_at": now}},
        )
    # What is still to happen should point at the new unit: the options not yet answered, and a visit not yet held.
    await db.visit_invitations.update_many({"deal_id": deal["_id"], "status": "pending"}, {"$set": {"unit_id": unit_id}})
    await db.site_visits.update_many(
        {"deal_id": deal["_id"], "evaluation": {"$exists": False}, "site_head_review": {"$exists": False}}, {"$set": {"unit_id": unit_id}}
    )
    stale = await db.quotations.count_documents(
        {"deal_id": deal["_id"], "unit_id": {"$ne": unit_id}, "status": {"$in": ["Sent", "Accepted"]}}
    ) > 0
    return {"deal": _to_out(await db.deals.find_one({"_id": deal["_id"]})), "quotation_stale": stale}


def _to_out(doc: dict) -> DealOut:
    return DealOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        units_of_interest=doc.get("units_of_interest", []),
        confirmed_unit_id=doc.get("confirmed_unit_id"),
        confirmed_unit_source=doc.get("confirmed_unit_source"),
        confirmed_unit_at=doc.get("confirmed_unit_at"),
        preferred_visit_at=doc.get("preferred_visit_at"),
        preferred_visit_text=doc.get("preferred_visit_text"),
        preferred_visit_source=doc.get("preferred_visit_source"),
        deal_value=doc.get("deal_value"),
        stage=LeadStage(doc["stage"]),
        win_probability=doc.get("win_probability"),
        stalled_since=doc.get("stalled_since"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
