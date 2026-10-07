"""Calendar provider abstraction and mock implementation.
Phase 14 — Framework-independent calendar provider interface.
"""
from datetime import datetime, timezone
import hashlib
import logging
from typing import Any, Protocol, runtime_checkable
import uuid

from app.services.calendar.models import (
    CalendarAvailability,
    CalendarEventRequest,
    CalendarEventResult,
    CalendarEventStatus,
)
from app.services.voice.observability import log_voice_event

logger = logging.getLogger(__name__)


def generate_calendar_idempotency_key(lead_id: str, property_id: str | None, scheduled_at: datetime) -> str:
    """Produces a deterministic, reproducible idempotency key for calendar events normalized to UTC."""
    from app.core.timezone_utils import normalize_for_idempotency
    norm_iso = normalize_for_idempotency(scheduled_at)
    raw = f"{lead_id}:{property_id or 'none'}:{norm_iso}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]



@runtime_checkable
class CalendarProvider(Protocol):
    """Protocol for external calendar synchronization (Google, Outlook, etc.)."""

    async def check_availability(
        self,
        scheduled_at: datetime,
        duration_minutes: int = 60,
        assigned_agent_id: str = "system",
    ) -> CalendarAvailability:
        """Checks if the proposed slot is available in the calendar."""
        ...

    async def create_event(
        self,
        request: CalendarEventRequest,
    ) -> CalendarEventResult:
        """Creates a calendar event. Must be idempotent over identical requests."""
        ...

    async def cancel_event(
        self,
        event_id: str,
        reason: str | None = None,
    ) -> CalendarEventResult:
        """Cancels an existing calendar event."""
        ...


