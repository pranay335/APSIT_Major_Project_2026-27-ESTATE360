"""Central Agent Runtime endpoints — Agent_Architecture_V1.md §2. First
slice: a manually-triggered Qualification Agent run for a single Lead
(Project_Plan_V1.md Sprint 5's "first end-to-end mocked qualification
flow"). Auto-triggering on a real `lead.created` event bus message is a
follow-up once this manual path is verified end-to-end.
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.db.mongo import get_db
from app.services.agent_runtime.schemas import CallRecord, MatchedUnit
from app.services.agent_runtime.service import (
    LeadNotQualifiableError,
    get_matches_for_lead,
    list_call_records,
    qualify_lead_manually,
    run_qualification_agent,
)
from app.services.deal.service import DealStageBlockedByGovernanceError, InvalidDealStageTransitionError
from app.services.lead.service import LeadNotFoundError
from app.services.lead.stage_actions import InvalidStageTransitionError

router = APIRouter()


@router.post("/leads/{lead_id}/run-qualification-agent", response_model=CallRecord, status_code=201)
async def post_run_qualification_agent(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await run_qualification_agent(db, lead_id)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except LeadNotQualifiableError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "not_qualifiable", "message": str(e)}})


class ManualQualificationOut(BaseModel):
    stage: str
    matched_units: int
    deal_id: str
    email: str  # what happened to the "you're qualified" email: sent_matches, sent_thanks, skipped:no_email, blocked, ...


@router.post("/leads/{lead_id}/qualify-manually", response_model=ManualQualificationOut)
async def post_qualify_manually(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """A person confirms the lead is qualified after speaking to them (no call is placed)."""
    try:
        return await qualify_lead_manually(db, lead_id)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
    except LeadNotQualifiableError as e:
        raise HTTPException(status_code=409, detail={"error": {"code": "not_qualifiable", "message": str(e)}})
    except (InvalidStageTransitionError, InvalidDealStageTransitionError) as e:
        raise HTTPException(status_code=400, detail={"error": {"code": "invalid_transition", "message": str(e)}})
    except DealStageBlockedByGovernanceError as e:
        raise HTTPException(status_code=423, detail={"error": {"code": "governance_blocked", "message": str(e)}})


@router.get("/leads/{lead_id}/call-records", response_model=list[CallRecord])
async def get_call_records(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_call_records(db, lead_id)


@router.get("/leads/{lead_id}/matches", response_model=list[MatchedUnit])
async def get_matches(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_matches_for_lead(db, lead_id)
    except LeadNotFoundError as e:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})
