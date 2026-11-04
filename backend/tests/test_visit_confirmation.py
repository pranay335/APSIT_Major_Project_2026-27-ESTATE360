"""The email a lead gets when their site visit is fixed: date, time, venue with a map link, and who to
ask for — as HTML with a plain-text twin and a calendar invite. Sent for every booking."""
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.channels import providers
from app.services.channels.schemas import OutboxStatus
from app.services.llm.client import get_llm
from app.services.visit_agent.confirmation import build_email, build_ics, map_link

from tests.test_visit_agent import _qualified

PROJECT = {"name": "Sky Gardens", "location": "Thane West", "map_url": None}
WHEN = datetime(2026, 10, 12, 5, 30, tzinfo=timezone.utc)  # 11:00 AM IST


@pytest.fixture(autouse=True)
def agent(monkeypatch):
    monkeypatch.setattr(settings, "estate360_agent_name", "Priya Sharma")
    monkeypatch.setattr(settings, "estate360_agent_phone", "+91 98765 43210")
    monkeypatch.setattr(settings, "estate360_agent_email", "priya@vastu.example")
    monkeypatch.setattr(settings, "estate360_company_name", "Vastu Realty")


# ---------------------------------------------------------------- pure

def test_the_email_carries_date_time_venue_map_and_the_agent():
    subject, text, html = build_email(lead_name="Asha Rao", when=WHEN, project=PROJECT, rescheduled=False)

    assert "confirmed" in subject and "Monday, 12 October 2026" in subject and "11:00 AM IST" in subject
    for part in (text, html):
        assert "Monday, 12 October 2026" in part and "11:00 AM IST" in part
        assert "Sky Gardens, Thane West" in part
        assert "Priya Sharma" in part and "+91 98765 43210" in part
        assert "google.com/maps/search/?api=1&" in part.replace("&amp;", "&")
    assert html.startswith("<!doctype html>") and 'href="tel:+919876543210"' in html and "View on map" in html


def test_a_reschedule_says_so():
    subject, text, html = build_email(lead_name="Asha", when=WHEN, project=PROJECT, rescheduled=True)
    assert "rescheduled" in subject and "rescheduled" in text and "rescheduled" in html


def test_a_projects_own_map_link_wins_but_only_if_it_is_a_web_link():
    assert map_link({**PROJECT, "map_url": "https://maps.app.goo.gl/abc"}) == "https://maps.app.goo.gl/abc"
    assert "google.com/maps/search" in map_link({**PROJECT, "map_url": "javascript:alert(1)"})
    assert map_link(None) is None


def test_values_are_escaped_and_missing_contact_details_are_left_out(monkeypatch):
    monkeypatch.setattr(settings, "estate360_agent_phone", "")
    monkeypatch.setattr(settings, "estate360_agent_email", "")
    _, text, html = build_email(lead_name="<b>Asha</b>", when=WHEN, project={"name": "A & B <Towers>", "location": "Thane"}, rescheduled=False)
    assert "<b>Asha</b>" not in html and "A &amp; B &lt;Towers&gt;" in html
    assert "Phone" not in text and "tel:" not in html


def test_the_calendar_invite_is_a_real_ics_file():
    ics = build_ics(visit_id="v1", when=WHEN, project=PROJECT, summary_company="Vastu Realty")
    body = ics.data.decode()
    assert ics.content_type == "text/calendar" and "DTSTART:20261012T053000Z" in body and "DTEND:20261012T063000Z" in body
    assert body.startswith("BEGIN:VCALENDAR") and "Sky Gardens" in body


# ---------------------------------------------------------------- end to end

class CapturingEmail:
    name = "capture"

    def __init__(self):
        self.all = []  # every email, including the plain "you're qualified" one

    @property
    def sent(self):
        return [m for m in self.all if m["html"]]  # the visit confirmations are the HTML ones

    async def send(self, *, to, subject, body, attachments, html=None):
        self.all.append({"to": to, "subject": subject, "body": body, "attachments": attachments, "html": html})
        from app.services.channels.providers import ProviderResult

        return ProviderResult(OutboxStatus.SENT, "capture")


