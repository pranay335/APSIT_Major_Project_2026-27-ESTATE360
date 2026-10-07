"""Autonomy controls.

    GET  /autonomy/status    switch state, interval, last run, open escalations
    POST /autonomy/toggle    {enabled}  — the kill switch
    POST /autonomy/tick      run one tick now (works even when switched off — it is an explicit action)
    GET  /autonomy/runs      recent ticks that did something
"""
from fastapi import APIRouter, Depends
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.db.mongo import get_db
from app.services.llm.client import LLMClient, get_llm
from app.services.scheduler.service import TickSummary, get_status, list_runs, run_tick, set_enabled

router = APIRouter()


class ToggleIn(BaseModel):
    enabled: bool


@router.get("/status")
async def status(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_status(db)


@router.post("/toggle")
async def toggle(payload: ToggleIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    await set_enabled(db, payload.enabled)
    return await get_status(db)


@router.post("/tick", response_model=TickSummary)
async def tick(db: AsyncIOMotorDatabase = Depends(get_db), llm: LLMClient | None = Depends(get_llm)):
    return await run_tick(db, llm, source="manual", ignore_switch=True)


@router.get("/runs")
async def runs(limit: int = 20, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_runs(db, max(1, min(limit, 100)))
