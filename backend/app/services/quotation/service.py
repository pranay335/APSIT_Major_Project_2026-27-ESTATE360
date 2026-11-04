"""Quotation Service — Database_Design_V1.md §4.7, FR-QUO-001..003.

crm.create_quotation is the Tool Registry's action (Agent_Architecture_V1.md
§4) marked "Governance-gated if discountPct > threshold" — real wiring of
check_discount_threshold (governance/rules.py), a rule that existed and
was tested since the Governance module was built but had no live caller
until now (same situation the high-value-deal gate and office-hours gate
were each in before Deal and Site Visit wired them up).
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import DealStageUpdate
from app.services.deal.service import (
    DealStageBlockedByGovernanceError,
    InvalidDealStageTransitionError,
    get_deal,
    update_deal_stage,
)
from app.services.governance.audit_log import write_entry as write_governance_entry
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.knowledge.service import get_unit
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead
from app.services.quotation.schemas import Charges, QuotationCreate, QuotationOut, QuotationStatus


class QuotationNotFoundError(ValueError):
    """Raised when quotation_id does not reference an existing Quotation."""


class QuotationNotPendingApprovalError(ValueError):
    """Raised when /approve is called on a Quotation that was never
    escalated (no discount, or already approved)."""


class QuotationDispatchBlockedError(ValueError):
    """Raised when dispatch is attempted on a Quotation still awaiting
    manager approval (FR-QUO-003) — mirrors the 423 governance_blocked
    pattern used for Deal stage changes and Site Visit bookings."""


class QuotationNotSentError(ValueError):
    """Raised when the buyer's approval is recorded for a Quotation that
    hasn't actually been sent to them."""


async def _move_deal(db: AsyncIOMotorDatabase, deal_id: str, stage: LeadStage, actor: str) -> None:
    """Move the Deal to `stage` as a side effect of a quotation event.
    Best-effort: a deal that's already there, has moved on, or is held back by
    the high-value governance gate must not stop the quotation action itself
    from succeeding."""
    try:
        await update_deal_stage(db, deal_id, DealStageUpdate(stage=stage, actor=actor))
    except (InvalidDealStageTransitionError, DealStageBlockedByGovernanceError):
        pass


async def create_quotation(
    db: AsyncIOMotorDatabase,
    payload: QuotationCreate,
    *,
    hold_for_confirmation: bool = False,
    extra: dict | None = None,
) -> QuotationOut:
    """`hold_for_confirmation` keeps the quotation as a Draft — nothing is sent
    and the deal doesn't move — until a person confirms it (the agent uses this)."""
    if not await get_lead(db, payload.lead_id):
        raise LeadNotFoundError(f"Lead {payload.lead_id!r} does not exist")
    await get_deal(db, payload.deal_id)  # raises DealNotFoundError
    await get_unit(db, payload.unit_id)  # raises UnitNotFoundError

    # FR-QUO-002 — version increments per re-quote on the same Deal.
    version = await db.quotations.count_documents({"deal_id": ObjectId(payload.deal_id)}) + 1

    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.QUOTATION_DISPATCH,
            proposed_by=payload.proposed_by,
            lead_id=payload.lead_id,
            deal_id=payload.deal_id,
            discount_pct=payload.discount_pct,
        ),
    )
    human_approval_required = decision.decision == Decision.ESCALATED

    discount_applied_amount = payload.base_price * (payload.discount_pct / 100)
    total_amount = (
        payload.base_price
        - discount_applied_amount
        + payload.charges.gst
        + payload.charges.registration
        + payload.charges.parking
        + payload.charges.amenity
    )

    now = datetime.now(timezone.utc)
    # FR-QUO-004 — "a quotation with zero discount shall be dispatched
    # automatically without requiring manager approval." Only an escalated
    # discount stays in Draft, awaiting FR-QUO-003's approval gate.
    doc = {
        "deal_id": ObjectId(payload.deal_id),
        "lead_id": ObjectId(payload.lead_id),
        "unit_id": ObjectId(payload.unit_id),
        "base_price": payload.base_price,
        "charges": payload.charges.model_dump(),
        "discount_pct": payload.discount_pct,
        "discount_applied_amount": discount_applied_amount,
        "total_amount": total_amount,
        "approval_ref": decision.audit_log_entry_id if human_approval_required else None,
        "human_approval_required": human_approval_required,
        "approved": False,
        "version": version,
        "status": QuotationStatus.DRAFT.value if (human_approval_required or hold_for_confirmation) else QuotationStatus.SENT.value,
        "sent_at": None if (human_approval_required or hold_for_confirmation) else now,
        "buyer_response": None,
        "awaiting_confirmation": hold_for_confirmation,
        "created_at": now,
        "updated_at": now,
        **(extra or {}),
    }
    result = await db.quotations.insert_one(doc)
    doc["_id"] = result.inserted_id

    # The Deal reaches "Quotation Sent" when a quotation actually goes out —
    # immediately here if no manager approval is needed; otherwise later, when
    # the discount is approved (approve_quotation) — never for a draft that's
    # still waiting on a manager.
    if not human_approval_required and not hold_for_confirmation:
        await _move_deal(db, payload.deal_id, LeadStage.QUOTATION_SENT, payload.proposed_by)

    return _to_out(doc)


async def get_quotation(db: AsyncIOMotorDatabase, quotation_id: str) -> QuotationOut:
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc:
        raise QuotationNotFoundError(f"Quotation {quotation_id!r} does not exist")
    return _to_out(doc)


