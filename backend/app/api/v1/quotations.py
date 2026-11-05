"""Quotation endpoints — API_Specification_V1.md §9, FR-QUO-001..003."""
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Response
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.db.mongo import get_db
from app.services.deal.service import DealNotFoundError
from app.services.knowledge.service import UnitNotFoundError
from app.services.lead.service import LeadNotFoundError
from app.services.quotation.schemas import QuotationAccept, QuotationApprove, QuotationCreate, QuotationOut
from app.services.quotation.service import (
    QuotationDispatchBlockedError,
    QuotationNotFoundError,
    QuotationNotPendingApprovalError,
    QuotationNotSentError,
    accept_quotation,
    approve_quotation,
    create_quotation,
    dispatch_quotation,
    get_quotation,
    list_quotations,
)

router = APIRouter()


class _Actor(BaseModel):
    actor: str = "Manual"


class PrepareIn(BaseModel):
    lead_id: str
    unit_id: str | None = None
    discount_pct: float = 0
    send_now: bool = True
    actor: str = "Manual"


@router.post("/prepare", status_code=201)
async def post_prepare(payload: PrepareIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Prepare the quotation for a lead after their site visit and (by default) send it to them now.
    The manual twin of the Quotation Agent: priced from the unit, with a PDF, governance-checked."""
    from app.services.quotation_agent.service import QuotationAgentError, prepare_now

    try:
        return await prepare_now(
            db, payload.lead_id, unit_id=payload.unit_id, discount_pct=payload.discount_pct,
            send_now=payload.send_now, actor=payload.actor,
        )
    except QuotationAgentError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_prepare", "message": str(e)}})


@router.post("", response_model=QuotationOut, status_code=201)
async def post_quotation(payload: QuotationCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        from app.services.quotation_agent.service import quotation_kind

        deal = await db.deals.find_one({"_id": ObjectId(payload.deal_id)}) if ObjectId.is_valid(payload.deal_id) else None
        return await create_quotation(db, payload, extra={"kind": await quotation_kind(db, deal)} if deal else None)
    except (LeadNotFoundError, DealNotFoundError, UnitNotFoundError) as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.get("", response_model=list[QuotationOut])
async def get_quotations(deal_id: str | None = None, status: str | None = None, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_quotations(db, deal_id=deal_id, status=status)


@router.get("/{quotation_id}", response_model=QuotationOut)
async def get_quotation_by_id(quotation_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_quotation(db, quotation_id)
    except QuotationNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.post("/{quotation_id}/approve", response_model=QuotationOut)
async def post_approve(quotation_id: str, payload: QuotationApprove, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await approve_quotation(db, quotation_id, payload.approver_id)
    except QuotationNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except QuotationNotPendingApprovalError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "not_pending_approval", "message": str(e)}})


@router.post("/{quotation_id}/accept", response_model=QuotationOut)
async def post_accept(quotation_id: str, payload: QuotationAccept, db: AsyncIOMotorDatabase = Depends(get_db)):
    """The buyer approved the quotation — moves the deal to Quotation Approved."""
    try:
        return await accept_quotation(db, quotation_id, payload.actor)
    except QuotationNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except QuotationNotSentError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "not_sent", "message": str(e)}})


@router.post("/{quotation_id}/dispatch", response_model=QuotationOut)
async def post_dispatch(quotation_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await dispatch_quotation(db, quotation_id)
    except QuotationNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except QuotationDispatchBlockedError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})


@router.get("/{quotation_id}/pdf")
async def get_quotation_pdf(quotation_id: str, download: bool = False, db: AsyncIOMotorDatabase = Depends(get_db)):
    """The quotation as a PDF. Shown inline (for the in-page preview) unless `?download=true`. A quotation made by
    hand has no PDF yet, so it is built on the first request."""
    from bson import ObjectId

    from app.services.quotation_agent.service import render_pdf

    try:
        doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    except Exception:
        doc = None
    if not doc:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Quotation not found"}})
    pdf = bytes(doc["pdf"]) if doc.get("pdf") else await render_pdf(db, doc)
    disposition = "attachment" if download else "inline"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="Quotation-{quotation_id[-6:].upper()}.pdf"',
                             "Cache-Control": "private, max-age=60"})


async def _decide(db, quotation_id: str, decision: str, actor: str):
    """Confirm or cancel an agent draft. Goes through the matching Inbox item when
    there is one, so the two can never disagree."""
    from app.services.inbox.service import EscalationClosedError, EscalationNotFoundError, resolve
    from app.services.quotation_agent import resolvers  # noqa: F401
    from app.services.quotation_agent.service import QuotationAgentError, cancel_draft, release

    esc = await db.escalations.find_one({"type": "quotation_confirm", "ref_id": quotation_id, "status": "open"})
    try:
        if esc:
            item = await resolve(db, str(esc["_id"]), decision, actor=actor)
            return {"result": item.resolution}
        if decision == "confirm":
            return {"result": await release(db, quotation_id, actor)}
        await cancel_draft(db, quotation_id)
        return {"result": "Cancelled."}
    except (QuotationAgentError, EscalationClosedError, EscalationNotFoundError) as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "invalid_state", "message": str(e)}})


@router.post("/{quotation_id}/confirm")
async def post_confirm(quotation_id: str, payload: _Actor, db: AsyncIOMotorDatabase = Depends(get_db)):
    """A person confirms the agent's draft: it is marked sent and forwarded to the lead."""
    return await _decide(db, quotation_id, "confirm", payload.actor)


@router.post("/{quotation_id}/cancel")
async def post_cancel(quotation_id: str, payload: _Actor, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await _decide(db, quotation_id, "cancel", payload.actor)
