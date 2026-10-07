"""Campaign endpoints — API_Specification_V1.md §5."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.campaign.schemas import (
    AcquisitionBreakdown,
    CampaignApprovalAction,
    CampaignCreate,
    CampaignHealth,
    CampaignIntelligence,
    CampaignOut,
    CampaignPerformance,
    CampaignStatusUpdate,
    CampaignTimeline,
    CampaignUpdate,
    ChannelPerformance,
    CrossChannelAttribution,
    Funnel,
    FunnelHealth,
    LeadAttribution,
    TargetProgress,
    UtmMappingResult,
)
from app.services.campaign.optimization import OptimizationReport, build_optimization_report
from app.services.campaign.service import (
    ApprovalRequiredError,
    InvalidStatusTransitionError,
    ParentNotApprovedError,
    SpendExceedsBudgetError,
    approve_campaign,
    create_campaign,
    get_acquisition_breakdown,
    get_campaign,
    get_campaign_health,
    get_campaign_intelligence,
    get_campaign_performance,
    get_campaign_timeline,
    get_channel_performance,
    get_children,
    get_cross_channel_attribution,
    get_funnel,
    get_funnel_health,
    get_leads_for_campaign,
    get_target_progress,
    list_campaigns,
    map_utm,
    reject_campaign,
    submit_for_approval,
    to_out,
    transition_status,
    update_campaign,
)

router = APIRouter()


def _not_found():
    return HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Campaign not found"}})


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
    status: str | None = None,
    project_id: str | None = None,
    channel: str | None = None,
    source: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    docs = await list_campaigns(
        db, campaign_type=type, parent_id=parent_id, status=status,
        project_id=project_id, channel=channel, source=source,
    )
    return [to_out(d) for d in docs]


@router.get("/map-utm", response_model=UtmMappingResult)
async def get_utm_mapping(
    utm_campaign: str | None = None,
    utm_source: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    return await map_utm(db, utm_campaign=utm_campaign, utm_source=utm_source)


@router.get("/optimization", response_model=OptimizationReport)
async def get_campaign_optimization(db: AsyncIOMotorDatabase = Depends(get_db)):
    """Campaign Optimization Agent — deterministic analysis of every child
    campaign's real performance, with an explained recommendation for where
    an underperformer's unspent budget could move. Declared before
    /{campaign_id} so "optimization" isn't parsed as a campaign id."""
    return await build_optimization_report(db)


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign_by_id(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    doc = await get_campaign(db, campaign_id)
    if not doc:
        raise _not_found()
    return to_out(doc)


@router.patch("/{campaign_id}", response_model=CampaignOut)
async def patch_campaign(campaign_id: str, payload: CampaignUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    if not await get_campaign(db, campaign_id):
        raise _not_found()
    try:
        doc = await update_campaign(db, campaign_id, payload)
    except SpendExceedsBudgetError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "spend_exceeds_budget", "message": str(e)}})
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_campaign_update", "message": str(e)}})
    return to_out(doc)


@router.post("/{campaign_id}/status", response_model=CampaignOut)
async def post_campaign_status(campaign_id: str, payload: CampaignStatusUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        doc = await transition_status(db, campaign_id, payload.status)
    except ParentNotApprovedError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "parent_not_approved", "message": str(e)}})
    except InvalidStatusTransitionError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_status_transition", "message": str(e)}})
    except ApprovalRequiredError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "approval_required", "message": str(e)}})
    except ValueError as e:
        raise _not_found() if "does not exist" in str(e) else HTTPException(
            status_code=400, detail={"error": {"code": "invalid_status_transition", "message": str(e)}}
        )
    return to_out(doc)


@router.post("/{campaign_id}/submit-for-approval", response_model=CampaignOut)
async def post_submit_for_approval(campaign_id: str, payload: CampaignApprovalAction, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        doc = await submit_for_approval(db, campaign_id, actor=payload.actor)
    except ParentNotApprovedError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "parent_not_approved", "message": str(e)}})
    except InvalidStatusTransitionError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_status_transition", "message": str(e)}})
    except ValueError:
        raise _not_found()
    return to_out(doc)


@router.post("/{campaign_id}/approve", response_model=CampaignOut)
async def post_approve_campaign(campaign_id: str, payload: CampaignApprovalAction, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        doc = await approve_campaign(db, campaign_id, actor=payload.actor, comment=payload.comment)
    except ApprovalRequiredError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "approval_required", "message": str(e)}})
    except ValueError:
        raise _not_found()
    return to_out(doc)


@router.post("/{campaign_id}/reject", response_model=CampaignOut)
async def post_reject_campaign(campaign_id: str, payload: CampaignApprovalAction, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        doc = await reject_campaign(db, campaign_id, actor=payload.actor, comment=payload.comment)
    except ApprovalRequiredError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "approval_required", "message": str(e)}})
    except ValueError:
        raise _not_found()
    return to_out(doc)


@router.get("/{campaign_id}/performance", response_model=CampaignPerformance)
async def get_campaign_performance_route(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_campaign_performance(db, campaign_id)


@router.get("/{campaign_id}/target-progress", response_model=TargetProgress)
async def get_campaign_target_progress(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_target_progress(db, campaign_id)
    except ValueError:
        raise _not_found()


@router.get("/{campaign_id}/health", response_model=CampaignHealth)
async def get_campaign_health_route(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_campaign_health(db, campaign_id)
    except ValueError:
        raise _not_found()


@router.get("/{campaign_id}/funnel", response_model=Funnel)
async def get_campaign_funnel(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_funnel(db, campaign_id)
    except ValueError:
        raise _not_found()


@router.get("/{campaign_id}/funnel-health", response_model=FunnelHealth)
async def get_campaign_funnel_health(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_funnel_health(db, campaign_id)
    except ValueError:
        raise _not_found()


@router.get("/{campaign_id}/acquisition", response_model=AcquisitionBreakdown)
async def get_campaign_acquisition(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_acquisition_breakdown(db, campaign_id)


@router.get("/{campaign_id}/leads", response_model=list[LeadAttribution])
async def get_campaign_leads(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_leads_for_campaign(db, campaign_id)


@router.get("/{campaign_id}/attribution", response_model=CrossChannelAttribution)
async def get_campaign_attribution(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_cross_channel_attribution(db, campaign_id)


@router.get("/{campaign_id}/timeline", response_model=CampaignTimeline)
async def get_campaign_timeline_route(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_campaign_timeline(db, campaign_id)
    except ValueError:
        raise _not_found()


@router.get("/{campaign_id}/intelligence", response_model=CampaignIntelligence)
async def get_campaign_intelligence_route(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_campaign_intelligence(db, campaign_id)
    except ValueError:
        raise _not_found()


@router.get("/{campaign_id}/children", response_model=list[CampaignOut])
async def get_campaign_children(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    docs = await get_children(db, campaign_id)
    return [to_out(d) for d in docs]


@router.get("/{campaign_id}/channels", response_model=list[ChannelPerformance])
async def get_campaign_channels(campaign_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_channel_performance(db, campaign_id)