@pytest.fixture
async def client(monkeypatch):
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    mailbox = CapturingEmail()
    monkeypatch.setattr(providers, "get_email_provider", lambda: mailbox)
    app.state.mailbox = mailbox
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


def _visit_mails():
    """Site-visit emails only: the property email with brochures may be sent to the lead first."""
    return [m for m in app.state.mailbox.sent if "visit" in m["subject"].lower()]


async def _book(client, lead_id, when="2030-01-15T05:30:00+00:00"):
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    r = await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "scheduled_at": when})
    assert r.status_code == 201, r.text
    return r.json()


async def test_booking_a_visit_emails_the_lead_a_proper_html_confirmation(client):
    lead_id, units = await _qualified(client, email="asha@example.com", consent=("call", "whatsapp", "email"))
    await _book(client, lead_id)

    [mail] = _visit_mails()
    assert mail["to"] == "asha@example.com" and "confirmed" in mail["subject"]
    assert "Tuesday, 15 January 2030" in mail["html"] and "11:00 AM IST" in mail["html"]
    assert "Priya Sharma" in mail["html"] and "+91 98765 43210" in mail["html"] and "View on map" in mail["html"]
    assert "RERA" in mail["html"] and "RERA disclosure" in mail["body"]  # the disclosure rides along in both
    assert [a.filename for a in mail["attachments"]] == ["site-visit.ics"]
    outbox = (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()
    assert any(m["channel"] == "email" and m["status"] == "sent" and "site visit" in (m["subject"] or "").lower() for m in outbox)


async def test_a_lead_with_no_email_gets_a_short_whatsapp_message_instead(client):
    lead_id, _ = await _qualified(client)  # no email address
    await _book(client, lead_id)

    assert app.state.mailbox.sent == []
    outbox = (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()
    wa = [m for m in outbox if m["channel"] == "whatsapp" and "Priya Sharma" in m["body"]]
    assert len(wa) == 1 and "Tuesday, 15 January 2030" in wa[0]["body"] and "google.com/maps" in wa[0]["body"]


async def test_moving_a_visit_sends_a_rescheduled_email(client):
    lead_id, _ = await _qualified(client, email="asha@example.com", consent=("call", "whatsapp", "email"))
    visit = await _book(client, lead_id)
    app.state.mailbox.all.clear()

    r = await client.post(f"/api/v1/site-visits/{visit['id']}/reschedule", json={"scheduled_at": "2030-01-16T06:30:00+00:00"})

    assert r.status_code == 200
    [mail] = _visit_mails()
    assert "rescheduled" in mail["subject"] and "Wednesday, 16 January 2030" in mail["html"]


async def test_a_project_map_link_set_by_a_person_is_the_one_emailed(client):
    lead_id, _ = await _qualified(client, email="asha@example.com", consent=("call", "whatsapp", "email"))
    projects = (await client.get("/api/v1/property-projects")).json()
    r = await client.patch(f"/api/v1/property-projects/{projects[0]['id']}", json={"map_url": "https://maps.app.goo.gl/sky"})
    assert r.status_code == 200 and r.json()["map_url"] == "https://maps.app.goo.gl/sky"
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    units = (await client.get("/api/v1/property-units")).json()
    await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "unit_id": units[0]["id"], "scheduled_at": "2030-01-15T05:30:00+00:00"})

    assert 'href="https://maps.app.goo.gl/sky"' in _visit_mails()[0]["html"]


async def test_a_failure_to_send_never_breaks_the_helper(client, monkeypatch):
    lead_id, _ = await _qualified(client, email="asha@example.com", consent=("call", "whatsapp", "email"))
    visit = await _book(client, lead_id)

    async def boom(*a, **k):
        raise RuntimeError("smtp exploded")

    from app.services.visit_agent import confirmation

    monkeypatch.setattr(confirmation, "send_message", boom)
    assert await confirmation.send_visit_confirmation(app.state.test_db, visit["id"]) == "not_sent"
    assert await confirmation.send_visit_confirmation(app.state.test_db, "64b64b64b64b64b64b64b64b") == "not_sent"
