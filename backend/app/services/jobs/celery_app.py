"""Celery Configuration and Task Definitions.
Phase 16 — Celery worker integration for asynchronous Estate360 background jobs.
"""
import asyncio
import logging
from typing import Any

from app.core.config import settings
from app.services.jobs.dispatcher import get_job_dispatcher
from app.services.jobs.models import JobRequest, JobType

logger = logging.getLogger(__name__)

celery_app = None

try:
    from celery import Celery

    celery_app = Celery(
        "estate360",
        broker=settings.estate360_redis_url,
        backend=settings.estate360_redis_url,
    )

    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="Asia/Kolkata",
        enable_utc=True,
        task_track_started=True,
        task_time_limit=300,  # 5 min max
        task_acks_late=True,
    )
except Exception as e:
    logger.warning(f"[Celery] Could not initialize Celery application: {e}. In-process dispatcher will be used.")


def _run_async_job(request: JobRequest) -> dict[str, Any]:
    """Helper to run async JobDispatcher execution within a synchronous Celery worker."""
    dispatcher = get_job_dispatcher()
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    result = loop.run_until_complete(dispatcher.execute_job(request))
    return result.model_dump()


if celery_app:
    @celery_app.task(bind=True, max_retries=3, default_retry_delay=2)
    def create_calendar_event_task(self, payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        """Celery task for creating an external calendar event."""
        req = JobRequest(
            job_type=JobType.CALENDAR_CREATE,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)

    @celery_app.task(bind=True, max_retries=3, default_retry_delay=2)
    def cancel_calendar_event_task(self, payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        """Celery task for cancelling an external calendar event."""
        req = JobRequest(
            job_type=JobType.CALENDAR_CANCEL,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)

    @celery_app.task(bind=True, max_retries=3, default_retry_delay=2)
    def sync_calendar_event_task(self, payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        """Celery task for reconciling external calendar webhook events."""
        req = JobRequest(
            job_type=JobType.CALENDAR_SYNC,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)

    @celery_app.task(bind=True, max_retries=3, default_retry_delay=2)
    def memory_summary_task(self, payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        """Celery task for incremental conversation memory summarization."""
        req = JobRequest(
            job_type=JobType.MEMORY_SUMMARY,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=2,
        )
        return _run_async_job(req)

    @celery_app.task(bind=True, max_retries=3, default_retry_delay=2)
    def transfer_followup_task(self, payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        """Celery task for human escalation follow-up records."""
        req = JobRequest(
            job_type=JobType.TRANSFER_FOLLOWUP,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)
else:
    def create_calendar_event_task(payload: dict[str, Any], idempotency_key: str | None = None, self: Any = None) -> dict[str, Any]:
        """Fallback task for creating an external calendar event."""
        req = JobRequest(
            job_type=JobType.CALENDAR_CREATE,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)

    def cancel_calendar_event_task(payload: dict[str, Any], idempotency_key: str | None = None, self: Any = None) -> dict[str, Any]:
        """Fallback task for cancelling an external calendar event."""
        req = JobRequest(
            job_type=JobType.CALENDAR_CANCEL,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)

    def sync_calendar_event_task(payload: dict[str, Any], idempotency_key: str | None = None, self: Any = None) -> dict[str, Any]:
        """Fallback task for reconciling external calendar webhook events."""
        req = JobRequest(
            job_type=JobType.CALENDAR_SYNC,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)

    def memory_summary_task(payload: dict[str, Any], idempotency_key: str | None = None, self: Any = None) -> dict[str, Any]:
        """Fallback task for incremental conversation memory summarization."""
        req = JobRequest(
            job_type=JobType.MEMORY_SUMMARY,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=2,
        )
        return _run_async_job(req)

    def transfer_followup_task(payload: dict[str, Any], idempotency_key: str | None = None, self: Any = None) -> dict[str, Any]:
        """Fallback task for human escalation follow-up records."""
        req = JobRequest(
            job_type=JobType.TRANSFER_FOLLOWUP,
            payload=payload,
            idempotency_key=idempotency_key,
            max_retries=3,
        )
        return _run_async_job(req)
