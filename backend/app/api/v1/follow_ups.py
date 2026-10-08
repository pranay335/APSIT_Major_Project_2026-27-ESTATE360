"""Follow-up / Nurture Agent endpoints.

    GET  /follow-ups/leads/{lead_id}/plan     cadence status: due when, which channel, why not
    GET  /follow-ups/leads/{lead_id}          every follow-up for the lead
    POST /follow-ups/leads/{lead_id}/draft    draft the next follow-up (?force=true skips the wait)
    POST /follow-ups/{id}/send                a person confirms it was sent (audited governance check)
    POST /follow-ups/{id}/discard
    POST /follow-ups/{id}/response            how the lead reacted
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.followup.schemas import DraftEdit, FollowUpOut, FollowUpPlan, ResponseIn
from app.services.followup.service import (
    DraftPendingError,
    FollowUpBlockedError,
    FollowUpSendError,
    FollowUpNotFoundError,
    FollowUpsExhaustedError,
    InvalidFollowUpStateError,
    NotDueYetError,
    NotNurturingError,
    create_draft,
    discard,
    edit_draft,
    send_draft,
    get_plan,
    list_follow_ups,
    mark_sent,
    record_response,
)
from app.services.lead.service import LeadNotFoundError, get_lead
from app.services.lead.stage_actions import InvalidStageTransitionError
from app.services.deal.service import DealStageBlockedByGovernanceError, InvalidDealStageTransitionError
from app.services.llm.client import LLMClient, get_llm

router = APIRouter()


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": {"code": code, "message": message}})


@router.get("/leads/{lead_id}/plan", response_model=FollowUpPlan)
async def get_follow_up_plan(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    lead = await get_lead(db, lead_id)
    if not lead:
        raise _err(404, "not_found", f"Lead {lead_id!r} does not exist")
    return await get_plan(db, lead)


@router.get("/leads/{lead_id}", response_model=list[FollowUpOut])
async def get_lead_follow_ups(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_follow_ups(db, lead_id)


@router.post("/leads/{lead_id}/draft", response_model=FollowUpOut, status_code=201)
async def post_draft(
    lead_id: str,
    force: bool = False,
    db: AsyncIOMotorDatabase = Depends(get_db),
    llm: LLMClient | None = Depends(get_llm),
):
    try:
        return await create_draft(db, llm, lead_id, force=force)
    except LeadNotFoundError as e:
        raise _err(404, "not_found", str(e))
    except NotNurturingError as e:
        raise _err(409, "not_nurturing", str(e))
    except DraftPendingError as e:
        raise _err(409, "draft_pending", str(e))
    except FollowUpsExhaustedError as e:
        raise _err(409, "follow_ups_exhausted", str(e))
    except NotDueYetError as e:
        raise _err(409, "not_due_yet", str(e))
    except FollowUpBlockedError as e:
        raise _err(423, "governance_blocked", str(e))


@router.post("/{follow_up_id}/send", response_model=FollowUpOut)
async def post_send(follow_up_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await mark_sent(db, follow_up_id)
    except (FollowUpNotFoundError, LeadNotFoundError) as e:
        raise _err(404, "not_found", str(e))
    except InvalidFollowUpStateError as e:
        raise _err(409, "invalid_state", str(e))
    except FollowUpBlockedError as e:
        raise _err(423, "governance_blocked", str(e))


@router.post("/{follow_up_id}/send-now", response_model=FollowUpOut)
async def post_send_now(follow_up_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """The system sends the draft (governance-checked, recorded in the outbox) — the manual twin of autonomy."""
    try:
        return await send_draft(db, follow_up_id)
    except (FollowUpNotFoundError, LeadNotFoundError) as e:
        raise _err(404, "not_found", str(e))
    except InvalidFollowUpStateError as e:
        raise _err(409, "invalid_state", str(e))
    except FollowUpBlockedError as e:
        raise _err(423, "governance_blocked", str(e))
    except FollowUpSendError as e:
        raise _err(502, "send_failed", f"The message could not be delivered: {e}")


@router.patch("/{follow_up_id}", response_model=FollowUpOut)
async def patch_draft(follow_up_id: str, payload: DraftEdit, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await edit_draft(db, follow_up_id, message=payload.message, subject=payload.subject)
    except FollowUpNotFoundError as e:
        raise _err(404, "not_found", str(e))
    except InvalidFollowUpStateError as e:
        raise _err(409, "invalid_state", str(e))


@router.post("/{follow_up_id}/discard", response_model=FollowUpOut)
async def post_discard(follow_up_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await discard(db, follow_up_id)
    except FollowUpNotFoundError as e:
        raise _err(404, "not_found", str(e))
    except InvalidFollowUpStateError as e:
        raise _err(409, "invalid_state", str(e))


@router.post("/{follow_up_id}/response", response_model=FollowUpOut)
async def post_response(follow_up_id: str, payload: ResponseIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await record_response(db, follow_up_id, payload.outcome)
    except (FollowUpNotFoundError, LeadNotFoundError) as e:
        raise _err(404, "not_found", str(e))
    except InvalidFollowUpStateError as e:
        raise _err(409, "invalid_state", str(e))
    except (InvalidStageTransitionError, InvalidDealStageTransitionError) as e:
        raise _err(400, "invalid_transition", str(e))
    except DealStageBlockedByGovernanceError as e:
        raise _err(423, "governance_blocked", str(e))
