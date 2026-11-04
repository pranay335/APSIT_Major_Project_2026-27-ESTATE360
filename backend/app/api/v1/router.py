"""Top-level API v1 router. One include per resource group, matching
API_Specification_V1.md sections 3-14."""
from fastapi import APIRouter

from app.api.v1 import (
    agent_runtime,
    autonomy,
    bookings,
    campaigns,
    conversations,
    deals,
    follow_ups,
    governance,
    inbox,
    journey,
    leads,
    orchestrator,
    outbox,
    portal,
    properties,
    quotations,
    site_visits,
    voice,
)

api_router = APIRouter()
api_router.include_router(campaigns.router, prefix="/campaigns", tags=["campaigns"])
api_router.include_router(leads.router, prefix="/leads", tags=["leads"])
api_router.include_router(journey.router, prefix="/leads", tags=["journey"])
api_router.include_router(governance.router, prefix="/governance", tags=["governance"])
api_router.include_router(agent_runtime.router, prefix="/agent-runtime", tags=["agent-runtime"])
api_router.include_router(conversations.router, prefix="/conversations", tags=["conversations"])
api_router.include_router(orchestrator.router, prefix="/orchestrator", tags=["orchestrator"])
api_router.include_router(follow_ups.router, prefix="/follow-ups", tags=["follow-ups"])
api_router.include_router(autonomy.router, prefix="/autonomy", tags=["autonomy"])
api_router.include_router(inbox.router, prefix="/inbox", tags=["inbox"])
api_router.include_router(outbox.router, prefix="/outbox", tags=["outbox"])
api_router.include_router(portal.router, prefix="/portal", tags=["portal"])
api_router.include_router(deals.router, prefix="/deals", tags=["deals"])
api_router.include_router(site_visits.router, prefix="/site-visits", tags=["site-visits"])
api_router.include_router(quotations.router, prefix="/quotations", tags=["quotations"])
api_router.include_router(bookings.router, prefix="/bookings", tags=["bookings"])
api_router.include_router(voice.router, prefix="/voice", tags=["voice"])

# No prefix: API_Specification_V1.md §9 defines these as top-level paths
# (/property-projects, /property-units), not nested under a resource group.
api_router.include_router(properties.router, tags=["properties"])

# Remaining route groups (channel-partners, support-tickets, analytics)
# are scaffolded per Sprint 3+ in Project_Plan_V1.md — added as each
# vertical slice is implemented, not stubbed empty ahead of need.
