"""Every way a lead becomes Qualified must email them (once per deal), and a mail problem must never
undo or fail the qualification."""
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.agent_runtime.qualified_email import MATCHES_SUBJECT, THANKS_SUBJECT, send_qualified_email
from app.services.agent_runtime.schemas import CallOutcome
from app.services.voice.persistence import VoicePersistenceService
from app.services.voice.state import ConversationState


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


_n = [0]


async def _lead(client, *, email="asha@example.com", email_consent=True) -> str:
    _n[0] += 1
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": f"98720{_n[0]:05d}", "campaign_id": c.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    if email_consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "email", "granted": True})
    return lead_id


async def _add_matching_unit(client) -> str:
    p = await client.post("/api/v1/property-projects", json={"name": "Sky Residency", "location": "Thane", "rera_registration_number": "E777777"})
    return (await client.post("/api/v1/property-units", json={
        "project_id": p.json()["id"], "unit_number": "301", "configuration": "2BHK", "carpet_area": 700, "base_price": 7_500_000,
    })).json()["id"]


async def _mails(db, lead_id):
    return await db.outbox.find({"lead_id": ObjectId(lead_id), "channel": "email"}).sort("created_at", 1).to_list(length=None)


def _qualify(client, lead_id):
    return client.post(f"/api/v1/agent-runtime/leads/{lead_id}/qualify-manually")


# --- manual qualification ---------------------------------------------------------------------------

async def test_manual_qualification_with_matching_inventory_emails_the_properties(client, db):
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    await _add_matching_unit(client)

    r = await _qualify(client, lead_id)

    assert r.json()["email"] == "sent_matches"
    (mail,) = await _mails(db, lead_id)
    assert mail["subject"] == MATCHES_SUBJECT and mail["to"] == "asha@example.com" and mail["status"] == "simulated"
    assert "Sky Residency" in mail["body"] and "Asha Rao" in mail["body"]


async def test_manual_qualification_with_nothing_to_match_still_emails_a_thank_you(client, db):
    lead_id = await _lead(client)

    r = await _qualify(client, lead_id)

    assert r.json()["email"] == "sent_thanks"
    (mail,) = await _mails(db, lead_id)
    assert mail["subject"] == THANKS_SUBJECT and "shortlisting properties" in mail["body"]


async def test_the_properties_email_follows_when_inventory_is_attached_later(client, db):
    lead_id = await _lead(client)
    await _qualify(client, lead_id)  # thank-you: no preferences, no inventory yet
    await _add_matching_unit(client)

    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})

    assert [m["subject"] for m in await _mails(db, lead_id)] == [THANKS_SUBJECT, MATCHES_SUBJECT]


# --- never fails the qualification -------------------------------------------------------------------

async def test_a_lead_with_no_email_address_is_qualified_and_nothing_is_sent(client, db):
    lead_id = await _lead(client, email=None)
    r = await _qualify(client, lead_id)
    assert r.status_code == 200 and r.json()["email"] == "skipped:no_email"
    assert await _mails(db, lead_id) == []


async def test_a_lead_without_email_consent_is_qualified_and_the_block_is_recorded(client, db):
    lead_id = await _lead(client, email_consent=False)

    r = await _qualify(client, lead_id)

    assert r.status_code == 200 and r.json()["stage"] == "Qualified" and r.json()["email"] == "blocked"
    (mail,) = await _mails(db, lead_id)
    assert mail["status"] == "blocked" and "consent" in mail["error"].lower()


# --- once per deal -----------------------------------------------------------------------------------

async def test_the_same_email_is_not_sent_twice_for_one_deal(client, db):
    lead_id = await _lead(client)
    await _qualify(client, lead_id)

    assert await send_qualified_email(db, lead_id) == "skipped:already_sent"
    assert len(await _mails(db, lead_id)) == 1


async def test_a_blocked_attempt_does_not_stop_a_later_retry(client, db):
    lead_id = await _lead(client, email_consent=False)
    await _qualify(client, lead_id)  # blocked
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "email", "granted": True})

    assert await send_qualified_email(db, lead_id) == "sent_thanks"


async def test_nothing_is_sent_for_a_lead_without_a_deal(client, db):
    lead_id = await _lead(client)
    assert await send_qualified_email(db, lead_id) == "skipped:no_deal"
    assert await send_qualified_email(db, str(ObjectId())) == "skipped:no_lead"


# --- phone-call qualification ------------------------------------------------------------------------

async def test_a_call_that_qualifies_the_lead_emails_them_too(client, db):
    lead_id = await _lead(client)
    persistence = VoicePersistenceService(db=db)
    await persistence.start_call(call_id="call-q-1", lead_id=lead_id, phone="+919872000001")
    state = ConversationState(session_id="call-q-1", lead_id=lead_id)
    state.configuration, state.location, state.budget_max, state.timeline = "2BHK", "Thane", 9_500_000.0, "within 3 months"

    await persistence.complete_call(call_id="call-q-1", state=state, outcome=CallOutcome.COMPLETED)

    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"] == "Qualified"
    mails = await _mails(db, lead_id)
    assert len(mails) == 1 and mails[0]["subject"] in (MATCHES_SUBJECT, THANKS_SUBJECT)


