"""Site Visit endpoints — API_Specification_V1.md §8, FR-VIS-001..005."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from typing import Literal

from pydantic import BaseModel, Field

from app.db.mongo import get_db
from app.services.deal.service import DealNotFoundError, InvalidDealStageTransitionError
from app.services.lead.service import LeadNotFoundError
from app.services.llm.client import LLMClient, get_llm
from app.services.visit_agent.confirmation import send_visit_confirmation
from app.services.site_visit.schemas import (
    SiteHeadReviewIn,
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


@router.get("/invitations")
async def get_invitations(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Slot invitations sent to a lead (newest first)."""
    from bson import ObjectId

    cursor = db.visit_invitations.find({"lead_id": ObjectId(lead_id)}).sort("created_at", -1)
    return [
        {"id": str(d["_id"]), "status": d["status"], "attempt": d["attempt"], "sends": d["sends"],
         "slots": d["slots"], "is_reschedule": bool(d.get("reschedule_visit_id")), "last_sent_at": d.get("last_sent_at"),
         "created_at": d["created_at"]}
        async for d in cursor
    ]


class OfferTimesIn(BaseModel):
    lead_id: str


@router.post("/invitations", status_code=201)
async def post_offer_times(
    payload: OfferTimesIn, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)
):
    """Send the lead a fresh set of time options now (replacing any open set) — the manual twin of the
    autonomous invitation."""
    from app.services.visit_agent.service import VisitAgentError, offer_slots_now

    try:
        return await offer_slots_now(db, llm, payload.lead_id)
    except VisitAgentError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_offer", "message": str(e)}})


@router.post("/{visit_id}/offer-new-times", status_code=201)
async def post_offer_new_times(visit_id: str, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)):
    """Offer the lead new times for an existing visit (a no-show, or a change of plan)."""
    from app.services.visit_agent.service import VisitAgentError, offer_slots_now

    try:
        visit = await get_site_visit(db, visit_id)
        return await offer_slots_now(db, llm, visit.lead_id, reschedule_visit_id=visit_id)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except VisitAgentError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "cannot_offer", "message": str(e)}})


async def _close_open_invitations(db: AsyncIOMotorDatabase, lead_id: str) -> None:
    from bson import ObjectId

    await db.visit_invitations.update_many({"lead_id": ObjectId(lead_id), "status": "pending"}, {"$set": {"status": "closed"}})


@router.post("", response_model=SiteVisitOut, status_code=201)
async def post_site_visit(payload: SiteVisitCreate, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        visit = await book_site_visit(
            db,
            lead_id=payload.lead_id,
            deal_id=payload.deal_id,
            unit_id=payload.unit_id,
            scheduled_at=payload.scheduled_at,
            assigned_agent_id=payload.assigned_agent_id,
        )
        # A person fixed the time, so time options already sent to the lead are moot.
        await _close_open_invitations(db, payload.lead_id)
        await send_visit_confirmation(db, visit.id)
        return visit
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
        visit = await reschedule_site_visit(db, visit_id, payload.scheduled_at)
        await _close_open_invitations(db, visit.lead_id)
        await send_visit_confirmation(db, visit.id, rescheduled=True)
        return visit
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except SiteVisitBlockedByGovernanceError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})


@router.post("/{visit_id}/site-head-review", response_model=SiteVisitOut, status_code=201)
async def post_site_head_review(
    visit_id: str,
    payload: SiteHeadReviewIn,
    db: AsyncIOMotorDatabase = Depends(get_db),
    llm: LLMClient | None = Depends(get_llm),
):
    """The site head records how the visit went. Asks the lead for feedback and
    decides once both are in (or after the wait)."""
    from app.services.visit_agent.service import VisitAgentError, submit_site_head_review

    try:
        return await submit_site_head_review(db, llm, visit_id, payload)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except VisitAgentError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "invalid_state", "message": str(e)}})


# ---- finishing the visit by hand: the manual twins of the lead's link and the Inbox ----------------------

class LeadFeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    intent: Literal["yes", "maybe", "no"]
    liked_unit_id: str | None = None
    comments: str | None = Field(default=None, max_length=1500)


class DecideIn(BaseModel):
    decision: Literal["positive", "nurture", "second_visit"]
    actor: str = "Manual"


