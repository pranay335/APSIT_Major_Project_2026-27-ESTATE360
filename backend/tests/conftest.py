import os
from datetime import datetime, timezone
from unittest.mock import patch
import pytest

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
