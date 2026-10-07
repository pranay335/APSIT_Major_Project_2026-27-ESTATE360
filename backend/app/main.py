"""Estate360 backend entrypoint.

Per System Architecture V1.0 Section 8: at academic scale, logically-separate
services (Lead, CRM, CP, Analytics, etc.) are packaged as one FastAPI process
with internal module boundaries under app/services/, rather than as fully
isolated containers. The module boundaries below mirror the HLD's Section 3
service decomposition table so the seams are still visible in code.
"""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.mongo import get_db
from app.services.lead.lifecycle import migrate_legacy_stages
from app.services.llm.client import get_llm
from app.services.scheduler.service import scheduler_loop

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Rewrite stage names stored before the lifecycle redesign (AttemptedContact,
    # Connected, SiteVisitDone, Registered) to their current equivalents.
    # Idempotent: a no-op once nothing carries an old name. A failure here
    # (e.g. database not reachable yet) must not stop the API from starting.
    try:
        counts = await migrate_legacy_stages(get_db())
        if counts["leads"] or counts["deals"]:
            logger.info("Migrated legacy lead stages: %s", counts)
    except Exception:
        logger.exception("Legacy lead-stage migration skipped")

    # Background autonomy loop. It does nothing while the kill switch is off
    # (the default), so starting it is safe. Interval 0 disables the loop entirely.
    loop_task = None
    interval = settings.estate360_scheduler_interval_seconds
    if interval > 0:
        loop_task = asyncio.create_task(scheduler_loop(get_db, get_llm, interval))
    try:
        yield
    finally:
        if loop_task:
            loop_task.cancel()
            with suppress(asyncio.CancelledError):
                await loop_task


app = FastAPI(
    title="Estate360 API",
    version="0.1.0",
    description="Autonomous AI-Powered Real Estate CRM — API Specification D-06",
    lifespan=lifespan,
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/healthz")
async def healthz():
    """Liveness endpoint used by Docker Compose healthchecks (Infra & DevOps V1.0 §5)."""
    return {"status": "ok", "env": settings.estate360_app_env}
