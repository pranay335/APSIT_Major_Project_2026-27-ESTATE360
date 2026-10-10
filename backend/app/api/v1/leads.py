"""Lead & Pre-Lead endpoints — API_Specification_V1.md §4."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.qualified_email import send_qualified_email
from app.services.agent_runtime.service import attach_matched_units, run_qualification_agent
from app.services.deal.service import (
    DealStageBlockedByGovernanceError,
    InvalidDealStageTransitionError,
    get_or_create_deal,
)
from app.services.lead.lifecycle import list_stage_events
from app.services.lead.schemas import (
    ConsentUpdate,
    LeadCreate,
    LeadOut,
    PreferencesUpdate,
    PreLeadCreate,
    PreLeadOut,
    ScoreBreakdown,
    LeadStage,
    StageChange,
    StageEventOut,
)
from app.services.lead.stage_actions import InvalidStageTransitionError, change_lead_stage
from app.services.lead.service import (
    InvalidCampaignError,
    LeadNotFoundError,
    add_manual_pre_lead,
    create_lead,
    get_lead,
    get_score_breakdown,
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
    doc["pre_lead_count"] = await db.pre_leads.count_documents({"lead_id": doc["_id"]})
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
        lead = await update_preferences(db, lead_id, payload)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    # Newly captured preferences may now fit real inventory — attach it to
    # the lead's open deal so a quotation or booking can reference a unit.
    await attach_matched_units(db, lead_id)
    return lead


@router.post("/{lead_id}/stage", response_model=LeadOut)
async def post_lead_stage(lead_id: str, payload: StageChange, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Manual lifecycle move (e.g. to Nurturing or Lost). A lead with an open
    Deal moves through the Deal so the two never disagree."""
    try:
        updated = await change_lead_stage(db, lead_id, payload.stage, actor=payload.actor)
        if payload.stage == LeadStage.QUALIFIED:
            fresh = await get_lead(db, lead_id)
            matches = await find_matching_units(db, fresh)
            await get_or_create_deal(db, lead_id, unit_ids=[m.unit_id for m in matches])
            await send_qualified_email(db, lead_id, matches=matches)
        return to_out(updated)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except (InvalidStageTransitionError, InvalidDealStageTransitionError) as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_transition", "message": str(e)}})
    except DealStageBlockedByGovernanceError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})


@router.get("/{lead_id}/score-breakdown", response_model=ScoreBreakdown)
async def get_lead_score_breakdown(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_score_breakdown(db, lead_id)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.get("/{lead_id}/stage-history", response_model=list[StageEventOut])
async def get_stage_history(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    if not await get_lead(db, lead_id):
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return [
        StageEventOut(
            id=str(e["_id"]), lead_id=str(e["lead_id"]), from_stage=e["from_stage"], to_stage=e["to_stage"],
            reason=e["reason"], actor=e["actor"], at=e["at"],
        )
        for e in await list_stage_events(db, lead_id)
    ]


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

@router.post("/{lead_id}/erase")
async def erase_lead_endpoint(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """A data-erasure request (DPDP): anonymise this lead's personal data and withdraw all consent.
    Deals, quotations, bookings and payments stay, with nothing that identifies the person."""
    from app.services.lead.erasure import erase_lead_personal_data
    try:
        return await erase_lead_personal_data(db, lead_id)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.delete("/{lead_id}", status_code=204)
async def delete_lead_endpoint(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    from app.services.lead.service import delete_lead_and_data
    success = await delete_lead_and_data(db, lead_id)
    if not success:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return None