async def test_matching_projects_get_their_own_pdfs_and_html_once(client, db, monkeypatch):
    from app.services.channels import providers
    from app.services.channels.schemas import OutboxStatus
    from app.services.property_call.service import _send_brochure

    delivered = []

    class Capture:
        name = "capture"

        async def send(self, **message):
            delivered.append(message)
            return providers.ProviderResult(OutboxStatus.SENT, self.name)

    monkeypatch.setattr(providers, "get_email_provider", lambda: Capture())
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK"})
    for name, rera, count in [("Estate360 Palm Meadows", "DEMO-RERA-003", 2), ("Estate360 Sea Breeze", "DEMO-RERA-004", 1)]:
        project = (await client.post("/api/v1/property-projects", json={"name": name, "location": "Navi Mumbai", "rera_registration_number": rera})).json()
        for i in range(count):
            await client.post("/api/v1/property-units", json={"project_id": project["id"], "unit_number": str(i), "configuration": "2BHK", "carpet_area": 700, "base_price": 7_500_000})
    assert (await _qualify(client, lead_id)).json()["email"] == "sent_matches"
    [mail] = delivered
    assert {a.filename for a in mail["attachments"]} == {"Palm_Meadows_Redesigned_Brochure.pdf", "Sea_Breeze_Redesigned_Brochure.pdf"}
    assert all(a.data.startswith(b"%PDF") for a in mail["attachments"])
    assert "Palm Meadows" in mail["html"] and "Sea Breeze" in mail["html"]
    assert "RERA disclosure:" in mail["html"] and "DEMO-RERA-004" in mail["html"]
    assert "Grandeur" not in mail["html"]
    assert "Select this property" in mail["html"]
    assert "Select this property: " in mail["body"] and "/p/" in mail["body"]
    lead = await db.leads.find_one({"_id": ObjectId(lead_id)})
    assert await _send_brochure(db, lead, datetime.now(timezone.utc))
    assert len(delivered) == 1


async def test_unknown_project_never_gets_an_unrelated_brochure(client, db):
    lead_id = await _lead(client)
    await _add_matching_unit(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK"})
    await _qualify(client, lead_id)
    [mail] = await _mails(db, lead_id)
    assert mail["attachments"] == [] and mail["has_html"]
    assert "not available" in mail["body"]


def test_all_seven_packaged_brochures_are_valid_pdfs():
    from app.services.agent_runtime.property_email import BROCHURES, BROCHURE_DIR

    assert len(BROCHURES) == 7
    for filename in BROCHURES.values():
        assert (BROCHURE_DIR / filename).read_bytes().startswith(b"%PDF")


def test_property_email_escapes_customer_and_property_content():
    from app.services.agent_runtime.property_email import build_matches_email
    from app.services.agent_runtime.schemas import MatchedUnit

    match = MatchedUnit(unit_id=str(ObjectId()), project_name='<img src=x onerror="bad">', project_location="A & B",
                        configuration="2BHK", base_price=100, match_score=1, match_reasons=["<script>bad</script>"])
    _, html = build_matches_email("<script>customer</script>", [match], [], [])
    assert "<script>" not in html and "<img src=x" not in html
    assert "&lt;script&gt;" in html and "A &amp; B" in html


async def test_old_plain_text_email_does_not_suppress_the_brochure_upgrade(client, db):
    lead_id = await _lead(client)
    await _add_matching_unit(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK"})
    await _qualify(client, lead_id)
    await db.outbox.update_many({}, {"$unset": {"related.email_version": "", "related.match_units": ""}})
    assert await send_qualified_email(db, lead_id) == "sent_matches"
    assert await send_qualified_email(db, lead_id) == "skipped:already_sent"


async def test_missing_pdf_does_not_break_qualification(client, db, monkeypatch, tmp_path):
    from app.services.agent_runtime import property_email

    monkeypatch.setattr(property_email, "BROCHURE_DIR", tmp_path)
    lead_id = await _lead(client)
    await _add_matching_unit(client)
    await db.property_projects.update_many({}, {"$set": {"rera_registration_number": "DEMO-RERA-001"}})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK"})
    assert (await _qualify(client, lead_id)).json()["email"] == "sent_matches"
    [mail] = await _mails(db, lead_id)
    assert mail["attachments"] == [] and "not available" in mail["body"]


async def test_property_selection_link_saves_the_buyers_choice(client, db):
    lead_id = await _lead(client)
    unit_id = await _add_matching_unit(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK"})
    await _qualify(client, lead_id)
    link = await db.portal_links.find_one({"lead_id": ObjectId(lead_id), "purpose": "property_select"})
    assert link and link["payload"]["deal_id"]
    token = "unused-token"
    # The raw token is intentionally never stored; exercise the public route through the link creator.
    from app.services.portal.service import create_link
    generated = await create_link(db, lead_id, "property_select", ref_id=unit_id, payload=link["payload"])
    token = generated.token
    form = await client.get(f"/api/v1/portal/{token}")
    assert form.status_code == 200 and form.json()["title"] == "Select this property"
    response = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {}})
    assert response.status_code == 200 and "saved this property" in response.json()["message"]
    deal = await db.deals.find_one({"_id": ObjectId(link["payload"]["deal_id"])})
    assert deal["confirmed_unit_id"] == unit_id
