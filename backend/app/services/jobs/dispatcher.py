"""Job Dispatcher Implementation.
Phase 16 — Framework-independent background job execution and dispatching with
bounded retries, exponential backoff, idempotency, structured telemetry, and failure compensation.
"""
import asyncio
import logging
import time
from typing import Any, Callable, Coroutine, Dict

from app.services.jobs.models import (
    JobRequest,
    JobResult,
    JobStatus,
    JobTelemetry,
    JobType,
)
from app.services.voice.observability import log_voice_event, scrub_sensitive_data

logger = logging.getLogger(__name__)

HandlerFunc = Callable[[JobRequest], Coroutine[Any, Any, dict[str, Any]]]


class JobDispatcher:
    """Manages background job dispatching, bounded retry execution, idempotency,
    and structured telemetry across worker backends.
    """

    def __init__(
        self,
        base_retry_delay: float = 0.05,
        max_idempotency_entries: int = 1000,
    ):
        self._handlers: Dict[JobType, HandlerFunc] = {}
        self._idempotency_cache: Dict[str, JobResult] = {}
        self._max_idempotency_entries = max_idempotency_entries
        self._base_retry_delay = base_retry_delay
        self._telemetry = JobTelemetry()
        self._running_tasks: set[asyncio.Task] = set()

    @property
    def telemetry(self) -> JobTelemetry:
        return self._telemetry

    def register_handler(self, job_type: JobType, handler: HandlerFunc) -> None:
        """Registers an asynchronous handler for a specific JobType."""
        self._handlers[job_type] = handler

    def has_handler(self, job_type: JobType) -> bool:
        return job_type in self._handlers

    def _cache_idempotent_result(self, key: str, result: JobResult) -> None:
        if len(self._idempotency_cache) >= self._max_idempotency_entries:
            # Simple eviction of oldest item
            first_key = next(iter(self._idempotency_cache))
            del self._idempotency_cache[first_key]
        self._idempotency_cache[key] = result

    async def execute_job(self, request: JobRequest, _already_recorded_submission: bool = False) -> JobResult:
        """Directly executes a job with bounded exponential backoff and idempotency."""
        if not _already_recorded_submission:
            self._telemetry.record_submission()

        # Idempotency check
        if request.idempotency_key and request.idempotency_key in self._idempotency_cache:
            cached = self._idempotency_cache[request.idempotency_key]
            logger.info(
                f"[JobDispatcher] Idempotent hit for job {request.job_id} "
                f"with key {request.idempotency_key}"
            )
            return cached

        handler = self._handlers.get(request.job_type)
        if not handler:
            err_msg = f"No handler registered for job type: {request.job_type.value}"
            logger.error(f"[JobDispatcher] {err_msg}")
            self._telemetry.record_failure(exhausted=True)
            res = JobResult(
                job_id=request.job_id,
                job_type=request.job_type,
                success=False,
                status=JobStatus.FAILED,
                error=err_msg,
                error_type="MissingHandlerError",
                attempts=1,
            )
            if request.idempotency_key:
                self._cache_idempotent_result(request.idempotency_key, res)
            return res

        attempts = 0
        start_time = time.perf_counter()

        while attempts <= request.max_retries:
            attempts += 1
            request.retry_count = attempts - 1
            try:
                logger.info(
                    f"[JobDispatcher] Executing job {request.job_id} ({request.job_type.value}) - attempt {attempts}"
                )
                payload_scrubbed = scrub_sensitive_data(request.payload)
                log_voice_event("job_started", {
                    "job_id": request.job_id,
                    "job_type": request.job_type.value,
                    "attempt": attempts,
                    "session_id": request.session_id,
                    "lead_id": request.lead_id,
                })

                handler_res = await handler(request)
                duration_ms = (time.perf_counter() - start_time) * 1000.0

                self._telemetry.record_success()
                log_voice_event("job_succeeded", {
                    "job_id": request.job_id,
                    "job_type": request.job_type.value,
                    "duration_ms": duration_ms,
                    "attempts": attempts,
                })

                success_res = JobResult(
                    job_id=request.job_id,
                    job_type=request.job_type,
                    success=True,
                    status=JobStatus.COMPLETED,
                    result=handler_res or {},
                    attempts=attempts,
                    duration_ms=duration_ms,
                )
                if request.idempotency_key:
                    self._cache_idempotent_result(request.idempotency_key, success_res)
                return success_res

            except Exception as e:
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                error_type = type(e).__name__
                error_msg = str(e)

                if attempts <= request.max_retries:
                    self._telemetry.record_failure(exhausted=False)
                    delay = self._base_retry_delay * (2 ** (attempts - 1))
                    logger.warning(
                        f"[JobDispatcher] Job {request.job_id} failed on attempt {attempts}/{request.max_retries + 1}: "
                        f"{error_type} - {error_msg}. Retrying in {delay:.2f}s..."
                    )
                    log_voice_event("job_retried", {
                        "job_id": request.job_id,
                        "job_type": request.job_type.value,
                        "attempt": attempts,
                        "error_type": error_type,
                        "delay_s": delay,
                    })
                    await asyncio.sleep(delay)
                else:
                    self._telemetry.record_failure(exhausted=True)
                    logger.error(
                        f"[JobDispatcher] Job {request.job_id} exhausted all {attempts} attempts. Final failure: {error_msg}"
                    )
                    log_voice_event("job_exhausted", {
                        "job_id": request.job_id,
                        "job_type": request.job_type.value,
                        "attempts": attempts,
                        "error_type": error_type,
                        "error": error_msg,
                    })
                    exhausted_res = JobResult(
                        job_id=request.job_id,
                        job_type=request.job_type,
                        success=False,
                        status=JobStatus.EXHAUSTED,
                        error=error_msg,
                        error_type=error_type,
                        attempts=attempts,
                        duration_ms=duration_ms,
                    )
                    if request.idempotency_key:
                        self._cache_idempotent_result(request.idempotency_key, exhausted_res)
                    return exhausted_res

        # Safety fallback
        return JobResult(
            job_id=request.job_id,
            job_type=request.job_type,
            success=False,
            status=JobStatus.EXHAUSTED,
            error="Exhausted maximum retry loops",
            attempts=attempts,
        )

    async def dispatch(self, request: JobRequest, execute_inline: bool = True) -> JobResult | asyncio.Task:
        """Dispatches a job. If execute_inline is True, awaits completion and returns JobResult.
        If execute_inline is False, schedules as an asynchronous background task and tracks it.
        """
        if execute_inline:
            return await self.execute_job(request)

        self._telemetry.record_submission()
        task = asyncio.create_task(self.execute_job(request, _already_recorded_submission=True))
        self._running_tasks.add(task)
        task.add_done_callback(self._running_tasks.discard)
        return task

    async def shutdown(self, timeout: float = 5.0) -> None:
        """Gracefully waits for active in-flight jobs to terminate during application shutdown."""
        if not self._running_tasks:
            return

        logger.info(f"[JobDispatcher] Shutting down with {len(self._running_tasks)} active tasks...")
        _, pending = await asyncio.wait(self._running_tasks, timeout=timeout)
        for t in pending:
            t.cancel()
        self._running_tasks.clear()


# Global singleton dispatcher instance
_global_job_dispatcher: JobDispatcher | None = None


def get_job_dispatcher() -> JobDispatcher:
    """Returns or lazily creates the global JobDispatcher singleton."""
    global _global_job_dispatcher
    if _global_job_dispatcher is None:
        _global_job_dispatcher = JobDispatcher()
        try:
            from app.services.jobs.handlers import register_default_handlers
            register_default_handlers(_global_job_dispatcher)
        except Exception as e:
            logger.warning(f"Could not register default handlers on JobDispatcher: {e}")
    return _global_job_dispatcher


def set_job_dispatcher(dispatcher: JobDispatcher | None) -> None:
    """Explicitly injects or resets the global JobDispatcher singleton."""
    global _global_job_dispatcher
    _global_job_dispatcher = dispatcher
