"""One lead's buying journey - mounted under /leads, so the path is /leads/{lead_id}/journey."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.journey.service import get_journey

router = APIRouter()


@router.get("/{lead_id}/journey")
async def lead_journey(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> dict:
    """Shortlist emailed -> home chosen (and how) -> confirmation call -> quotation -> site visit, with the status of each."""
    journey = await get_journey(db, lead_id)
    if journey is None:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return journey
