"""Campaign Service — Database_Design_V1.md §4.1, SRS FR-CAM-001/002/003/006."""
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.campaign.schemas import CampaignCreate, CampaignOut, CampaignPerformance, CampaignType


async def create_campaign(db: AsyncIOMotorDatabase, payload: CampaignCreate) -> CampaignOut:
    if payload.type == CampaignType.CHILD:
        parent = await get_campaign(db, payload.parent_id)
        if parent is None or parent["type"] != CampaignType.PARENT.value:
            raise ValueError(f"parent_id {payload.parent_id} does not reference an existing Parent Campaign")

    now = datetime.now(timezone.utc)
    doc = {
        "type": payload.type.value,
        "parent_id": payload.parent_id,
        "name": payload.name,
        "source_type": payload.source_type.value,
        "start_date": payload.start_date.isoformat(),
        "end_date": payload.end_date.isoformat() if payload.end_date else None,
        "budget": payload.budget,
        "expected_leads_target": payload.expected_leads_target,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.campaigns.insert_one(doc)
    doc["_id"] = result.inserted_id
    return to_out(doc)


async def get_campaign(db: AsyncIOMotorDatabase, campaign_id: str) -> dict | None:
    try:
        oid = ObjectId(campaign_id)
    except InvalidId:
        return None
    return await db.campaigns.find_one({"_id": oid})


async def campaign_exists(db: AsyncIOMotorDatabase, campaign_id: str) -> bool:
    """Used by Lead creation (FR-CAM-003) to validate campaign_id before
    accepting a new Lead/Pre-Lead."""
    doc = await get_campaign(db, campaign_id)
    return doc is not None


async def list_campaigns(
    db: AsyncIOMotorDatabase, *, campaign_type: str | None = None, parent_id: str | None = None
) -> list[dict]:
    query: dict = {}
    if campaign_type:
        query["type"] = campaign_type
    if parent_id:
        query["parent_id"] = parent_id
    cursor = db.campaigns.find(query)
    return [doc async for doc in cursor]


async def get_campaign_performance(db: AsyncIOMotorDatabase, campaign_id: str) -> CampaignPerformance:
    """FR-CAM-006 — leads generated, qualification rate, site visits,
    bookings, cost-per-lead for a Child Campaign."""
    leads_generated = await db.leads.count_documents({"campaign_id": campaign_id})

    qualified_or_beyond = {
        "customer_state.stage": {
            "$in": [
                "Qualified", "SiteVisitScheduled", "SiteVisitDone",
                "Negotiation", "Booked", "Registered",
            ]
        }
    }
    qualified_count = await db.leads.count_documents({"campaign_id": campaign_id, **qualified_or_beyond})
    qualification_rate = (qualified_count / leads_generated) if leads_generated else None

    booked_count = await db.leads.count_documents(
        {"campaign_id": campaign_id, "customer_state.stage": {"$in": ["Booked", "Registered"]}}
    )

    campaign = await get_campaign(db, campaign_id)
    cost_per_lead = None
    if campaign and campaign.get("budget") and leads_generated:
        cost_per_lead = campaign["budget"] / leads_generated

    return CampaignPerformance(
        campaign_id=campaign_id,
        leads_generated=leads_generated,
        qualification_rate=qualification_rate,
        site_visits=0,  # populated once Site Visit records exist (later sprint)
        bookings=booked_count,
        cost_per_lead=cost_per_lead,
    )


def to_out(doc: dict) -> CampaignOut:
    return CampaignOut(
        id=str(doc["_id"]),
        type=doc["type"],
        parent_id=doc.get("parent_id"),
        name=doc["name"],
        source_type=doc["source_type"],
        start_date=doc["start_date"],
        end_date=doc.get("end_date"),
        budget=doc.get("budget"),
        expected_leads_target=doc.get("expected_leads_target"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
