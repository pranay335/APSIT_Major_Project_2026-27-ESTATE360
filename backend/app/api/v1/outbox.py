"""Outbox — every message sent (or refused) to leads."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.channels.schemas import OutboxOut
from app.services.channels.service import get_outbox_item, list_outbox

router = APIRouter()


@router.get("", response_model=list[OutboxOut])
async def get_outbox(lead_id: str | None = None, limit: int = 50, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_outbox(db, lead_id=lead_id, limit=max(1, min(limit, 200)))


@router.get("/{outbox_id}", response_model=OutboxOut)
async def get_outbox_message(outbox_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    item = await get_outbox_item(db, outbox_id)
    if not item:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Message not found"}})
    return item
