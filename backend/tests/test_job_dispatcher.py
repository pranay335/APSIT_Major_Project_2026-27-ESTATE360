"""Tests for JobDispatcher.
Phase 16 — Verification of job registration, bounded retries, exponential backoff,
idempotency caching, telemetry counters, and shutdown safety.
"""
import asyncio
import pytest

from app.services.jobs.dispatcher import JobDispatcher
from app.services.jobs.models import JobRequest, JobResult, JobStatus, JobType


@pytest.mark.asyncio
async def test_job_dispatcher_registration_and_execution():
    """Verify standard handler registration and successful execution."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)

    async def sample_handler(req: JobRequest) -> dict:
        return {"processed": True, "value": req.payload.get("data")}

    dispatcher.register_handler(JobType.CALENDAR_CREATE, sample_handler)

    req = JobRequest(
        job_type=JobType.CALENDAR_CREATE,
        payload={"data": "test_payload"},
    )
    result = await dispatcher.execute_job(req)

    assert result.success is True
    assert result.status == JobStatus.COMPLETED
    assert result.result["processed"] is True
    assert result.result["value"] == "test_payload"
    assert result.attempts == 1
    assert dispatcher.telemetry.jobs_submitted == 1
    assert dispatcher.telemetry.jobs_succeeded == 1


@pytest.mark.asyncio
async def test_job_dispatcher_missing_handler():
    """Verify execution safely fails when no handler is registered for a JobType."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)

    req = JobRequest(job_type=JobType.TRANSFER_FOLLOWUP)
    result = await dispatcher.execute_job(req)

    assert result.success is False
    assert result.status == JobStatus.FAILED
    assert result.error_type == "MissingHandlerError"
    assert dispatcher.telemetry.jobs_failed == 1


@pytest.mark.asyncio
async def test_job_dispatcher_idempotency_caching():
    """Verify duplicate job submissions return cached results without re-executing."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    call_count = 0

    async def counting_handler(req: JobRequest) -> dict:
        nonlocal call_count
        call_count += 1
        return {"count": call_count}

    dispatcher.register_handler(JobType.MEMORY_SUMMARY, counting_handler)

    req1 = JobRequest(
        job_type=JobType.MEMORY_SUMMARY,
        idempotency_key="idemp_test_123",
        payload={"session": "s1"},
    )
    res1 = await dispatcher.execute_job(req1)
    assert res1.success is True
    assert call_count == 1

    # Second call with identical idempotency key
    req2 = JobRequest(
        job_type=JobType.MEMORY_SUMMARY,
        idempotency_key="idemp_test_123",
        payload={"session": "s1"},
    )
    res2 = await dispatcher.execute_job(req2)
    assert res2.success is True
    assert res2.result["count"] == 1
    assert call_count == 1  # Handler was NOT called a second time


@pytest.mark.asyncio
async def test_job_dispatcher_retry_and_success():
    """Verify transient failures trigger bounded retries with exponential backoff and succeed."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    attempts = 0

    async def flaky_handler(req: JobRequest) -> dict:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise ConnectionError("Transient network failure")
        return {"recovered": True}

    dispatcher.register_handler(JobType.CALENDAR_SYNC, flaky_handler)

    req = JobRequest(
        job_type=JobType.CALENDAR_SYNC,
        max_retries=3,
    )
    result = await dispatcher.execute_job(req)

    assert result.success is True
    assert result.status == JobStatus.COMPLETED
    assert result.attempts == 2
    assert dispatcher.telemetry.jobs_retried == 1
    assert dispatcher.telemetry.jobs_succeeded == 1


@pytest.mark.asyncio
async def test_job_dispatcher_retry_exhaustion():
    """Verify persistent failures exhaust retries and record failure without uncaught crashes."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)
    attempts = 0

    async def failing_handler(req: JobRequest) -> dict:
        nonlocal attempts
        attempts += 1
        raise ValueError("Permanent validation error")

    dispatcher.register_handler(JobType.CALENDAR_CANCEL, failing_handler)

    req = JobRequest(
        job_type=JobType.CALENDAR_CANCEL,
        max_retries=2,
    )
    result = await dispatcher.execute_job(req)

    assert result.success is False
    assert result.status == JobStatus.EXHAUSTED
    assert result.attempts == 3  # Initial try + 2 retries
    assert dispatcher.telemetry.jobs_exhausted == 1
    assert dispatcher.telemetry.jobs_failed == 1


@pytest.mark.asyncio
async def test_job_dispatcher_shutdown():
    """Verify graceful shutdown terminates active background tasks cleanly."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)

    async def slow_handler(req: JobRequest) -> dict:
        await asyncio.sleep(2.0)
        return {"done": True}

    dispatcher.register_handler(JobType.CALENDAR_CREATE, slow_handler)

    req = JobRequest(job_type=JobType.CALENDAR_CREATE)
    task = await dispatcher.dispatch(req, execute_inline=False)

    assert isinstance(task, asyncio.Task)
    # Trigger shutdown
    await dispatcher.shutdown(timeout=0.05)
    assert len(dispatcher._running_tasks) == 0
