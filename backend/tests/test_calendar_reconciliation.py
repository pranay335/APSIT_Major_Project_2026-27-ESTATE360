"""Tests for Calendar Conflict Reconciliation.
Phase 16 — Verifies reconciliation logic when external events are moved, cancelled,
or deleted outside Estate360.
"""
from datetime import datetime
import pytest

from app.core.timezone_utils import OFFICE_TZ
from app.services.calendar.sync import (
    CalendarReconciliationResult,
    CalendarSyncService,
    CalendarSyncStatus,
)


@pytest.mark.asyncio
async def test_reconcile_unchanged_event():
    """Verify external event matching internal state results in 'unchanged' action."""
    slot = datetime(2026, 10, 25, 10, 0, tzinfo=OFFICE_TZ)
    store = {
        "visit_rec_1": {
            "visit_id": "visit_rec_1",
            "calendar_event_id": "ext_evt_1",
            "scheduled_at": slot,
            "calendar_status": "calendar_confirmed",
        }
    }

    result = await CalendarSyncService.reconcile_external_event(
        db=None,
        event_id="ext_evt_1",
        external_state={"status": "confirmed", "start": slot.isoformat()},
        in_memory_store=store,
    )
    assert result.action_taken == "unchanged"
    assert result.status == "verified"


@pytest.mark.asyncio
async def test_reconcile_moved_event():
    """Verify external event rescheduled to a new time updates internal site visit slot."""
    old_slot = datetime(2026, 10, 25, 10, 0, tzinfo=OFFICE_TZ)
    new_slot = datetime(2026, 10, 25, 15, 0, tzinfo=OFFICE_TZ)
    store = {
        "visit_rec_2": {
            "visit_id": "visit_rec_2",
            "calendar_event_id": "ext_evt_2",
            "scheduled_at": old_slot,
            "calendar_status": "calendar_confirmed",
        }
    }

    result = await CalendarSyncService.reconcile_external_event(
        db=None,
        event_id="ext_evt_2",
        external_state={"status": "confirmed", "start": new_slot.isoformat()},
        in_memory_store=store,
    )
    assert result.action_taken == "updated"
    assert result.new_slot == new_slot
    assert store["visit_rec_2"]["scheduled_at"] == new_slot


@pytest.mark.asyncio
async def test_reconcile_cancelled_event_flags_discrepancy():
    """Verify external event cancellation flags a discrepancy and follow-up without silently deleting booking."""
    slot = datetime(2026, 10, 25, 10, 0, tzinfo=OFFICE_TZ)
    store = {
        "visit_rec_3": {
            "visit_id": "visit_rec_3",
            "calendar_event_id": "ext_evt_3",
            "scheduled_at": slot,
            "calendar_status": "calendar_confirmed",
        }
    }

    result = await CalendarSyncService.reconcile_external_event(
        db=None,
        event_id="ext_evt_3",
        external_state={"status": "cancelled"},
        in_memory_store=store,
    )
    assert result.action_taken == "flagged_discrepancy"
    assert result.details.get("requires_agent_followup") is True
    assert store["visit_rec_3"]["calendar_status"] == CalendarSyncStatus.CALENDAR_CANCELLED.value
    assert store["visit_rec_3"]["requires_agent_followup"] is True


@pytest.mark.asyncio
async def test_reconcile_unknown_event_safely_ignored():
    """Verify unknown external events return 'ignored' without throwing errors."""
    result = await CalendarSyncService.reconcile_external_event(
        db=None,
        event_id="unknown_event_xyz",
        external_state={"status": "confirmed"},
        in_memory_store={},
    )
    assert result.action_taken == "ignored"
    assert result.status == "unknown_event"
