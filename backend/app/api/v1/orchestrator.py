"""Orchestrator endpoints.

    GET  /orchestrator/leads/{id}/next-action   what should happen next, and why (read-only)
    POST /orchestrator/leads/{id}/run           do it, if it is safe to do automatically
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.lead.service import LeadNotFoundError
from app.services.llm.client import LLMClient, get_llm
from app.services.orchestrator.schemas import NextAction, RunResult
from app.services.orchestrator.service import decide_next_action, run_next_action

router = APIRouter()


def _not_found(e: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": str(e)}})


@router.get("/leads/{lead_id}/next-action", response_model=NextAction)
async def get_next_action(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await decide_next_action(db, lead_id)
    except LeadNotFoundError as e:
        raise _not_found(e)


@router.post("/leads/{lead_id}/run", response_model=RunResult)
async def post_run(
    lead_id: str,
    db: AsyncIOMotorDatabase = Depends(get_db),
    llm: LLMClient | None = Depends(get_llm),
):
    try:
        return await run_next_action(db, lead_id, llm=llm)
    except LeadNotFoundError as e:
        raise _not_found(e)
