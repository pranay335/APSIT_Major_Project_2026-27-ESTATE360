"""Estate360 backend entrypoint.

Per System Architecture V1.0 Section 8: at academic scale, logically-separate
services (Lead, CRM, CP, Analytics, etc.) are packaged as one FastAPI process
with internal module boundaries under app/services/, rather than as fully
isolated containers. The module boundaries below mirror the HLD's Section 3
service decomposition table so the seams are still visible in code.
"""
from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import settings

app = FastAPI(
    title="Estate360 API",
    version="0.1.0",
    description="Autonomous AI-Powered Real Estate CRM — API Specification D-06",
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/healthz")
async def healthz():
    """Liveness endpoint used by Docker Compose healthchecks (Infra & DevOps V1.0 §5)."""
    return {"status": "ok", "env": settings.estate360_app_env}
