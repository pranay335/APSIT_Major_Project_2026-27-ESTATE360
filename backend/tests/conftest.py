"""Shared fixtures.

The Qualification Agent stamps each call with the wall clock, and the
governance engine blocks calls outside 09:00-21:00 IST. Without pinning the
clock, any API-level test that drives the agent fails whenever the suite is
run in the evening. Tests that pass an explicit `now=` are unaffected.
"""
from datetime import datetime, timezone

import pytest

from app.core.config import settings

from app.services.agent_runtime import service as agent_service
from app.services.conversation import service as conversation_service
from app.services.orchestrator import service as orchestrator_service


class _NoonISTDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        # 06:30 UTC == 12:00 IST — comfortably inside the calling window.
        return cls(2026, 6, 15, 6, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _pin_agent_clock(monkeypatch):
    # Most tests set consent explicitly; the demo default has its own tests.
    monkeypatch.setattr(settings, "estate360_demo_consent_default", False)
    monkeypatch.setattr(agent_service, "datetime", _NoonISTDatetime)
    monkeypatch.setattr(conversation_service, "datetime", _NoonISTDatetime)
    monkeypatch.setattr(orchestrator_service, "datetime", _NoonISTDatetime)


@pytest.fixture(autouse=True)
def _no_real_side_effects(monkeypatch):
    """A developer's .env holds real Twilio/SMTP credentials and a public URL. Tests must never
    dial a phone or send an email because of them, and must not depend on them. Tests that need
    one of these settings set it themselves."""
    for name in (
        "estate360_public_url", "estate360_smtp_host",
        "estate360_telephony_account_sid", "estate360_telephony_auth_token", "estate360_twilio_from_number",
    ):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "estate360_force_email_channel", False)
    monkeypatch.setattr(settings, "estate360_voice_warmup", False)  # no start-up LLM request from a test
    monkeypatch.setattr(settings, "estate360_property_call_delay_seconds", 0)  # a call-end follow-up must not sleep in a test
    monkeypatch.setattr(settings, "estate360_quotation_auto_send_after_call", False)  # a developer's .env turns these on; tests opt in
    monkeypatch.setattr(settings, "estate360_visit_after_quotation_seconds", 0)
    monkeypatch.setattr(settings, "estate360_final_quotation_auto_send", False)
    # Calling hours are a TRAI rule; tests assume the standard window, not a testing override.
    monkeypatch.setattr(settings, "estate360_governance_calling_hour_start", 9)
    monkeypatch.setattr(settings, "estate360_governance_calling_hour_end", 21)


@pytest.fixture(autouse=True)
def _no_vector_db_sync(monkeypatch):
    """Creating a project or unit mirrors it into Qdrant (embedding the text with fastembed first). That is
    seconds of model loading and a network call per record, and no test here is about the vector store."""
    from app.services.knowledge import service as knowledge_service

    monkeypatch.setattr(knowledge_service, "upsert_knowledge_points", lambda points: len(points))


@pytest.fixture(autouse=True)
def mock_agent_runtime_now_for_nighttime(monkeypatch):
    """Ensure API smoke tests that trigger run_qualification_agent don't fail when run outside TRAI calling hours (09:00-21:00 IST)."""
    # 14:00 UTC is 19:30 IST, safely within 09:00-21:00 IST
    safe_time = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)
    
    # We patch run_qualification_agent's default now only if now is None
    from app.api.v1 import agent_runtime as ar_api
    orig_run = ar_api.run_qualification_agent
    
    async def wrapped_run(db, lead_id, *, now=None):
        return await orig_run(db, lead_id, now=now or safe_time)
        
    monkeypatch.setattr(ar_api, "run_qualification_agent", wrapped_run)
