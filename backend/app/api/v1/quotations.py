"""Quotation endpoints — API_Specification_V1.md §9, FR-QUO-001..003."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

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


@router.post("", response_model=QuotationOut, status_code=201)
async def post_quotation(payload: QuotationCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_quotation(db, payload)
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
