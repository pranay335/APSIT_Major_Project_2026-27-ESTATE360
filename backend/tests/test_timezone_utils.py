"""Tests for Phase 15 Timezone Utilities.
Covers:
1. IST (Asia/Kolkata) default timezone handling
2. UTC timezone conversion
3. Positive offset timezones (e.g. Asia/Tokyo +09:00, Asia/Dubai +04:00)
4. Negative offset timezones (e.g. America/New_York -05:00 / -04:00)
5. DST-observing timezones (e.g. Europe/London)
6. Naive datetime normalization
7. Idempotency normalization to UTC ISO-8601
8. Explicitly supplied timezone retention (no silent alteration)
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest

from app.core.timezone_utils import (
    OFFICE_TZ,
    UTC_TZ,
    ensure_timezone_aware,
    format_iso_with_tz,
    normalize_for_idempotency,
    to_office_tz,
    to_utc,
)


def test_ist_office_timezone_properties():
    """Verify default office timezone is Asia/Kolkata."""
    assert str(OFFICE_TZ) == "Asia/Kolkata"
    dt = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
    assert dt.utcoffset() == timedelta(hours=5, minutes=30)


def test_ensure_timezone_aware_naive_dt():
    """Verify naive datetime receives default office timezone without changing hour values."""
    naive = datetime(2026, 10, 15, 14, 30)
    aware = ensure_timezone_aware(naive)
    assert aware.tzinfo == OFFICE_TZ
    assert aware.hour == 14
    assert aware.minute == 30


def test_ensure_timezone_aware_preserves_existing_tz():
    """Verify timezone-aware datetime is untouched by ensure_timezone_aware."""
    ny_tz = ZoneInfo("America/New_York")
    ny_dt = datetime(2026, 10, 15, 9, 0, tzinfo=ny_tz)
    res = ensure_timezone_aware(ny_dt)
    assert res.tzinfo == ny_tz
    assert res.hour == 9


def test_to_utc_from_ist():
    """Verify converting an IST datetime to UTC correctly adjusts by -5:30."""
    ist_dt = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)  # 11:00 AM IST
    utc_dt = to_utc(ist_dt)
    assert utc_dt.tzinfo == UTC_TZ
    assert utc_dt.hour == 5
    assert utc_dt.minute == 30


def test_to_utc_from_positive_offset():
    """Verify conversion from positive offset (e.g., Tokyo +09:00)."""
    tokyo_tz = ZoneInfo("Asia/Tokyo")
    tokyo_dt = datetime(2026, 10, 15, 18, 0, tzinfo=tokyo_tz)
    utc_dt = to_utc(tokyo_dt)
    assert utc_dt.hour == 9
    assert utc_dt.minute == 0


def test_to_utc_from_negative_offset():
    """Verify conversion from negative offset (e.g., New York UTC-4 in October DST)."""
    ny_tz = ZoneInfo("America/New_York")
    ny_dt = datetime(2026, 10, 15, 8, 0, tzinfo=ny_tz)
    utc_dt = to_utc(ny_dt)
    assert utc_dt.hour == 12
    assert utc_dt.minute == 0


def test_to_office_tz():
    """Verify converting any datetime to Asia/Kolkata."""
    utc_dt = datetime(2026, 10, 15, 5, 30, tzinfo=UTC_TZ)
    ist_dt = to_office_tz(utc_dt)
    assert ist_dt.hour == 11
    assert ist_dt.minute == 0


def test_dst_observing_timezone():
    """Verify DST transitions are respected for London (BST vs GMT)."""
    london_tz = ZoneInfo("Europe/London")
    # July = British Summer Time (UTC+1)
    summer_dt = datetime(2026, 7, 15, 12, 0, tzinfo=london_tz)
    utc_summer = to_utc(summer_dt)
    assert utc_summer.hour == 11

    # December = GMT (UTC+0)
    winter_dt = datetime(2026, 12, 15, 12, 0, tzinfo=london_tz)
    utc_winter = to_utc(winter_dt)
    assert utc_winter.hour == 12


def test_normalize_for_idempotency_consistency():
    """Verify that equivalent times across timezones produce the exact same UTC normalized string."""
    dt_ist = datetime(2026, 10, 15, 15, 30, tzinfo=OFFICE_TZ)
    dt_utc = datetime(2026, 10, 15, 10, 0, tzinfo=UTC_TZ)
    dt_tokyo = datetime(2026, 10, 15, 19, 0, tzinfo=ZoneInfo("Asia/Tokyo"))

    norm_ist = normalize_for_idempotency(dt_ist)
    norm_utc = normalize_for_idempotency(dt_utc)
    norm_tokyo = normalize_for_idempotency(dt_tokyo)

    assert norm_ist == norm_utc
    assert norm_utc == norm_tokyo
    assert "2026-10-15T10:00:00+00:00" in norm_ist


def test_format_iso_with_tz():
    """Verify ISO format includes timezone offset."""
    dt = datetime(2026, 10, 15, 11, 0, tzinfo=OFFICE_TZ)
    formatted = format_iso_with_tz(dt)
    assert "+05:30" in formatted
