"""Calendar service module initialization.
Phase 14 — External calendar provider synchronization boundary.
"""
from app.services.calendar.google import GoogleCalendarProvider
from app.services.calendar.models import (
    CalendarAvailability,
    CalendarEventRequest,
    CalendarEventResult,
    CalendarEventStatus,
)
from app.services.calendar.outlook import OutlookCalendarProvider
from app.services.calendar.provider import (
    CalendarProvider,
    MockCalendarProvider,
    create_calendar_provider,
    generate_calendar_idempotency_key,
)

from app.services.calendar.sync import (
    CalendarEventType,
    CalendarReconciliationResult,
    CalendarSyncService,
    CalendarSyncStatus,
    GoogleCalendarWebhookHandler,
    MicrosoftGraphWebhookHandler,
)

__all__ = [
    "CalendarAvailability",
    "CalendarEventRequest",
    "CalendarEventResult",
    "CalendarEventStatus",
    "CalendarProvider",
    "GoogleCalendarProvider",
    "MockCalendarProvider",
    "OutlookCalendarProvider",
    "create_calendar_provider",
    "generate_calendar_idempotency_key",
    "CalendarSyncStatus",
    "CalendarEventType",
    "CalendarReconciliationResult",
    "CalendarSyncService",
    "GoogleCalendarWebhookHandler",
    "MicrosoftGraphWebhookHandler",
]

