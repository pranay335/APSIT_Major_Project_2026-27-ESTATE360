"""Site Visit endpoints — API_Specification_V1.md §8, FR-VIS-001..005."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.deal.service import DealNotFoundError, InvalidDealStageTransitionError
from app.services.lead.service import LeadNotFoundError
from app.services.site_visit.schemas import (
    SiteVisitAttendanceUpdate,
    SiteVisitCreate,
    SiteVisitFeedbackUpdate,
    SiteVisitOut,
    SiteVisitRescheduleRequest,
)
from app.services.site_visit.service import (
    MismatchedDealLeadError,
    SiteVisitBlockedByGovernanceError,
    SiteVisitNotFoundError,
    book_site_visit,
    get_site_visit,
    list_site_visits,
    log_feedback,
    mark_attendance,
    reschedule_site_visit,
)

router = APIRouter()


@router.post("", response_model=SiteVisitOut, status_code=201)
async def post_site_visit(payload: SiteVisitCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await book_site_visit(
            db,
            lead_id=payload.lead_id,
            deal_id=payload.deal_id,
            unit_id=payload.unit_id,
            scheduled_at=payload.scheduled_at,
            assigned_agent_id=payload.assigned_agent_id,
        )
    except (LeadNotFoundError, DealNotFoundError) as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except MismatchedDealLeadError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "mismatched_deal", "message": str(e)}})
    except InvalidDealStageTransitionError as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_transition", "message": str(e)}})
    except SiteVisitBlockedByGovernanceError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})


@router.get("", response_model=list[SiteVisitOut])
async def get_site_visits(
    date: str | None = None,
    assigned_agent_id: str | None = None,
    lead_id: str | None = None,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    return await list_site_visits(db, date_str=date, assigned_agent_id=assigned_agent_id, lead_id=lead_id)


@router.get("/{visit_id}", response_model=SiteVisitOut)
async def get_site_visit_by_id(visit_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_site_visit(db, visit_id)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.patch("/{visit_id}/attendance", response_model=SiteVisitOut)
async def patch_attendance(visit_id: str, payload: SiteVisitAttendanceUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await mark_attendance(db, visit_id, payload.attended)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.patch("/{visit_id}/feedback", response_model=SiteVisitOut)
async def patch_feedback(visit_id: str, payload: SiteVisitFeedbackUpdate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await log_feedback(db, visit_id, payload.feedback)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.post("/{visit_id}/reschedule", response_model=SiteVisitOut)
async def post_reschedule(visit_id: str, payload: SiteVisitRescheduleRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await reschedule_site_visit(db, visit_id, payload.scheduled_at)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except SiteVisitBlockedByGovernanceError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})