async def list_quotations(
    db: AsyncIOMotorDatabase, *, deal_id: str | None = None, status: str | None = None
) -> list[QuotationOut]:
    query: dict = {}
    if deal_id:
        query["deal_id"] = ObjectId(deal_id)
    if status:
        query["status"] = status
    cursor = db.quotations.find(query).sort("created_at", -1)
    return [_to_out(doc) async for doc in cursor]


async def approve_quotation(db: AsyncIOMotorDatabase, quotation_id: str, approver_id: str) -> QuotationOut:
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc:
        raise QuotationNotFoundError(f"Quotation {quotation_id!r} does not exist")
    if not doc["human_approval_required"] or doc["approved"]:
        raise QuotationNotPendingApprovalError(f"Quotation {quotation_id!r} is not awaiting approval")

    now = datetime.now(timezone.utc)
    # Symmetric with FR-QUO-004: once cleared — whether by no discount at
    # creation, or by manager approval here — dispatch is automatic, not
    # yet another manual click.
    await db.quotations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"approved": True, "status": QuotationStatus.SENT.value, "sent_at": now, "updated_at": now}},
    )

    # FR-QUO-003 — a real, new governance audit entry recording who
    # approved it, same convention as Campaign's approve_campaign().
    await write_governance_entry(
        db,
        action_type=ActionType.QUOTATION_DISPATCH.value,
        proposed_by=approver_id,
        decision=Decision.ALLOWED,
        rules_checked=[],
        human_approval_required=False,
        subject_lead_id=str(doc["lead_id"]),
        subject_deal_id=str(doc["deal_id"]),
        approver_id=approver_id,
        approval_decision=f"Discount {doc['discount_pct']}% approved for Quotation {quotation_id}",
    )

    # Approval clears it to go out, and it was sent just above.
    await _move_deal(db, str(doc["deal_id"]), LeadStage.QUOTATION_SENT, approver_id)

    updated = await db.quotations.find_one({"_id": doc["_id"]})
    return _to_out(updated)


async def dispatch_quotation(db: AsyncIOMotorDatabase, quotation_id: str) -> QuotationOut:
    """Explicit re-send. create_quotation/approve_quotation already
    auto-dispatch once cleared (FR-QUO-003/004), so most Quotations never
    need this — it exists for an explicit resend, and is idempotent
    rather than clobbering the original sent_at."""
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc:
        raise QuotationNotFoundError(f"Quotation {quotation_id!r} does not exist")
    if doc["human_approval_required"] and not doc["approved"]:
        raise QuotationDispatchBlockedError(
            f"Quotation {quotation_id!r} has a discount pending manager approval"
        )
    if doc["status"] == QuotationStatus.SENT.value:
        return _to_out(doc)

    now = datetime.now(timezone.utc)
    await db.quotations.update_one(
        {"_id": doc["_id"]}, {"$set": {"status": QuotationStatus.SENT.value, "sent_at": now, "updated_at": now}}
    )
    await _move_deal(db, str(doc["deal_id"]), LeadStage.QUOTATION_SENT, "system")
    updated = await db.quotations.find_one({"_id": doc["_id"]})
    return _to_out(updated)


async def accept_quotation(db: AsyncIOMotorDatabase, quotation_id: str, actor: str = "Manual") -> QuotationOut:
    """The buyer approved the quotation we sent. Marks it Accepted and moves
    the Deal to Quotation Approved — the step that unlocks booking. Only a
    quotation that has actually been sent can be approved; approving twice is
    harmless."""
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc:
        raise QuotationNotFoundError(f"Quotation {quotation_id!r} does not exist")
    if doc["status"] == QuotationStatus.ACCEPTED.value:
        return _to_out(doc)
    if doc["status"] != QuotationStatus.SENT.value:
        raise QuotationNotSentError(
            f"Quotation {quotation_id!r} is {doc['status']} — it must be sent to the buyer before they can approve it"
        )

    now = datetime.now(timezone.utc)
    await db.quotations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"status": QuotationStatus.ACCEPTED.value, "buyer_response": "approved", "updated_at": now}},
    )
    await _move_deal(db, str(doc["deal_id"]), LeadStage.QUOTATION_APPROVED, actor)
    updated = await db.quotations.find_one({"_id": doc["_id"]})
    return _to_out(updated)


def _to_out(doc: dict) -> QuotationOut:
    return QuotationOut(
        id=str(doc["_id"]),
        deal_id=str(doc["deal_id"]),
        lead_id=str(doc["lead_id"]),
        unit_id=str(doc["unit_id"]),
        base_price=doc["base_price"],
        charges=Charges(**doc["charges"]),
        discount_pct=doc["discount_pct"],
        discount_applied_amount=doc["discount_applied_amount"],
        total_amount=doc["total_amount"],
        approval_ref=doc.get("approval_ref"),
        human_approval_required=doc["human_approval_required"],
        approved=doc["approved"],
        version=doc["version"],
        kind=doc.get("kind"),
        status=QuotationStatus(doc["status"]),
        sent_at=doc.get("sent_at"),
        buyer_response=doc.get("buyer_response"),
        agent_generated=bool(doc.get("agent_generated")),
        awaiting_confirmation=bool(doc.get("awaiting_confirmation")),
        has_pdf=bool(doc.get("pdf")),
        quotation_no=f"Q-{str(doc['_id'])[-6:].upper()}",
        delivery_channels=list(doc.get("delivery_channels") or []),
        delivered_at=doc.get("delivered_at"),
        change_note=doc.get("change_note"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
