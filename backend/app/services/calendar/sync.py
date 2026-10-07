"""Calendar Synchronization, Reconciliation, and Webhook Boundaries.
Phase 16 — Provider-neutral external calendar reconciliation and push notification handling.
"""
from datetime import datetime, timezone
from enum import Enum
import logging
from typing import Any, Dict, Optional
from bson import ObjectId

from pydantic import BaseModel, Field

from app.core.timezone_utils import ensure_timezone_aware, to_utc
from app.services.voice.observability import log_voice_event

logger = logging.getLogger(__name__)


class CalendarSyncStatus(str, Enum):
    """Lifecycle statuses for external calendar synchronization."""
    CALENDAR_PENDING = "calendar_pending"
    CALENDAR_CONFIRMED = "calendar_confirmed"
    CALENDAR_FAILED = "calendar_failed"
    CALENDAR_CANCEL_PENDING = "calendar_cancel_pending"
    CALENDAR_CANCELLED = "calendar_cancelled"


class CalendarEventType(str, Enum):
    """External webhook/sync event types."""
    CALENDAR_EVENT_CREATED = "calendar_event_created"
    CALENDAR_EVENT_UPDATED = "calendar_event_updated"
    CALENDAR_EVENT_CANCELLED = "calendar_event_cancelled"
    CALENDAR_EVENT_DELETED = "calendar_event_deleted"


class CalendarReconciliationResult(BaseModel):
    """Result of reconciling external calendar event state with Estate360."""
    event_id: str
    visit_id: Optional[str] = None
    action_taken: str  # "updated", "cancelled", "deleted", "flagged_discrepancy", "unchanged", "ignored"
    previous_slot: Optional[datetime] = None
    new_slot: Optional[datetime] = None
    status: str
    details: Dict[str, Any] = Field(default_factory=dict)


class CalendarSyncService:
    """Reconciles external calendar events with Estate360 site visit records."""

    @staticmethod
    async def reconcile_external_event(
        db: Any | None,
        event_id: str,
        external_state: dict[str, Any],
        in_memory_store: dict[str, Any] | None = None,
    ) -> CalendarReconciliationResult:
        """Compares external event state with internal site visit booking and updates
        internal records safely with audit trails without silently dropping customer state.
        """
        visit = None
        is_mongo = False

        if db is not None:
            visit = await db.site_visits.find_one({"calendar_event_id": event_id})
            is_mongo = visit is not None

        if visit is None and in_memory_store is not None:
            # Check in-memory store
            for k, v in in_memory_store.items():
                if isinstance(v, dict) and v.get("calendar_event_id") == event_id:
                    visit = v
                    break
                elif hasattr(v, "metadata") and v.metadata.get("calendar_event_id") == event_id:
                    visit = {
                        "_id": getattr(v, "visit_id", k),
                        "scheduled_at": getattr(v, "scheduled_at", None),
                        "calendar_event_id": event_id,
                        "calendar_status": getattr(v, "calendar_status", "calendar_confirmed"),
                    }
                    break

        if not visit:
            logger.warning(f"[CalendarSync] Unknown external calendar event: {event_id}. Ignoring.")
            return CalendarReconciliationResult(
                event_id=event_id,
                action_taken="ignored",
                status="unknown_event",
                details={"reason": "No matching Estate360 site visit found."},
            )

        visit_id = str(visit.get("_id") or visit.get("visit_id"))
        current_scheduled = visit.get("scheduled_at")
        ext_status = (external_state.get("status") or "").lower()
        ext_start = external_state.get("start")

        # Parse external start datetime if provided
        new_dt = None
        if ext_start:
            if isinstance(ext_start, str):
                try:
                    new_dt = datetime.fromisoformat(ext_start.replace("Z", "+00:00"))
                except ValueError:
                    pass
            elif isinstance(ext_start, datetime):
                new_dt = ext_start

        if new_dt:
            new_dt = ensure_timezone_aware(new_dt)

        now = datetime.now(timezone.utc)

        # 1. Event was cancelled or deleted externally
        if ext_status in ["cancelled", "deleted"]:
            logger.info(
                f"[CalendarSync] External event {event_id} was {ext_status}. "
                f"Flagging discrepancy and setting follow-up for visit {visit_id}."
            )
            update_data = {
                "calendar_status": CalendarSyncStatus.CALENDAR_CANCELLED.value,
                "requires_agent_followup": True,
                "followup_reason": f"External calendar event was {ext_status}",
                "updated_at": now,
            }
            if is_mongo and db is not None:
                await db.site_visits.update_one(
                    {"_id": visit["_id"]},
                    {
                        "$set": update_data,
                        "$push": {
                            "audit_trail": {
                                "action": "external_event_cancelled",
                                "timestamp": now,
                                "event_id": event_id,
                                "source": "webhook_reconciliation",
                            }
                        },
                    },
                )
            elif in_memory_store is not None and visit_id in in_memory_store:
                if isinstance(in_memory_store[visit_id], dict):
                    in_memory_store[visit_id].update(update_data)
                elif hasattr(in_memory_store[visit_id], "metadata"):
                    in_memory_store[visit_id].metadata["calendar_status"] = CalendarSyncStatus.CALENDAR_CANCELLED.value
                    in_memory_store[visit_id].metadata["requires_agent_followup"] = True

            log_voice_event("calendar_event_reconciled", {
                "visit_id": visit_id,
                "event_id": event_id,
                "action": "flagged_discrepancy",
                "status": ext_status,
            })

            return CalendarReconciliationResult(
                event_id=event_id,
                visit_id=visit_id,
                action_taken="flagged_discrepancy",
                previous_slot=current_scheduled,
                new_slot=None,
                status=ext_status,
                details={"requires_agent_followup": True},
            )

        # 2. Event was moved to a new slot
        if new_dt and current_scheduled and to_utc(new_dt) != to_utc(current_scheduled):
            logger.info(
                f"[CalendarSync] External event {event_id} moved from {current_scheduled} to {new_dt}."
            )
            update_data = {
                "scheduled_at": new_dt,
                "updated_at": now,
            }
            if is_mongo and db is not None:
                await db.site_visits.update_one(
                    {"_id": visit["_id"]},
                    {
                        "$set": update_data,
                        "$push": {
                            "audit_trail": {
                                "action": "external_event_rescheduled",
                                "timestamp": now,
                                "previous_slot": current_scheduled,
                                "new_slot": new_dt,
                                "source": "webhook_reconciliation",
                            }
                        },
                    },
                )
            elif in_memory_store is not None and visit_id in in_memory_store:
                if isinstance(in_memory_store[visit_id], dict):
                    in_memory_store[visit_id].update(update_data)
                elif hasattr(in_memory_store[visit_id], "scheduled_at"):
                    in_memory_store[visit_id].scheduled_at = new_dt

            return CalendarReconciliationResult(
                event_id=event_id,
                visit_id=visit_id,
                action_taken="updated",
                previous_slot=current_scheduled,
                new_slot=new_dt,
                status="rescheduled",
                details={"previous_slot": str(current_scheduled), "new_slot": str(new_dt)},
            )

        # 3. Unchanged
        return CalendarReconciliationResult(
            event_id=event_id,
            visit_id=visit_id,
            action_taken="unchanged",
            previous_slot=current_scheduled,
            new_slot=current_scheduled,
            status="verified",
            details={},
        )


