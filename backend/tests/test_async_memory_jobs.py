"""Tests for Asynchronous Memory Jobs.
Phase 16 — Verifies MemoryService integration with JobDispatcher,
preserving versioning, stale generation protection, and failure isolation.
"""
import asyncio
import pytest

from app.services.jobs.dispatcher import JobDispatcher
from app.services.voice.memory import ConversationMemoryService
from app.services.voice.state import ConversationState


@pytest.mark.asyncio
async def test_memory_summarization_through_job_dispatcher():
    """Verify memory summarization dispatched through JobDispatcher succeeds and updates state."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)

    async def mock_llm(prompt: str) -> str:
        return "Customer is looking for a 3BHK in Thane with a budget of 2.5 Cr."

    mem_service = ConversationMemoryService(llm_client=mock_llm)
    state = ConversationState(turn_count=4)
    turns = [
        {"role": "user", "content": "I want a 3BHK in Thane"},
        {"role": "agent", "content": "Got it, and what is your budget?"},
        {"role": "user", "content": "Around 2.5 Crore"},
        {"role": "agent", "content": "Understood."},
    ]

    task = await mem_service.dispatch_summary_job(
        session_id="session_mem_1",
        state=state,
        turns=turns,
        outcome="in_progress",
        dispatcher=dispatcher,
    )
    # Await background task
    res = await task
    assert res.success is True
    assert "3BHK in Thane" in (state.conversation_summary or "")
    assert dispatcher.telemetry.jobs_submitted == 1
    assert dispatcher.telemetry.jobs_succeeded == 1


@pytest.mark.asyncio
async def test_memory_summarization_stale_generation_protection():
    """Verify older summary generation is discarded if a newer generation was queued."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)

    async def slow_llm(prompt: str) -> str:
        return "Stale summary version 1"

    mem_service = ConversationMemoryService(llm_client=slow_llm)
    state = ConversationState(turn_count=2, conversation_summary="Original summary")

    # Hold session lock to simulate contention
    lock = mem_service._get_session_lock("session_stale_1")
    await lock.acquire()

    task = asyncio.create_task(mem_service.update_session_memory(
        session_id="session_stale_1",
        state=state,
        turns=[],
        outcome="in_progress",
    ))
    await asyncio.sleep(0.01)

    # Newer generation arrives while older generation is pending lock
    mem_service._session_versions["session_stale_1"] = 99
    lock.release()

    summary = await task
    # Summary should be preserved without overwriting from the older generation
    assert summary == "Original summary"


@pytest.mark.asyncio
async def test_memory_summarization_failure_isolation():
    """Verify that an LLM failure during summarization is safely isolated and does not crash."""
    dispatcher = JobDispatcher(base_retry_delay=0.01)

    async def failing_llm(prompt: str) -> str:
        raise RuntimeError("LLM rate limit reached")

    mem_service = ConversationMemoryService(llm_client=failing_llm)
    state = ConversationState(turn_count=2, conversation_summary="Existing summary")

    task = await mem_service.dispatch_summary_job(
        session_id="session_fail_1",
        state=state,
        turns=[{"role": "user", "content": "Hello"}],
        outcome="in_progress",
        dispatcher=dispatcher,
    )
    res = await task
    assert res.success is True
    assert state.conversation_summary == "Existing summary"
