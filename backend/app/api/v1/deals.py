"""Deal endpoints — API_Specification_V1.md §7. No POST /deals: a Deal is
created automatically when a Lead reaches Qualified, via the Agent
Runtime (agent_runtime/service.py), not a manual creation call.
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId
from pydantic import BaseModel

from app.db.mongo import get_db
from app.services.llm.client import LLMClient, get_llm
from app.services.deal.schemas import DealOut, DealStageUpdate, DealValueUpdate
from app.services.deal.service import (
    DealNotFoundError,
    DealStageBlockedByGovernanceError,
    InvalidDealStageTransitionError,
    UnitSelectionError,
    get_deal,
    select_unit,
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


class SelectUnitIn(BaseModel):
    unit_id: str
    actor: str = "Manual"


@router.put("/{deal_id}/selected-unit")
async def put_selected_unit(deal_id: str, payload: SelectUnitIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Choose (or change) the property this deal is about. The site visit, quotation and booking follow it."""
    try:
        out = await select_unit(db, deal_id, payload.unit_id, actor=payload.actor)
    except DealNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except UnitSelectionError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_select", "message": str(e)}})
    return {"deal": out["deal"].model_dump(mode="json"), "quotation_stale": out["quotation_stale"]}


class ConfirmUnitIn(BaseModel):
    unit_id: str | None = None  # default: the property currently selected (the top match)
    actor: str = "Manual"


@router.post("/{deal_id}/confirm-unit")
async def post_confirm_unit(
    deal_id: str, payload: ConfirmUnitIn, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)
):
    """A person confirms the property, and the site visit starts by itself: the lead is sent time options
    (when the deal is Qualified, no visit is booked and none is already on offer)."""
    from app.services.visit_agent.service import VisitAgentError, get_pending_invitation, offer_slots_now

    deal = await db.deals.find_one({"_id": ObjectId(deal_id)}) if ObjectId.is_valid(deal_id) else None
    if not deal:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": f"Deal {deal_id!r} does not exist"}})
    unit_id = payload.unit_id or deal.get("confirmed_unit_id") or next(iter(deal.get("units_of_interest") or []), None)
    if not unit_id:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_select", "message": "There is no property to confirm yet — select one first."}})
    try:
        out = await select_unit(db, deal_id, str(unit_id), actor=payload.actor)
    except UnitSelectionError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_select", "message": str(e)}})

    visit = "not_needed"
    if deal["stage"] == "Qualified":
        if await db.site_visits.find_one({"deal_id": deal["_id"]}):
            visit = "already_booked"
        elif await get_pending_invitation(db, deal["lead_id"]):
            visit = "already_offered"
        else:
            try:
                await offer_slots_now(db, llm, str(deal["lead_id"]))
                visit = "offered"
            except VisitAgentError as e:
                visit = f"not_offered: {e}"
    return {"deal": out["deal"].model_dump(mode="json"), "quotation_stale": out["quotation_stale"], "visit": visit}


@router.patch("/{deal_id}/value", response_model=DealOut)
async def patch_deal_value(deal_id: str, payload: DealValueUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_deal_value(db, deal_id, payload.deal_value)
    except DealNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
