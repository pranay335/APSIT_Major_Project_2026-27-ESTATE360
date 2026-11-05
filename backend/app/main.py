"""Estate360 backend entrypoint.

Per System Architecture V1.0 Section 8: at academic scale, logically-separate
services (Lead, CRM, CP, Analytics, etc.) are packaged as one FastAPI process
with internal module boundaries under app/services/, rather than as fully
isolated containers. The module boundaries below mirror the HLD's Section 3
service decomposition table so the seams are still visible in code.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from dotenv import load_dotenv

# Load .env into os.environ so LangSmith and LangChain can pick it up
load_dotenv(os.path.join(os.path.dirname(__file__), "../.env"))

from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.startup_validation import (
    EnvironmentMode,
    validate_production_configuration,
)
from app.db.mongo import close_client, get_db
from app.services.jobs.dispatcher import get_job_dispatcher
from app.services.jobs.handlers import setup_default_job_handlers
from app.services.lead.lifecycle import migrate_legacy_stages
from app.services.llm.client import get_llm
from app.services.scheduler.service import scheduler_loop

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup validation, legacy migration, job handlers, autonomy loop, graceful shutdown."""
    val = validate_production_configuration(settings)
    if val.mode == EnvironmentMode.PRODUCTION.value and not val.valid:
        logger.critical(f"[Startup] Production configuration validation failed: {val.errors}")
        raise RuntimeError(f"Production configuration invalid: {'; '.join(val.errors)}")
    for w in val.warnings:
        logger.warning(f"[Startup] Configuration warning: {w}")
    logger.info(f"[Startup] Environment: {val.mode}. Configuration status: {val.component_status}")

    dispatcher = get_job_dispatcher()
    setup_default_job_handlers(dispatcher=dispatcher)

    # Knowledge search is optional. Load its embedding model now, in the background, but only if the vector
    # store is there - otherwise the first phone call would pay for it (measured: 34s).
    try:
        from app.services.knowledge import rag_service

        if rag_service.qdrant_reachable():
            rag_service.warm_up_embedding_model()
    except Exception:
        logger.exception("Knowledge search warm-up skipped")

    # Rewrite stage names stored before the lifecycle redesign. Idempotent; a
    # failure (e.g. database not reachable yet) must not stop the API starting.
    try:
        counts = await migrate_legacy_stages(get_db())
        if counts["leads"] or counts["deals"]:
            logger.info("Migrated legacy lead stages: %s", counts)
    except Exception:
        logger.exception("Legacy lead-stage migration skipped")

    # Pay the voice agent's cold-start cost now, in the background, rather than on the first caller's first turn.
    from app.services.voice.warmup import warm_up_voice_agent

    warmup_task = asyncio.create_task(warm_up_voice_agent())
    warmup_task.add_done_callback(
        lambda t: None if t.cancelled() else logger.info(
            "[Startup] Voice agent warm-up %s", "done" if t.result() else "skipped (see warnings)")
    )

    # Background autonomy loop; inert while the kill switch is off. Interval 0 disables it.
    loop_task = None
    interval = settings.estate360_scheduler_interval_seconds
    if interval > 0:
        loop_task = asyncio.create_task(scheduler_loop(get_db, get_llm, interval))
    try:
        yield
    finally:
        warmup_task.cancel()
        with suppress(asyncio.CancelledError):
            await warmup_task
        if loop_task:
            loop_task.cancel()
            with suppress(asyncio.CancelledError):
                await loop_task
        logger.info("[Shutdown] Draining active background jobs...")
        try:
            await dispatcher.shutdown(timeout=5.0)
        except Exception as e:
            logger.warning(f"[Shutdown] Error during job dispatcher shutdown: {e}")
        close_client()
        logger.info("[Shutdown] Complete.")


app = FastAPI(
    title="Estate360 API",
    version="0.1.0",
    description="Autonomous AI-Powered Real Estate CRM — API Specification D-06",
    lifespan=lifespan,
)

# Root-level health endpoints (liveness, readiness, diagnostics)
app.include_router(health_router, tags=["health"])

# API v1 routes
app.include_router(api_router, prefix="/api/v1")
