"""Deal endpoints — API_Specification_V1.md §7. No POST /deals: a Deal is
created automatically when a Lead reaches Qualified, via the Agent
Runtime (agent_runtime/service.py), not a manual creation call.
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.deal.schemas import DealOut, DealStageUpdate, DealValueUpdate
from app.services.deal.service import (
    DealNotFoundError,
    DealStageBlockedByGovernanceError,
    InvalidDealStageTransitionError,
    get_deal,
    list_deals,
    list_stalled_deals,
    update_deal_stage,
    update_deal_value,
)

router = APIRouter()


@router.get("", response_model=list[DealOut])
async def get_deals(
    stage: str | None = None,
    min_value: float | None = None,
    lead_id: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    return await list_deals(db, stage=stage, min_value=min_value, lead_id=lead_id)


@router.get("/stalled", response_model=list[DealOut])
async def get_stalled_deals(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_stalled_deals(db)


@router.get("/{deal_id}", response_model=DealOut)
async def get_deal_by_id(deal_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_deal(db, deal_id)
    except DealNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.patch("/{deal_id}/stage", response_model=DealOut)
async def patch_deal_stage(deal_id: str, payload: DealStageUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_deal_stage(db, deal_id, payload)
    except DealNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except InvalidDealStageTransitionError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_transition", "message": str(e)}})
    except DealStageBlockedByGovernanceError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})


@router.patch("/{deal_id}/value", response_model=DealOut)
async def patch_deal_value(deal_id: str, payload: DealValueUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_deal_value(db, deal_id, payload.deal_value)
    except DealNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
