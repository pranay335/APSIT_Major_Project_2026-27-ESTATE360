"""Lead & Pre-Lead endpoints — API_Specification_V1.md §4."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.agent_runtime.service import run_qualification_agent
from app.services.lead.schemas import ConsentUpdate, LeadOut, LeadCreate, PreferencesUpdate, PreLeadCreate, PreLeadOut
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
    update_preferences,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("", response_model=LeadOut, status_code=201)
async def post_lead(payload: LeadCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        lead = await create_lead(db, payload)
    except InvalidCampaignError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_campaign", "message": str(e)}})

    if not lead.deduplicated:
        # Auto-dispatch the Qualification Agent on lead.created, per
        # Agent_Architecture_V1.md §2 ("Invoked By: Runtime, on
        # lead.created"). A brand-new Lead has no consent granted yet, so
        # this will usually come back BLOCKED — that's the Governance
        # checkpoint working as designed, not a failure. A repeat
        # touchpoint (deduplicated=True) doesn't re-trigger; the existing
        # Lead's qualification history already covers it.
        #
        # Best-effort, synchronous dispatch — no real event bus (Redis
        # Streams) exists yet, so this never retries independently of the
        # HTTP request. A runtime failure must never break lead creation.
        try:
            await run_qualification_agent(db, lead.id)
        except Exception:
            logger.warning("Auto-dispatch of Qualification Agent failed for lead %s", lead.id, exc_info=True)

    return lead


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


@router.patch("/{lead_id}/preferences", response_model=LeadOut)
async def patch_preferences(lead_id: str, payload: PreferencesUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await update_preferences(db, lead_id, payload)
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
