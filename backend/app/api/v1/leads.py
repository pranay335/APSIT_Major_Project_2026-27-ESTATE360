"""Lead & Pre-Lead endpoints — API_Specification_V1.md §4."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.lead.schemas import LeadCreate, LeadOut
from app.services.lead.service import create_lead, get_lead, to_out

router = APIRouter()


@router.post("", response_model=LeadOut, status_code=201)
async def post_lead(payload: LeadCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await create_lead(db, payload)


@router.get("/{lead_id}", response_model=LeadOut)
async def get_lead_by_id(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    doc = await get_lead(db, lead_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return to_out(doc)
