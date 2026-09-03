"""Lead Service business logic — Database_Design_V1.md §4.2-4.3,
SRS FR-LEAD-001 through FR-LEAD-005.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.campaign.service import campaign_exists
from app.services.lead.dedup import find_existing_lead, normalize_phone
from app.services.lead.schemas import Consent, CustomerState, LeadCreate, LeadOut, LeadStage


class InvalidCampaignError(ValueError):
    """Raised when campaign_id does not reference an existing Child Campaign
    — FR-CAM-003: Lead/Pre-Lead creation must fail validation, not silently
    accept an unattributed source."""


async def create_lead(db: AsyncIOMotorDatabase, payload: LeadCreate) -> LeadOut:
    if not await campaign_exists(db, payload.campaign_id):
        raise InvalidCampaignError(f"campaign_id {payload.campaign_id!r} does not reference an existing campaign")

    now = datetime.now(timezone.utc)
    existing = await find_existing_lead(db, payload.phone, payload.email)

    if existing:
        # FR-LEAD-002: known customer, new touchpoint -> Pre-Lead only, no new Lead.
        await db.pre_leads.insert_one(
            {
                "lead_id": existing["_id"],
                "channel": payload.channel,
                "campaign_id": payload.campaign_id,
                "contacted_at": now,
                "raw_inquiry": payload.raw_inquiry,
                "disposition": "repeat_contact",
                "created_at": now,
            }
        )
        return to_out(existing, deduplicated=True)

    # FR-LEAD-001/003: new Lead + initial Pre-Lead.
    lead_doc = {
        "name": payload.name,
        "phone": normalize_phone(payload.phone),
        "email": payload.email,
        "campaign_id": payload.campaign_id,
        "customer_state": CustomerState(last_interaction_at=now).model_dump(),
        "consent": Consent().model_dump(),
        "lead_score": 0,
        "win_probability": None,
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }
    result = await db.leads.insert_one(lead_doc)
    lead_doc["_id"] = result.inserted_id

    await db.pre_leads.insert_one(
        {
            "lead_id": result.inserted_id,
            "channel": payload.channel,
            "campaign_id": payload.campaign_id,
            "contacted_at": now,
            "raw_inquiry": payload.raw_inquiry,
            "disposition": "first_contact",
            "created_at": now,
        }
    )

    # TODO (Sprint 3+, FR-LEAD-004): dispatch LLM extraction of budget/config/
    # location/timeline from raw_inquiry, and emit `lead.created` onto the
    # event bus (System_Architecture_V1.md §5) once the Agent Runtime and
    # Redis Streams wiring exist (Sprint 4-5 per Project_Plan_V1.md).

    return to_out(lead_doc, deduplicated=False)


async def get_lead(db: AsyncIOMotorDatabase, lead_id: str) -> dict | None:
    return await db.leads.find_one({"_id": ObjectId(lead_id)})


async def list_leads(db: AsyncIOMotorDatabase, *, stage: str | None = None, limit: int = 50) -> list[dict]:
    """GET /leads — API_Specification_V1.md §4. Filter by
    customerState.stage per the documented `?stage=` query param."""
    query: dict = {}
    if stage:
        query["customer_state.stage"] = stage
    cursor = db.leads.find(query).sort("created_at", -1).limit(limit)
    return [doc async for doc in cursor]


def to_out(doc: dict, deduplicated: bool = False) -> LeadOut:
    return LeadOut(
        id=str(doc["_id"]),
        name=doc["name"],
        phone=doc["phone"],
        email=doc.get("email"),
        campaign_id=doc["campaign_id"],
        customer_state=CustomerState(**doc["customer_state"]),
        consent=Consent(**doc["consent"]),
        lead_score=doc.get("lead_score", 0),
        win_probability=doc.get("win_probability"),
        deduplicated=deduplicated,
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