class GoogleCalendarWebhookHandler:
    """Validates and processes Google Calendar push notifications."""

    @staticmethod
    def validate_headers(headers: dict[str, str]) -> tuple[bool, str]:
        """Validates standard Google Calendar push notification headers."""
        headers_lower = {k.lower(): v for k, v in headers.items()}
        channel_id = headers_lower.get("x-goog-channel-id")
        resource_state = headers_lower.get("x-goog-resource-state")

        if not channel_id:
            return False, "Missing X-Goog-Channel-ID header"
        if not resource_state:
            return False, "Missing X-Goog-Resource-State header"

        return True, resource_state

    @classmethod
    async def handle_notification(
        cls,
        headers: dict[str, str],
        dispatcher=None,
    ) -> tuple[int, dict[str, Any]]:
        """Handles incoming Google push notification fast without blocking."""
        is_valid, state_or_err = cls.validate_headers(headers)
        if not is_valid:
            return 400, {"error": state_or_err}

        headers_lower = {k.lower(): v for k, v in headers.items()}
        channel_id = headers_lower.get("x-goog-channel-id")
        resource_uri = headers_lower.get("x-goog-resource-uri", "")

        # Initial sync ping from Google
        if state_or_err == "sync":
            return 200, {"status": "sync_acknowledged", "channel_id": channel_id}

        from app.services.jobs.dispatcher import get_job_dispatcher
        from app.services.jobs.models import JobRequest, JobType

        # Enqueue background reconciliation
        d = dispatcher or get_job_dispatcher()
        job_req = JobRequest(
            job_type=JobType.CALENDAR_SYNC,
            payload={
                "provider": "google",
                "channel_id": channel_id,
                "resource_state": state_or_err,
                "resource_uri": resource_uri,
            },
            idempotency_key=f"google_sync:{channel_id}:{headers_lower.get('x-goog-message-number', '')}",
        )
        await d.dispatch(job_req, execute_inline=False)

        return 200, {"status": "enqueued", "channel_id": channel_id}


class MicrosoftGraphWebhookHandler:
    """Validates and processes Microsoft Graph push notifications."""

    @staticmethod
    def handle_validation(query_params: dict[str, str]) -> tuple[int, str]:
        """Handles Microsoft Graph webhook handshake validation token."""
        validation_token = query_params.get("validationToken")
        if validation_token:
            return 200, validation_token
        return 400, "Missing validationToken"

    @classmethod
    async def handle_notification(
        cls,
        payload: dict[str, Any],
        dispatcher=None,
    ) -> tuple[int, dict[str, Any]]:
        """Handles incoming Microsoft Graph change notifications fast."""
        value = payload.get("value")
        if not isinstance(value, list) or not value:
            return 400, {"error": "Invalid payload: missing or empty 'value' array."}

        from app.services.jobs.dispatcher import get_job_dispatcher
        from app.services.jobs.models import JobRequest, JobType

        d = dispatcher or get_job_dispatcher()
        enqueued_count = 0

        for item in value:
            sub_id = item.get("subscriptionId", "")
            change_type = item.get("changeType", "")
            res_data = item.get("resourceData", {})
            event_id = res_data.get("id", "")

            job_req = JobRequest(
                job_type=JobType.CALENDAR_SYNC,
                payload={
                    "provider": "outlook",
                    "subscription_id": sub_id,
                    "change_type": change_type,
                    "event_id": event_id,
                    "resource": item.get("resource", ""),
                },
                idempotency_key=f"outlook_sync:{sub_id}:{event_id}:{change_type}",
            )
            await d.dispatch(job_req, execute_inline=False)
            enqueued_count += 1

        return 202, {"status": "accepted", "enqueued": enqueued_count}
