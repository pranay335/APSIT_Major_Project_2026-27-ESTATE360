"""Tests for Phase 14 Distributed Call Safety, Locking, and Idempotency.
Covers:
1. single-instance in-memory lock acquisition
2. lock contention and timeout failure
3. idempotent turn processing check
4. duplicate site visit booking prevention
5. duplicate escalation prevention
6. duplicate call completion prevention
7. concurrent state updates
8. distributed coordinator graceful fallback when Redis is absent
"""
import asyncio
import pytest

from app.services.voice.concurrency import (
    DistributedCallSafetyCoordinator,
    get_call_safety_coordinator,
)


@pytest.mark.asyncio
async def test_coordinator_in_memory_lock_acquisition():
    """Verify in-memory lock acquisition and release."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    async with coordinator.acquire_lock("test_call_turn", timeout_seconds=1.0) as acquired:
        assert acquired is True


@pytest.mark.asyncio
async def test_coordinator_lock_contention_and_timeout():
    """Verify secondary lock request times out when lock is held."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    holder_started = asyncio.Event()

    async def hold_lock():
        async with coordinator.acquire_lock("contended_resource", timeout_seconds=2.0) as acq:
            assert acq is True
            holder_started.set()
            await asyncio.sleep(0.4)

    holder = asyncio.create_task(hold_lock())
    await holder_started.wait()

    # Attempt to acquire same lock with very short timeout
    async with coordinator.acquire_lock("contended_resource", timeout_seconds=0.05) as acquired:
        assert acquired is False

    await holder



@pytest.mark.asyncio
async def test_idempotent_turn_processing():
    """Verify duplicate turn with the same session_id and turn_id is detected."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    key = "turn:stream_123:turn_1"

    # First attempt: not duplicate
    is_dup1, _ = await coordinator.check_and_set_idempotency(key, scope="turn")
    assert is_dup1 is False

    # Second attempt: detected as duplicate
    is_dup2, payload = await coordinator.check_and_set_idempotency(key, scope="turn")
    assert is_dup2 is True
    assert payload is not None


@pytest.mark.asyncio
async def test_duplicate_site_visit_booking_prevention():
    """Verify duplicate site visit booking attempts across instances are prevented."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    booking_key = "lead_456:prop_789:2026-10-15T11:00:00"

    is_dup, _ = await coordinator.check_and_set_idempotency(
        booking_key, scope="booking", result_payload={"visit_id": "vis_999", "status": "booked"}
    )
    assert is_dup is False

    # Repeated confirmation attempt
    is_dup_again, existing = await coordinator.check_and_set_idempotency(booking_key, scope="booking")
    assert is_dup_again is True
    assert existing.get("visit_id") == "vis_999"


@pytest.mark.asyncio
async def test_duplicate_escalation_prevention():
    """Verify duplicate human escalation requests for the same session and reason are suppressed."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    esc_key = "esc:sess_789:negotiation_request"

    is_dup1, _ = await coordinator.check_and_set_idempotency(
        esc_key, scope="escalation", result_payload={"escalation_id": "esc_123"}
    )
    assert is_dup1 is False

    is_dup2, payload = await coordinator.check_and_set_idempotency(esc_key, scope="escalation")
    assert is_dup2 is True
    assert payload.get("escalation_id") == "esc_123"


@pytest.mark.asyncio
async def test_duplicate_call_completion_prevention():
    """Verify a call cannot be completed twice by competing gateway processes."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    completion_key = "complete:stream_call_final"

    is_dup1, _ = await coordinator.check_and_set_idempotency(
        completion_key, scope="call_completion", result_payload={"status": "completed"}
    )
    assert is_dup1 is False

    is_dup2, res = await coordinator.check_and_set_idempotency(completion_key, scope="call_completion")
    assert is_dup2 is True
    assert res.get("status") == "completed"


@pytest.mark.asyncio
async def test_concurrent_state_updates_isolation():
    """Verify concurrent tasks serialized by lock do not race on shared resource."""
    coordinator = DistributedCallSafetyCoordinator(redis_url=None)
    shared_counter = [0]

    async def increment_task():
        async with coordinator.acquire_lock("counter_lock", timeout_seconds=2.0) as acq:
            assert acq is True
            current = shared_counter[0]
            await asyncio.sleep(0.01)
            shared_counter[0] = current + 1

    await asyncio.gather(*(increment_task() for _ in range(5)))
    assert shared_counter[0] == 5


@pytest.mark.asyncio
async def test_coordinator_graceful_fallback_when_redis_offline():
    """Verify coordinator cleanly falls back to in-memory mode when Redis URL points to offline host."""
    coordinator = DistributedCallSafetyCoordinator(redis_url="redis://127.0.0.1:59999/0")
    # Will fail Redis ping and fall back to in-memory
    async with coordinator.acquire_lock("offline_fallback_test", timeout_seconds=1.0) as acq:
        assert acq is True

    is_dup, _ = await coordinator.check_and_set_idempotency("key_fallback", scope="fallback")
    assert is_dup is False
