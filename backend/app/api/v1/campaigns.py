"""Campaign endpoints — API_Specification_V1.md §5."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.campaign.schemas import CampaignCreate, CampaignOut, CampaignPerformance
from app.services.campaign.service import (
    create_campaign,
    get_campaign,
    get_campaign_performance,
    list_campaigns,
    to_out,
)

router = APIRouter()


@router.post("", response_model=CampaignOut, status_code=201)
async def post_campaign(payload: CampaignCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await create_campaign(db, payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_parent", "message": str(e)}})


@router.get("", response_model=list[CampaignOut])
async def get_campaigns(
    type: str | None = None,
    parent_id: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    docs = await list_campaigns(db, campaign_type=type, parent_id=parent_id)
    return [to_out(d) for d in docs]


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign_by_id(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    doc = await get_campaign(db, campaign_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Campaign not found"}})
    return to_out(doc)


@router.get("/{campaign_id}/performance", response_model=CampaignPerformance)
async def get_campaign_performance_route(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_campaign_performance(db, campaign_id)
