"""Default Background Job Handlers.
Phase 16 — Handlers for Calendar, Memory, and Telephony background tasks.
"""
from datetime import datetime, timezone
import logging
from typing import Any
from bson import ObjectId

from app.core.timezone_utils import ensure_timezone_aware, to_utc
from app.services.jobs.dispatcher import JobDispatcher, get_job_dispatcher
from app.services.jobs.models import JobRequest, JobType
from app.services.voice.observability import log_voice_event

logger = logging.getLogger(__name__)


def setup_default_job_handlers(
    dispatcher: JobDispatcher | None = None,
    db: Any | None = None,
    calendar_provider: Any | None = None,
    in_memory_store: dict[str, Any] | None = None,
) -> None:
    from app.services.calendar.models import CalendarEventRequest
    from app.services.calendar.provider import create_calendar_provider, generate_calendar_idempotency_key
    from app.services.calendar.sync import CalendarSyncService, CalendarSyncStatus

    d = dispatcher or get_job_dispatcher()

    async def handle_calendar_create(request: JobRequest) -> dict[str, Any]:
        payload = request.payload
        visit_id = payload.get("visit_id")
        lead_id = payload.get("lead_id")
        property_id = payload.get("property_id")
        unit_id = payload.get("unit_id")
        assigned_agent_id = payload.get("assigned_agent_id", "system")
        scheduled_at_str = payload.get("scheduled_at")
        is_in_memory = payload.get("is_in_memory", False)

        scheduled_at = None
        if scheduled_at_str:
            scheduled_at = ensure_timezone_aware(datetime.fromisoformat(scheduled_at_str))

        provider = calendar_provider or create_calendar_provider()
        cal_key = request.idempotency_key or generate_calendar_idempotency_key(
            lead_id=lead_id or "lead",
            property_id=property_id or unit_id or "prop",
            scheduled_at=scheduled_at or datetime.now(timezone.utc),
        )

        cal_res = await provider.create_event(
            CalendarEventRequest(
                lead_id=lead_id or "lead",
                property_id=property_id,
                unit_id=unit_id,
                scheduled_at=scheduled_at,
                assigned_agent_id=assigned_agent_id,
                idempotency_key=cal_key,
            )
        )

        if not cal_res.success:
            err = cal_res.error or cal_res.message or "Unknown calendar creation error"
            # Update internal reservation with failure state if retries exhausted
            if request.retry_count >= request.max_retries:
                if db is not None and visit_id and ObjectId.is_valid(visit_id):
                    await db.site_visits.update_one(
                        {"_id": ObjectId(visit_id)},
                        {"$set": {
                            "calendar_status": CalendarSyncStatus.CALENDAR_FAILED.value,
                            "calendar_error": err,
                            "updated_at": datetime.now(timezone.utc),
                        }},
                    )
                if in_memory_store is not None:
                    for k, v in in_memory_store.items():
                        if k == visit_id or getattr(v, "visit_id", None) == visit_id:
                            if hasattr(v, "calendar_status"):
                                v.calendar_status = CalendarSyncStatus.CALENDAR_FAILED.value
                            if hasattr(v, "metadata") and isinstance(v.metadata, dict):
                                v.metadata["calendar_status"] = CalendarSyncStatus.CALENDAR_FAILED.value

                log_voice_event("calendar_sync_exhausted", {
                    "visit_id": visit_id,
                    "lead_id": lead_id,
                    "error": err,
                })
            raise RuntimeError(f"Calendar provider error: {err}")

        # Success: update reservation to CALENDAR_CONFIRMED
        event_id = cal_res.event_id
        if db is not None and visit_id and ObjectId.is_valid(visit_id):
            await db.site_visits.update_one(
                {"_id": ObjectId(visit_id)},
                {"$set": {
                    "calendar_event_id": event_id,
                    "calendar_status": CalendarSyncStatus.CALENDAR_CONFIRMED.value,
                    "updated_at": datetime.now(timezone.utc),
                }},
            )
        if in_memory_store is not None:
            for k, v in in_memory_store.items():
                if k == visit_id or getattr(v, "visit_id", None) == visit_id:
                    if hasattr(v, "calendar_status"):
                        v.calendar_status = CalendarSyncStatus.CALENDAR_CONFIRMED.value
                    if hasattr(v, "metadata") and isinstance(v.metadata, dict):
                        v.metadata["calendar_status"] = CalendarSyncStatus.CALENDAR_CONFIRMED.value
                        v.metadata["calendar_event_id"] = event_id

        return {
            "status": CalendarSyncStatus.CALENDAR_CONFIRMED.value,
            "event_id": event_id,
            "visit_id": visit_id,
        }

    async def handle_calendar_cancel(request: JobRequest) -> dict[str, Any]:
        payload = request.payload
        event_id = payload.get("event_id")
        visit_id = payload.get("visit_id")
        reason = payload.get("reason", "Customer requested cancellation")

        if not event_id:
            return {"status": "no_event_id"}

        provider = calendar_provider or create_calendar_provider()
        res = await provider.cancel_event(event_id, reason=reason)

        if db is not None and visit_id and ObjectId.is_valid(visit_id):
            await db.site_visits.update_one(
                {"_id": ObjectId(visit_id)},
                {"$set": {
                    "calendar_status": CalendarSyncStatus.CALENDAR_CANCELLED.value,
                    "updated_at": datetime.now(timezone.utc),
                }},
            )
        elif in_memory_store is not None and visit_id in in_memory_store:
            target = in_memory_store[visit_id]
            if hasattr(target, "calendar_status"):
                target.calendar_status = CalendarSyncStatus.CALENDAR_CANCELLED.value
            if hasattr(target, "metadata"):
                target.metadata["calendar_status"] = CalendarSyncStatus.CALENDAR_CANCELLED.value

        return {"status": CalendarSyncStatus.CALENDAR_CANCELLED.value, "cancelled": res.success}

    async def handle_calendar_sync(request: JobRequest) -> dict[str, Any]:
        payload = request.payload
        event_id = payload.get("event_id") or payload.get("resource_id", "sync_ping")
        external_state = payload.get("external_state") or {}

        reconcile_res = await CalendarSyncService.reconcile_external_event(
            db=db,
            event_id=event_id,
            external_state=external_state,
            in_memory_store=in_memory_store,
        )
        return reconcile_res.model_dump()

    async def handle_memory_summary(request: JobRequest) -> dict[str, Any]:
        payload = request.payload
        session_id = payload.get("session_id", "unknown_session")
        lead_id = payload.get("lead_id")
        outcome = payload.get("outcome", "completed")
        summary_text = payload.get("summary", "")

        # Durable save or sync
        if db is not None and lead_id and ObjectId.is_valid(lead_id):
            await db.leads.update_one(
                {"_id": ObjectId(lead_id)},
                {"$set": {
                    "last_conversation_summary": summary_text,
                    "last_interaction_at": datetime.now(timezone.utc),
                }},
            )
        return {"status": "saved", "session_id": session_id}

    async def handle_transfer_followup(request: JobRequest) -> dict[str, Any]:
        payload = request.payload
        session_id = payload.get("session_id")
        call_sid = payload.get("call_sid")
        reason = payload.get("reason", "escalation")
        destination = payload.get("destination")

        log_voice_event("transfer_followup_processed", {
            "session_id": session_id,
            "call_sid": call_sid,
            "reason": reason,
        })
        return {"status": "followup_recorded", "session_id": session_id}

    d.register_handler(JobType.CALENDAR_CREATE, handle_calendar_create)
    d.register_handler(JobType.CALENDAR_CANCEL, handle_calendar_cancel)
    d.register_handler(JobType.CALENDAR_SYNC, handle_calendar_sync)
    d.register_handler(JobType.MEMORY_SUMMARY, handle_memory_summary)
    d.register_handler(JobType.TRANSFER_FOLLOWUP, handle_transfer_followup)
