"""A lead can have call records from two writers — the simulated Qualification
Agent and the voice pipeline. Listing them must work for both (a voice record has
no `nba_action`; it once made the whole lead page fail to load)."""
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_simulated_and_voice_call_records_are_listed_together(client):
    from bson import ObjectId

    db = app.state.test_db
    lead = ObjectId()
    now = datetime.now(timezone.utc)
    await db.call_records.insert_one({
        "lead_id": lead, "direction": "outbound", "nba_action": "qualify", "disclosure_confirmed": True,
        "outcome": "mock_qualification_completed", "mocked": True, "governance_decision": "Allowed",
        "matched_units": [], "started_at": now, "ended_at": now, "created_at": now,
    })
    await db.call_records.insert_one({
        "call_id": "MZ1", "call_sid": "CA1", "stream_sid": "MZ1", "phone": "+919999999999", "lead_id": lead,
        "direction": "inbound", "started_at": now, "ended_at": now, "duration_seconds": 12.5,
        "transcript": [{"role": "assistant", "text": "Hello"}], "qualification_state": {"configuration": "2BHK"},
        "outcome": "completed", "mocked": False, "disclosure_confirmed": True, "governance_decision": "allowed", "created_at": now,
    })
    resp = await client.get(f"/api/v1/agent-runtime/leads/{lead}/call-records")
    assert resp.status_code == 200
    rows = {r["direction"]: r for r in resp.json()}
    assert rows["outbound"]["nba_action"] == "qualify"
    assert rows["inbound"]["nba_action"] is None and rows["inbound"]["duration_seconds"] == 12.5 and rows["inbound"]["transcript"][0]["text"] == "Hello"
