"""Timezone Utilities for Estate360.
Phase 15 — Unified timezone handling across Voice AI, Site Visits, and External Providers.

Distinguishes:
1. Customer-requested local time
2. Estate360 office timezone (Asia/Kolkata / IST)
3. UTC storage / provider synchronization time
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Authoritative Estate360 Office / Business Timezone
OFFICE_TZ = ZoneInfo("Asia/Kolkata")
UTC_TZ = timezone.utc


def ensure_timezone_aware(dt: datetime, default_tz: ZoneInfo | timezone = OFFICE_TZ) -> datetime:
    """Ensures a datetime is timezone-aware.
    If dt is naive, it attaches default_tz (defaulting to Asia/Kolkata).
    Never silently alters an explicitly supplied timezone.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=default_tz)
    return dt


def to_utc(dt: datetime, default_tz: ZoneInfo | timezone = OFFICE_TZ) -> datetime:
    """Normalizes any datetime (naive or aware) to UTC.
    If naive, assumes default_tz (Asia/Kolkata).
    """
    aware_dt = ensure_timezone_aware(dt, default_tz=default_tz)
    return aware_dt.astimezone(UTC_TZ)


def to_office_tz(dt: datetime, default_tz: ZoneInfo | timezone = OFFICE_TZ) -> datetime:
    """Converts any datetime to Estate360 office timezone (Asia/Kolkata).
    If naive, assumes default_tz.
    """
    aware_dt = ensure_timezone_aware(dt, default_tz=default_tz)
    return aware_dt.astimezone(OFFICE_TZ)


def normalize_for_idempotency(dt: datetime, default_tz: ZoneInfo | timezone = OFFICE_TZ) -> str:
    """Normalizes a datetime to an ISO-8601 UTC string for deterministic idempotency hashing.
    Truncates microseconds to seconds for cross-provider stability.
    """
    utc_dt = to_utc(dt, default_tz=default_tz)
    return utc_dt.replace(microsecond=0).isoformat()


def format_iso_with_tz(dt: datetime, default_tz: ZoneInfo | timezone = OFFICE_TZ) -> str:
    """Formats datetime as ISO-8601 preserving the timezone offset."""
    aware_dt = ensure_timezone_aware(dt, default_tz=default_tz)
    return aware_dt.isoformat()
