"""Governance endpoints — API_Specification_V1.md §14."""
from fastapi import APIRouter, Depends, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.governance.audit_log import get_summary, list_entries
from app.services.governance.schemas import AuditLogEntry, GovernanceSummary

router = APIRouter()


@router.get("/audit-log", response_model=list[AuditLogEntry])
async def get_audit_log(
    lead_id: str | None = Query(default=None),
    campaign_id: str | None = Query(default=None),
    decision: str | None = Query(default=None),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    return await list_entries(db, lead_id=lead_id, campaign_id=campaign_id, decision=decision)


@router.get("/summary", response_model=GovernanceSummary)
async def get_governance_summary(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_summary(db)
