"""Escalation inbox endpoints.

    GET  /inbox?status=open|resolved|dismissed|all
    GET  /inbox/count
    POST /inbox/{id}/resolve   {decision}
    POST /inbox/{id}/dismiss
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.inbox import resolvers  # noqa: F401  (registers the built-in resolvers)
from app.services.inbox import call_items  # noqa: F401  (registers the phone-call resolvers)
from app.services.visit_agent import resolvers as visit_resolvers  # noqa: F401
from app.services.quotation_agent import resolvers as quotation_resolvers  # noqa: F401
from app.services.booking_agent import resolvers as booking_resolvers  # noqa: F401
from app.services.engagement_agent import resolvers as engagement_resolvers  # noqa: F401
from app.services.inbox.schemas import EscalationOut, ResolveIn
from app.services.inbox.service import (
    EscalationClosedError,
    EscalationNotFoundError,
    InvalidDecisionError,
    count_open,
    dismiss,
    list_escalations,
    resolve,
)
from app.services.deal.service import DealStageBlockedByGovernanceError, InvalidDealStageTransitionError
from app.services.voice.outbound import CallPlacementError
from app.services.lead.stage_actions import InvalidStageTransitionError

router = APIRouter()


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": {"code": code, "message": message}})


@router.get("", response_model=list[EscalationOut])
async def get_inbox(status: str = "open", lead_id: str | None = None, db: AsyncIOMotorDatabase = Depends(get_db)):
    if status not in ("open", "resolved", "dismissed", "all"):
        raise _err(400, "invalid_status", "status must be open, resolved, dismissed or all")
    return await list_escalations(db, status, lead_id=lead_id)


@router.get("/count")
async def get_inbox_count(db: AsyncIOMotorDatabase = Depends(get_db)):
    return {"open": await count_open(db)}


@router.post("/{escalation_id}/resolve", response_model=EscalationOut)
async def post_resolve(escalation_id: str, payload: ResolveIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await resolve(db, escalation_id, payload.decision, actor=payload.actor, note=payload.note)
    except EscalationNotFoundError as e:
        raise _err(404, "not_found", str(e))
    except EscalationClosedError as e:
        raise _err(409, "already_handled", str(e))
    except InvalidDecisionError as e:
        raise _err(400, "invalid_decision", str(e))
    except (InvalidStageTransitionError, InvalidDealStageTransitionError) as e:
        raise _err(400, "invalid_transition", str(e))
    except DealStageBlockedByGovernanceError as e:
        raise _err(423, "governance_blocked", str(e))
    except CallPlacementError as e:
        raise _err(e.status, e.code, str(e))


@router.post("/{escalation_id}/dismiss", response_model=EscalationOut)
async def post_dismiss(escalation_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await dismiss(db, escalation_id)
    except EscalationNotFoundError as e:
        raise _err(404, "not_found", str(e))
    except EscalationClosedError as e:
        raise _err(409, "already_handled", str(e))
