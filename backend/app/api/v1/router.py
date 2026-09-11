"""Top-level API v1 router. One include per resource group, matching
API_Specification_V1.md sections 3-14."""
from fastapi import APIRouter

from app.api.v1 import agent_runtime, campaigns, governance, leads

api_router = APIRouter()
api_router.include_router(campaigns.router, prefix="/campaigns", tags=["campaigns"])
api_router.include_router(leads.router, prefix="/leads", tags=["leads"])
api_router.include_router(governance.router, prefix="/governance", tags=["governance"])
api_router.include_router(agent_runtime.router, prefix="/agent-runtime", tags=["agent-runtime"])

# Remaining route groups (deals, property-units, site-visits, quotations,
# bookings, channel-partners, support-tickets, analytics) are scaffolded
# per Sprint 3+ in Project_Plan_V1.md — added as each vertical slice is
# implemented, not stubbed empty ahead of need.
