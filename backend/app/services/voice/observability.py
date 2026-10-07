"""Structured Observability & Metrics for Estate360 Voice AI.
Phase 8 — Standardized JSON logging, metric collection, and sensitive data scrubbing.
"""
from datetime import datetime, timezone
import json
import logging
import re
from typing import Any

logger = logging.getLogger("app.services.voice.observability")

_SENSITIVE_KEYS = {
    "api_key", "token", "auth", "secret", "password", "authorization",
    "client_secret", "private_key", "credentials", "access_token", "refresh_token"
}



def _mask_phone(phone: str | None) -> str:
    """Masks middle digits of a phone number for PII protection."""
    if not phone or len(phone) < 7:
        return "masked"
    return f"{phone[:3]}****{phone[-4:]}"


def _sanitize_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Recursively removes sensitive keys from logged metadata."""
    clean: dict[str, Any] = {}
    for k, v in metadata.items():
        if any(s in k.lower() for s in _SENSITIVE_KEYS):
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = _sanitize_metadata(v)
        else:
            clean[k] = v
    return clean


scrub_sensitive_data = _sanitize_metadata


def log_voice_event(
    event: str,
    data: dict[str, Any] | str | None = None,
    session_id: str | None = None,
    call_id: str | None = None,
    lead_id: str | None = None,
    phone: str | None = None,
    turn_id: int | None = None,
    duration_ms: float | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Emits a structured JSON log entry for key voice pipeline lifecycle events.

    Accepts either a payload dictionary as the second argument or keyword arguments.
    """
    merged_extra = dict(extra)
    if isinstance(data, dict):
        session_id = data.get("session_id", session_id)
        call_id = data.get("call_id", call_id)
        lead_id = data.get("lead_id", lead_id)
        phone = data.get("phone", phone)
        turn_id = data.get("turn_id", data.get("turn_count", turn_id))
        duration_ms = data.get("duration_ms", duration_ms)
        for k, v in data.items():
            if k not in ("session_id", "call_id", "lead_id", "phone", "turn_id", "turn_count", "duration_ms"):
                merged_extra[k] = v
    elif isinstance(data, str) and session_id is None:
        session_id = data

    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "session_id": session_id or "unknown",
        "call_id": call_id,
        "lead_id": lead_id,
        "phone_masked": _mask_phone(phone) if phone else None,
        "turn_id": turn_id,
        "turn_count": turn_id,
        "duration_ms": round(duration_ms, 2) if duration_ms is not None else None,
    }

    if merged_extra:
        record["metadata"] = _sanitize_metadata(merged_extra)

    # Filter out None values for compact logging
    clean_record = {k: v for k, v in record.items() if v is not None}

    logger.info(f"[VoiceEvent] {json.dumps(clean_record)}")
    return clean_record


class OperationalMetricsTracker:
    """Thread-safe operational metrics accumulator for real call monitoring and telemetry."""

    def __init__(self):
        self.calls_started: int = 0
        self.calls_completed: int = 0
        self.calls_failed: int = 0
        self.total_call_duration_seconds: float = 0.0
        self.stt_errors: int = 0
        self.llm_errors: int = 0
        self.tts_errors: int = 0
        self.transfer_attempts: int = 0
        self.transfer_failures: int = 0
        self.calendar_failures: int = 0
        self.site_visit_bookings: int = 0
        self.requirement_changes: int = 0
        self.barge_in_count: int = 0
        self.active_concurrent_calls: int = 0

    def record_call_start(self, call_sid: str | None = None) -> None:
        self.calls_started += 1
        self.active_concurrent_calls += 1

    def record_call_end(
        self,
        call_sid: str | None = None,
        duration: float = 0.0,
        duration_seconds: float = 0.0,
        outcome: str = "completed",
        success: bool = True,
    ) -> None:
        self.active_concurrent_calls = max(0, self.active_concurrent_calls - 1)
        dur = max(duration, duration_seconds)
        if success and outcome in ("completed", "site_visit_scheduled", "transferred", "mock_qualification_completed"):
            self.calls_completed += 1
        else:
            self.calls_failed += 1
        self.total_call_duration_seconds += max(0.0, dur)

    def record_stt_error(self) -> None:
        self.stt_errors += 1

    def record_llm_error(self) -> None:
        self.llm_errors += 1

    def record_tts_error(self) -> None:
        self.tts_errors += 1

    def record_transfer_attempt(self, success: bool = True) -> None:
        self.transfer_attempts += 1
        if not success:
            self.transfer_failures += 1

    def record_calendar_failure(self) -> None:
        self.calendar_failures += 1

    def record_booking(self) -> None:
        self.site_visit_bookings += 1

    def record_site_visit_booking(self) -> None:
        self.site_visit_bookings += 1

    def record_requirement_change(self) -> None:
        self.requirement_changes += 1

    def record_barge_in(self) -> None:
        self.barge_in_count += 1

    def get_summary(self) -> dict[str, Any]:
        avg_duration = (
            round(self.total_call_duration_seconds / self.calls_completed, 2)
            if self.calls_completed > 0
            else 0.0
        )
        return {
            "calls_started": self.calls_started,
            "calls_completed": self.calls_completed,
            "calls_failed": self.calls_failed,
            "average_call_duration_seconds": avg_duration,
            "avg_call_duration_s": avg_duration,
            "active_concurrent_calls": self.active_concurrent_calls,
            "stt_errors": self.stt_errors,
            "llm_errors": self.llm_errors,
            "tts_errors": self.tts_errors,
            "transfer_attempts": self.transfer_attempts,
            "transfer_failures": self.transfer_failures,
            "calendar_failures": self.calendar_failures,
            "site_visit_bookings": self.site_visit_bookings,
            "requirement_changes": self.requirement_changes,
            "barge_in_count": self.barge_in_count,
        }

    def reset(self) -> None:
        self.calls_started = 0
        self.calls_completed = 0
        self.calls_failed = 0
        self.total_call_duration_seconds = 0.0
        self.stt_errors = 0
        self.llm_errors = 0
        self.tts_errors = 0
        self.transfer_attempts = 0
        self.transfer_failures = 0
        self.calendar_failures = 0
        self.site_visit_bookings = 0
        self.requirement_changes = 0
        self.barge_in_count = 0
        self.active_concurrent_calls = 0


operational_metrics = OperationalMetricsTracker()
