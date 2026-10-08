"""FR-GOV-004: a buyer message about a project carries that project's RERA disclosure; a project with no
RERA number cannot be messaged about (blocked, and logged by the governance audit entry)."""
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.channels.schemas import MessageChannel
from app.services.channels.service import ChannelBlockedError, send_message
from app.services.governance.rules import check_rera_disclosure

NOW = datetime(2026, 10, 8, 6, 30, tzinfo=timezone.utc)  # 12:00 IST


@pytest.fixture
def db():
    return AsyncMongoMockClient()["estate360_test"]


async def _project(db, name, rera, disclosure=None) -> ObjectId:
    doc = {"name": name, "location": "Thane", "rera_registration_number": rera, "created_at": NOW}
    if disclosure:
        doc["rera_disclosure"] = disclosure
    return (await db.property_projects.insert_one(doc)).inserted_id


async def _unit(db, project_id) -> str:
    return str((await db.property_units.insert_one({"project_id": project_id, "unit_number": "301", "created_at": NOW})).inserted_id)


async def _lead(db, *, unit_ids=()) -> str:
    lead = await db.leads.insert_one({
        "name": "Asha Rao", "phone": "+919876543210", "email": "asha@example.com", "created_at": NOW,
        "consent": {"email": {"granted": True}}, "customer_state": {"stage": "Qualified"},
    })
    if unit_ids:
        await db.deals.insert_one({"lead_id": lead.inserted_id, "stage": "Qualified", "units_of_interest": list(unit_ids), "created_at": NOW})
    return str(lead.inserted_id)


async def _send(db, lead_id, body="Hello Asha, here is your update.", **kwargs):
    return await send_message(db, lead_id, MessageChannel.EMAIL, subject="Update", body=body, now=NOW, **kwargs)


async def test_a_message_about_a_project_ends_with_its_rera_disclosure(db):
    lead_id = await _lead(db, unit_ids=[await _unit(db, await _project(db, "Sky Residency", "P51700012345"))])

    out = await _send(db, lead_id)

    assert out.body.startswith("Hello Asha, here is your update.")
    assert out.body.endswith("RERA disclosure:\n• Sky Residency is registered under RERA, Reg. No. P51700012345.")
    stored = await db.outbox.find_one({"lead_id": ObjectId(lead_id)})
    assert stored["body"] == out.body  # what was stored is what was sent


async def test_every_referenced_project_is_disclosed_once_each(db):
    a = await _unit(db, await _project(db, "Sky Residency", "P111"))
    b = await _unit(db, await _project(db, "Lake View", "P222"))
    lead_id = await _lead(db, unit_ids=[a, b])

    body = (await _send(db, lead_id)).body

    assert body.count("• ") == 2
    assert body.index("Lake View") < body.index("Sky Residency")  # alphabetical


async def test_a_lead_with_no_project_context_gets_the_message_unchanged(db):
    no_deal = await _lead(db)
    empty_deal = await _lead(db, unit_ids=[])
    for lead_id in (no_deal, empty_deal):
        out = await _send(db, lead_id)
        assert out.body == "Hello Asha, here is your update."


async def test_a_project_can_have_its_own_disclosure_wording(db):
    lead_id = await _lead(db, unit_ids=[await _unit(db, await _project(db, "Sky Residency", "P51700012345", disclosure="Sky Residency: RERA-registered, plan approved by the authority."))])

    body = (await _send(db, lead_id)).body

    assert "Sky Residency: RERA-registered, plan approved by the authority. (RERA Reg. No. P51700012345)" in body


async def test_custom_wording_that_already_has_the_number_is_not_given_it_twice(db):
    lead_id = await _lead(db, unit_ids=[await _unit(db, await _project(db, "Sky", "P777", disclosure="Registered under RERA P777."))])
    assert (await _send(db, lead_id)).body.endswith("• Registered under RERA P777.")


async def test_a_body_that_already_carries_the_disclosure_is_not_given_a_second_one(db):
    lead_id = await _lead(db, unit_ids=[await _unit(db, await _project(db, "Sky Residency", "P1"))])
    first = (await _send(db, lead_id)).body
    again = (await _send(db, lead_id, body=first)).body
    assert again == first and again.count("RERA disclosure:") == 1


async def test_a_project_with_no_rera_number_blocks_the_message_and_is_logged(db):
    lead_id = await _lead(db, unit_ids=[await _unit(db, await _project(db, "Unregistered Heights", "  "))])

    with pytest.raises(ChannelBlockedError) as err:
        await _send(db, lead_id)

    assert "rera_disclosure" in str(err.value) and "Unregistered Heights" in str(err.value)
    (record,) = await db.outbox.find({"lead_id": ObjectId(lead_id)}).to_list(length=None)
    assert record["status"] == "blocked" and record["sent_at"] is None
    entry = await db.governance_audit_log.find_one({"subject_lead_id": lead_id})
    assert entry["decision"] == "Blocked"
    assert any(r["rule"] == "rera_disclosure" and r["result"] is False for r in entry["rules_checked"])


async def test_naming_the_project_explicitly_overrides_the_deal(db):
    good = await _project(db, "Sky Residency", "P1")
    bad = await _unit(db, await _project(db, "Unregistered Heights", ""))
    lead_id = await _lead(db, unit_ids=[bad])

    out = await _send(db, lead_id, project_ids=[str(good)])

    assert "Sky Residency is registered under RERA, Reg. No. P1." in out.body and "Unregistered" not in out.body


async def test_a_message_about_no_project_is_not_held_up_by_an_unregistered_one_elsewhere(db):
    await _project(db, "Unregistered Heights", "")  # exists, but nothing links this lead to it
    lead_id = await _lead(db)
    assert (await _send(db, lead_id)).status.value == "simulated"


def test_the_governance_rule_itself():
    assert check_rera_disclosure([]).result is True
    failed = check_rera_disclosure(["A", "B"])
    assert failed.result is False and failed.rule == "rera_disclosure" and "A, B" in failed.reason


async def test_a_project_stores_and_returns_its_custom_disclosure_text():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.post("/api/v1/property-projects", json={
                "name": "Sky", "location": "Thane", "rera_registration_number": "P1", "rera_disclosure": "  Custom text.  ",
            })
            assert r.status_code == 201 and r.json()["rera_disclosure"] == "Custom text."
            plain = await client.post("/api/v1/property-projects", json={"name": "B", "location": "Thane", "rera_registration_number": "P2"})
            assert plain.json()["rera_disclosure"] is None
    finally:
        app.dependency_overrides.clear()
