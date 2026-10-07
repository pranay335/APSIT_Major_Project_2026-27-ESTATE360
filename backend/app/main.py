"""Estate360 backend entrypoint.

Per System Architecture V1.0 Section 8: at academic scale, logically-separate
services (Lead, CRM, CP, Analytics, etc.) are packaged as one FastAPI process
with internal module boundaries under app/services/, rather than as fully
isolated containers. The module boundaries below mirror the HLD's Section 3
service decomposition table so the seams are still visible in code.
"""
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.startup_validation import (
    EnvironmentMode,
    validate_production_configuration,
)
from app.db.mongo import close_client
from app.services.jobs.dispatcher import get_job_dispatcher
from app.services.jobs.handlers import setup_default_job_handlers

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manages application startup validation and graceful shutdown."""
    # 1. Startup validation
    val = validate_production_configuration(settings)
    if val.mode == EnvironmentMode.PRODUCTION.value and not val.valid:
        logger.critical(f"[Startup] Production configuration validation failed: {val.errors}")
        raise RuntimeError(f"Production configuration invalid: {'; '.join(val.errors)}")

    if val.warnings:
        for w in val.warnings:
            logger.warning(f"[Startup] Configuration warning: {w}")

    logger.info(f"[Startup] Environment: {val.mode}. Configuration status: {val.component_status}")

    # 2. Register default job handlers on JobDispatcher
    dispatcher = get_job_dispatcher()
    setup_default_job_handlers(dispatcher=dispatcher)

    yield

    # 3. Graceful shutdown: drain active jobs and disconnect database pools
    logger.info("[Shutdown] Draining active background jobs...")
    try:
        await dispatcher.shutdown(timeout=5.0)
    except Exception as e:
        logger.warning(f"[Shutdown] Error during job dispatcher shutdown: {e}")

    logger.info("[Shutdown] Closing MongoDB connections...")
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
