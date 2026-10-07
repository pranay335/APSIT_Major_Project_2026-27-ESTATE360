"""Job Models and Telemetry.
Phase 16 — Framework-independent background job representations.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any
import uuid

from pydantic import BaseModel, Field


class JobType(str, Enum):
    """Supported background job types in Estate360."""
    CALENDAR_CREATE = "calendar_create"
    CALENDAR_CANCEL = "calendar_cancel"
    CALENDAR_SYNC = "calendar_sync"
    MEMORY_SUMMARY = "memory_summary"
    TRANSFER_FOLLOWUP = "transfer_followup"


class JobStatus(str, Enum):
    """Lifecycle status for a background job."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"
    EXHAUSTED = "exhausted"


class JobRequest(BaseModel):
    """Structured request for dispatching a background job."""
    job_id: str = Field(default_factory=lambda: f"job_{uuid.uuid4().hex[:12]}")
    job_type: JobType
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None
    max_retries: int = 3
    retry_count: int = 0
    session_id: str | None = None
    lead_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class JobResult(BaseModel):
    """Standardized result of a background job execution."""
    job_id: str
    job_type: JobType
    success: bool
    status: JobStatus
    result: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    error_type: str | None = None
    attempts: int = 1
    duration_ms: float = 0.0


class JobTelemetry(BaseModel):
    """In-memory telemetry counters for background jobs."""
    jobs_submitted: int = 0
    jobs_succeeded: int = 0
    jobs_failed: int = 0
    jobs_retried: int = 0
    jobs_exhausted: int = 0

    def record_submission(self) -> None:
        self.jobs_submitted += 1

    def record_success(self) -> None:
        self.jobs_succeeded += 1

    def record_failure(self, exhausted: bool = False) -> None:
        if exhausted:
            self.jobs_exhausted += 1
            self.jobs_failed += 1
        else:
            self.jobs_retried += 1
