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