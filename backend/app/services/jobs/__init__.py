"""Jobs Package Initialization.
Phase 16 — Background Job Abstraction.
"""
from app.services.jobs.dispatcher import (
    JobDispatcher,
    get_job_dispatcher,
    set_job_dispatcher,
)
from app.services.jobs.handlers import setup_default_job_handlers
from app.services.jobs.models import (
    JobRequest,
    JobResult,
    JobStatus,
    JobTelemetry,
    JobType,
)

__all__ = [
    "JobType",
    "JobStatus",
    "JobRequest",
    "JobResult",
    "JobTelemetry",
    "JobDispatcher",
    "get_job_dispatcher",
    "set_job_dispatcher",
    "setup_default_job_handlers",
]
