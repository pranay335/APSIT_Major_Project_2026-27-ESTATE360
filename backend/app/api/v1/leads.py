"""Lead & Pre-Lead endpoints — API_Specification_V1.md §4."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.lead.schemas import LeadOut, LeadCreate
from app.services.lead.service import InvalidCampaignError, create_lead, get_lead, list_leads, to_out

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
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    docs = await list_leads(db, stage=stage)
    return [to_out(d) for d in docs]


@router.get("/{lead_id}", response_model=LeadOut)
async def get_lead_by_id(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    doc = await get_lead(db, lead_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return to_out(doc)
