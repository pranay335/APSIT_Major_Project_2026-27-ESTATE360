"""Lead Service business logic — Database_Design_V1.md §4.2-4.3,
SRS FR-LEAD-001 through FR-LEAD-005.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.campaign.service import campaign_exists
from app.services.lead.dedup import find_existing_lead, normalize_phone
from app.services.lead.schemas import (
    Consent,
    CustomerState,
    Disposition,
    LeadCreate,
    LeadOut,
    LeadStage,
    PreLeadCreate,
    PreLeadOut,
)


class InvalidCampaignError(ValueError):
    """Raised when campaign_id does not reference an existing Child Campaign
    — FR-CAM-003: Lead/Pre-Lead creation must fail validation, not silently
    accept an unattributed source."""


class LeadNotFoundError(ValueError):
    """Raised when a Pre-Lead is being logged against a lead_id that
    doesn't exist."""


async def _insert_pre_lead(
    db: AsyncIOMotorDatabase,
    *,
    lead_id,
    channel: str,
    campaign_id: str,
    raw_inquiry: str | None,
    disposition: str,
    contacted_at: datetime,
    utm_source: str | None = None,
    utm_medium: str | None = None,
    utm_campaign: str | None = None,
    utm_content: str | None = None,
    utm_term: str | None = None,
) -> dict:
    """Shared insert path for Database_Design_V1.md §4.3 — used both by
    create_lead's automatic touchpoint logging and by the manual
    POST /leads/{leadId}/pre-leads endpoint, so the two never drift."""
    doc = {
        "lead_id": lead_id,
        "channel": channel,
        "campaign_id": campaign_id,
        "contacted_at": contacted_at,
        "raw_inquiry": raw_inquiry,
        "disposition": disposition,
        "utm_source": utm_source,
        "utm_medium": utm_medium,
        "utm_campaign": utm_campaign,
        "utm_content": utm_content,
        "utm_term": utm_term,
        "created_at": contacted_at,
    }
    result = await db.pre_leads.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def create_lead(db: AsyncIOMotorDatabase, payload: LeadCreate) -> LeadOut:
    if not await campaign_exists(db, payload.campaign_id):
        raise InvalidCampaignError(f"campaign_id {payload.campaign_id!r} does not reference an existing campaign")

    now = datetime.now(timezone.utc)
    existing = await find_existing_lead(db, payload.phone, payload.email)

    if existing:
        # FR-LEAD-002: known customer, new touchpoint -> Pre-Lead only, no new Lead.
        await _insert_pre_lead(
            db,
            lead_id=existing["_id"],
            channel=payload.channel,
            campaign_id=payload.campaign_id,
            raw_inquiry=payload.raw_inquiry,
            disposition=Disposition.REPEAT_CONTACT.value,
            contacted_at=now,
            utm_source=payload.utm_source,
            utm_medium=payload.utm_medium,
            utm_campaign=payload.utm_campaign,
            utm_content=payload.utm_content,
            utm_term=payload.utm_term,
        )
        # Latest-touch attribution updates on every new touchpoint; original
        # (first-touch) is never rewritten (spec §9/§32 Rule 3).
        await db.leads.update_one(
            {"_id": existing["_id"]},
            {"$set": {"latest_campaign_id": payload.campaign_id, "updated_at": now}},
        )
        existing["latest_campaign_id"] = payload.campaign_id
        return to_out(existing, deduplicated=True)

    # FR-LEAD-001/003: new Lead + initial Pre-Lead.
    lead_doc = {
        "name": payload.name,
        "phone": normalize_phone(payload.phone),
        "email": payload.email,
        "campaign_id": payload.campaign_id,
        "original_campaign_id": payload.campaign_id,
        "latest_campaign_id": payload.campaign_id,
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

    await _insert_pre_lead(
        db,
        lead_id=result.inserted_id,
        channel=payload.channel,
        campaign_id=payload.campaign_id,
        raw_inquiry=payload.raw_inquiry,
        disposition=Disposition.FIRST_CONTACT.value,
        contacted_at=now,
        utm_source=payload.utm_source,
        utm_medium=payload.utm_medium,
        utm_campaign=payload.utm_campaign,
        utm_content=payload.utm_content,
        utm_term=payload.utm_term,
    )

    # TODO (Sprint 3+, FR-LEAD-004): dispatch LLM extraction of budget/config/
    # location/timeline from raw_inquiry, and emit `lead.created` onto the
    # event bus (System_Architecture_V1.md §5) once the Agent Runtime and
    # Redis Streams wiring exist (Sprint 4-5 per Project_Plan_V1.md).

    return to_out(lead_doc, deduplicated=False)


async def get_lead(db: AsyncIOMotorDatabase, lead_id: str) -> dict | None:
    return await db.leads.find_one({"_id": ObjectId(lead_id)})


async def list_pre_leads(db: AsyncIOMotorDatabase, lead_id: str) -> list[dict]:
    """GET /leads/{leadId}/pre-leads — API_Specification_V1.md §4.
    Ordered by contacted_at desc, per Database_Design_V1.md §7 index."""
    cursor = db.pre_leads.find({"lead_id": ObjectId(lead_id)}).sort([("contacted_at", -1), ("_id", -1)])
    return [doc async for doc in cursor]


async def add_manual_pre_lead(db: AsyncIOMotorDatabase, lead_id: str, payload: PreLeadCreate) -> PreLeadOut:
    """POST /leads/{leadId}/pre-leads — manually log a touchpoint (e.g. a
    staff-logged walk-in) against an existing Lead."""
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    if not await campaign_exists(db, payload.campaign_id):
        raise InvalidCampaignError(f"campaign_id {payload.campaign_id!r} does not reference an existing campaign")

    now = datetime.now(timezone.utc)
    doc = await _insert_pre_lead(
        db,
        lead_id=ObjectId(lead_id),
        channel=payload.channel.value,
        campaign_id=payload.campaign_id,
        raw_inquiry=payload.raw_inquiry,
        disposition=payload.disposition.value,
        contacted_at=now,
        utm_source=payload.utm_source,
        utm_medium=payload.utm_medium,
        utm_campaign=payload.utm_campaign,
        utm_content=payload.utm_content,
        utm_term=payload.utm_term,
    )
    await db.leads.update_one(
        {"_id": ObjectId(lead_id)},
        {"$set": {"latest_campaign_id": payload.campaign_id, "updated_at": now}},
    )
    return pre_lead_to_out(doc)


async def list_leads(
    db: AsyncIOMotorDatabase, *, stage: str | None = None, campaign_id: str | None = None, limit: int = 50
) -> list[dict]:
    """GET /leads — API_Specification_V1.md §4. Filter by
    customerState.stage and/or campaign_id (matches a Lead's own
    campaign_id — the campaign it's currently attributed to; used by
    Campaign Detail's "View All Leads" link)."""
    query: dict = {}
    if stage:
        query["customer_state.stage"] = stage
    if campaign_id:
        query["campaign_id"] = campaign_id
    cursor = db.leads.find(query).sort("created_at", -1).limit(limit)
    leads = [doc async for doc in cursor]

    if leads:
        lead_ids = [doc["_id"] for doc in leads]
        pipeline = [
            {"$match": {"lead_id": {"$in": lead_ids}}},
            {"$group": {"_id": "$lead_id", "count": {"$sum": 1}}},
        ]
        counts = {row["_id"]: row["count"] async for row in db.pre_leads.aggregate(pipeline)}
        for doc in leads:
            doc["pre_lead_count"] = counts.get(doc["_id"], 0)

    return leads


def to_out(doc: dict, deduplicated: bool = False) -> LeadOut:
    return LeadOut(
        id=str(doc["_id"]),
        name=doc["name"],
        phone=doc["phone"],
        email=doc.get("email"),
        campaign_id=doc["campaign_id"],
        original_campaign_id=doc.get("original_campaign_id", doc["campaign_id"]),
        latest_campaign_id=doc.get("latest_campaign_id", doc["campaign_id"]),
        customer_state=CustomerState(**doc["customer_state"]),
        consent=Consent(**doc["consent"]),
        lead_score=doc.get("lead_score", 0),
        win_probability=doc.get("win_probability"),
        deduplicated=deduplicated,
        pre_lead_count=doc.get("pre_lead_count", 0),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


def pre_lead_to_out(doc: dict) -> PreLeadOut:
    return PreLeadOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        channel=doc["channel"],
        campaign_id=doc["campaign_id"],
        contacted_at=doc["contacted_at"],
        raw_inquiry=doc.get("raw_inquiry"),
        disposition=doc["disposition"],
        utm_source=doc.get("utm_source"),
        utm_medium=doc.get("utm_medium"),
        utm_campaign=doc.get("utm_campaign"),
        utm_content=doc.get("utm_content"),
        utm_term=doc.get("utm_term"),
        created_at=doc["created_at"],
    )
