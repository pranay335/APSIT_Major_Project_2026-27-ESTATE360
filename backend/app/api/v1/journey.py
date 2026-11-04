"""One lead's buying journey and what is wrong with it - mounted under /leads."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.journey.service import get_journey
from app.services.recovery.service import get_recovery

router = APIRouter()


@router.get("/{lead_id}/journey")
async def lead_journey(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> dict:
    """Shortlist emailed -> home chosen (and how) -> confirmation call -> quotation -> site visit, with the status of each."""
    journey = await get_journey(db, lead_id)
    if journey is None:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return journey


@router.get("/{lead_id}/recovery")
async def lead_recovery(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> dict:
    """What is wrong with this lead and what a person can press to fix it (most urgent first; empty when healthy)."""
    recovery = await get_recovery(db, lead_id)
    if recovery is None:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return recovery