def _visit_error(e: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail={"error": {"code": "invalid_state", "message": str(e)}})


@router.post("/{visit_id}/request-feedback")
async def post_request_feedback(visit_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Send the lead (or re-send) the feedback link."""
    from app.services.visit_agent.service import VisitAgentError, request_lead_feedback

    try:
        visit = await get_site_visit(db, visit_id)
        if not visit.site_head_review:
            raise VisitAgentError("Record the site head's review first — the lead is asked for feedback after it.")
        if visit.lead_feedback:
            raise VisitAgentError("The lead has already given feedback.")
        sent = await request_lead_feedback(db, visit_id, reminder=bool(visit.feedback_requested_at))
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except VisitAgentError as e:
        raise _visit_error(e)
    if not sent:
        raise HTTPException(status_code=409, detail={"error": {"code": "not_sent", "message": "The request could not be delivered — the lead may have no email or WhatsApp consent. Enter their feedback yourself instead."}})
    return {"sent": True}


@router.post("/{visit_id}/lead-feedback", response_model=SiteVisitOut, status_code=201)
async def post_lead_feedback(
    visit_id: str, payload: LeadFeedbackIn, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)
):
    """Staff enter the lead's feedback (e.g. given on a call) — the same record the lead's own link creates."""
    from app.services.visit_agent.service import VisitAgentError, record_lead_feedback

    try:
        await get_site_visit(db, visit_id)
        await record_lead_feedback(
            db, llm, visit_id, rating=payload.rating, liked_unit_id=payload.liked_unit_id, intent=payload.intent, comments=payload.comments
        )
        return await get_site_visit(db, visit_id)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except VisitAgentError as e:
        raise _visit_error(e)


class ConcludeIn(BaseModel):
    outcome: Literal["positive", "negative", "revisit"] = "positive"


class ConcludeForLeadIn(ConcludeIn):
    lead_id: str


@router.post("/conclude", response_model=SiteVisitOut)
async def post_conclude_for_lead(payload: ConcludeForLeadIn, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)):
    """The lead page's Conclude button: closes the open visit, or records one as held now when none was booked."""
    from app.services.visit_agent.service import VisitAgentError, conclude_for_lead

    try:
        return await conclude_for_lead(db, llm, payload.lead_id, payload.outcome)
    except VisitAgentError as e:
        raise _visit_error(e)


@router.post("/{visit_id}/conclude", response_model=SiteVisitOut)
async def post_conclude(visit_id: str, payload: ConcludeIn, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)):
    """Close the visit by hand: it happened, and it went well / badly / the lead wants another look."""
    from app.services.visit_agent.service import VisitAgentError, conclude_visit

    try:
        return await conclude_visit(db, llm, visit_id, payload.outcome)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except VisitAgentError as e:
        raise _visit_error(e)


@router.post("/{visit_id}/decide-now", response_model=SiteVisitOut)
async def post_decide_now(visit_id: str, db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)):
    """Don't wait for the lead's feedback — decide on the site head's review alone."""
    from app.services.visit_agent.service import VisitAgentError, try_evaluate

    try:
        visit = await get_site_visit(db, visit_id)
        if not visit.site_head_review:
            raise VisitAgentError("Record the site head's review first.")
        await try_evaluate(db, llm, visit_id, wait_for_lead=False)
        return await get_site_visit(db, visit_id)
    except SiteVisitNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except VisitAgentError as e:
        raise _visit_error(e)


@router.post("/{visit_id}/decide")
async def post_decide(visit_id: str, payload: DecideIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Settle a visit whose reviews were lukewarm or disagreed — the same decision the Inbox item offers."""
    from app.services.inbox.service import EscalationClosedError, EscalationNotFoundError, resolve
    from app.services.visit_agent import resolvers  # noqa: F401

    esc = await db.escalations.find_one({"type": "visit_reviews_conflict", "ref_id": visit_id, "status": "open"})
    if not esc:
        raise HTTPException(status_code=409, detail={"error": {"code": "invalid_state", "message": "This visit isn't waiting for a decision."}})
    try:
        return {"result": (await resolve(db, str(esc["_id"]), payload.decision, actor=payload.actor)).resolution}
    except (EscalationClosedError, EscalationNotFoundError) as e:
        raise _visit_error(e)
