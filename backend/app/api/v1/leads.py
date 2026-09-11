"""Lead & Pre-Lead endpoints — API_Specification_V1.md §4."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.lead.schemas import ConsentUpdate, LeadOut, LeadCreate, PreLeadCreate, PreLeadOut
from app.services.lead.service import (
    InvalidCampaignError,
    LeadNotFoundError,
    add_manual_pre_lead,
    create_lead,
    get_lead,
    list_leads,
    list_pre_leads,
    pre_lead_to_out,
    to_out,
    update_consent,
)

router = APIRouter()


@router.post("", response_model=LeadOut, status_code=201)
async def post_lead(payload: LeadCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_lead(db, payload)
    except InvalidCampaignError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_campaign", "message": str(e)}})


@router.get("", response_model=list[LeadOut])
async def get_leads(
    stage: str | None = None,
    campaign_id: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    docs = await list_leads(db, stage=stage, campaign_id=campaign_id)
    return [to_out(d) for d in docs]


@router.get("/{lead_id}", response_model=LeadOut)
async def get_lead_by_id(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    doc = await get_lead(db, lead_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return to_out(doc)


@router.patch("/{lead_id}/consent", response_model=LeadOut)
async def patch_consent(lead_id: str, payload: ConsentUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_consent(db, lead_id, payload)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.get("/{lead_id}/pre-leads", response_model=list[PreLeadOut])
async def get_pre_leads(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    if not await get_lead(db, lead_id):
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    docs = await list_pre_leads(db, lead_id)
    return [pre_lead_to_out(d) for d in docs]


@router.post("/{lead_id}/pre-leads", response_model=PreLeadOut, status_code=201)
async def post_pre_lead(lead_id: str, payload: PreLeadCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await add_manual_pre_lead(db, lead_id, payload)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except InvalidCampaignError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_campaign", "message": str(e)}})