class MockCalendarProvider:
    """In-memory mock calendar provider for deterministic unit & integration tests.
    Supports simulated conflicts, failures, and strict idempotency.
    """

    def __init__(self, provider_name: str = "mock_calendar"):
        self.provider_name = provider_name
        self.events: dict[str, dict[str, Any]] = {}
        self.idempotent_index: dict[str, str] = {}  # idempotency_key -> event_id
        self.conflict_slots: set[str] = set()       # isoformat strings
        self.should_fail_create: bool = False
        self.should_fail_availability: bool = False
        self.failure_reason: str = "Simulated calendar provider error"

    def set_conflict_slot(self, dt: datetime) -> None:
        """Mark a slot as having an external conflict."""
        iso_str = dt.astimezone(timezone.utc).isoformat() if dt.tzinfo else dt.isoformat()
        self.conflict_slots.add(iso_str)

    async def check_availability(
        self,
        scheduled_at: datetime,
        duration_minutes: int = 60,
        assigned_agent_id: str = "system",
    ) -> CalendarAvailability:
        if self.should_fail_availability:
            log_voice_event("calendar_check", {
                "provider": self.provider_name,
                "status": "failed",
                "reason": self.failure_reason,
            })
            return CalendarAvailability(
                available=False,
                slot=scheduled_at,
                reason=self.failure_reason,
                provider=self.provider_name,
            )

        iso_str = scheduled_at.astimezone(timezone.utc).isoformat() if scheduled_at.tzinfo else scheduled_at.isoformat()
        if iso_str in self.conflict_slots:
            log_voice_event("calendar_check", {
                "provider": self.provider_name,
                "status": "conflict",
                "slot": iso_str,
            })
            return CalendarAvailability(
                available=False,
                slot=scheduled_at,
                slot_str=scheduled_at.strftime("%A, %d %B %Y at %I:%M %p"),
                reason="Slot conflicts with an existing event on the specialist's calendar.",
                provider=self.provider_name,
                suggested_slots=["Tomorrow at 11:00 AM", "Tomorrow at 03:00 PM"],
            )

        # Check existing events in this provider
        for evt in self.events.values():
            if evt["status"] != CalendarEventStatus.CANCELLED and evt["scheduled_at"] == scheduled_at:
                log_voice_event("calendar_check", {
                    "provider": self.provider_name,
                    "status": "conflict",
                    "slot": iso_str,
                })
                return CalendarAvailability(
                    available=False,
                    slot=scheduled_at,
                    slot_str=scheduled_at.strftime("%A, %d %B %Y at %I:%M %p"),
                    reason="Slot already occupied on external calendar.",
                    provider=self.provider_name,
                )

        log_voice_event("calendar_check", {
            "provider": self.provider_name,
            "status": "available",
            "slot": iso_str,
        })
        return CalendarAvailability(
            available=True,
            slot=scheduled_at,
            slot_str=scheduled_at.strftime("%A, %d %B %Y at %I:%M %p"),
            reason="Slot is available on external calendar.",
            provider=self.provider_name,
        )

    async def create_event(
        self,
        request: CalendarEventRequest,
    ) -> CalendarEventResult:
        key = request.idempotency_key or generate_calendar_idempotency_key(
            request.lead_id, request.property_id or request.unit_id, request.scheduled_at
        )

        # Idempotency check
        if key in self.idempotent_index:
            event_id = self.idempotent_index[key]
            existing = self.events.get(event_id)
            if existing:
                log_voice_event("calendar_event_created", {
                    "provider": self.provider_name,
                    "event_id": event_id,
                    "idempotent": True,
                })
                return CalendarEventResult(
                    success=True,
                    event_id=event_id,
                    status=existing["status"],
                    provider=self.provider_name,
                    message="Calendar event retrieved idempotently.",
                    idempotency_key=key,
                    metadata={"idempotent": True},
                )

        if self.should_fail_create:
            log_voice_event("calendar_event_failed", {
                "provider": self.provider_name,
                "error": self.failure_reason,
                "lead_id": request.lead_id,
            })
            return CalendarEventResult(
                success=False,
                status=CalendarEventStatus.FAILED,
                provider=self.provider_name,
                error=self.failure_reason,
                message=f"Failed to create calendar event: {self.failure_reason}",
                idempotency_key=key,
            )

        event_id = f"evt_{uuid.uuid4().hex[:12]}"
        self.events[event_id] = {
            "event_id": event_id,
            "lead_id": request.lead_id,
            "property_id": request.property_id,
            "unit_id": request.unit_id,
            "scheduled_at": request.scheduled_at,
            "duration_minutes": request.duration_minutes,
            "customer_name": request.customer_name,
            "customer_phone": request.customer_phone,
            "assigned_agent_id": request.assigned_agent_id,
            "title": request.title,
            "description": request.description,
            "status": CalendarEventStatus.CONFIRMED,
            "idempotency_key": key,
        }
        self.idempotent_index[key] = event_id

        log_voice_event("calendar_event_created", {
            "provider": self.provider_name,
            "event_id": event_id,
            "lead_id": request.lead_id,
            "idempotent": False,
        })

        return CalendarEventResult(
            success=True,
            event_id=event_id,
            status=CalendarEventStatus.CONFIRMED,
            provider=self.provider_name,
            message="Calendar event created successfully.",
            idempotency_key=key,
            metadata={"idempotent": False},
        )

    async def cancel_event(
        self,
        event_id: str,
        reason: str | None = None,
    ) -> CalendarEventResult:
        if event_id not in self.events:
            return CalendarEventResult(
                success=False,
                event_id=event_id,
                status=CalendarEventStatus.FAILED,
                provider=self.provider_name,
                error=f"Event {event_id} not found",
            )

        self.events[event_id]["status"] = CalendarEventStatus.CANCELLED
        self.events[event_id]["cancellation_reason"] = reason

        return CalendarEventResult(
            success=True,
            event_id=event_id,
            status=CalendarEventStatus.CANCELLED,
            provider=self.provider_name,
            message="Calendar event cancelled successfully.",
        )


def create_calendar_provider(provider_type: str | None = None) -> CalendarProvider:
    """Factory creating configured CalendarProvider instance.
    Supports: 'mock', 'google', 'outlook'. Defaults to settings.estate360_calendar_provider or 'mock'.
    Fails safely for unsupported values.
    """
    from app.core.config import settings
    selected = (provider_type or settings.estate360_calendar_provider or "mock").lower().strip()

    if selected == "mock":
        return MockCalendarProvider()
    elif selected in ("google", "google_calendar"):
        from app.services.calendar.google import GoogleCalendarProvider
        return GoogleCalendarProvider()
    elif selected in ("outlook", "outlook_calendar", "graph"):
        from app.services.calendar.outlook import OutlookCalendarProvider
        return OutlookCalendarProvider()
    else:
        logger.warning("Unsupported calendar provider '%s', falling back to MockCalendarProvider", selected)
        return MockCalendarProvider()

