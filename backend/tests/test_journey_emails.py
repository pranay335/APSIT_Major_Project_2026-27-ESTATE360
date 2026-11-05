"""The buying-journey emails share one look and a progress tracker, and choosing a home sends a
written confirmation (step 2). Pure checks on the template and the selection email."""
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.services.agent_runtime.selection_email import SELECTED_SUBJECT, build_selection_email, send_selection_email
from app.services.channels import providers
from app.services.channels.schemas import OutboxStatus
from app.services.channels.email_theme import STEPS, render_email, tracker, tracker_text

PROJECT = {"name": "Sky <Gardens>", "location": "Thane West"}
UNIT = {"unit_number": "A-1204", "configuration": "2BHK", "carpet_area": 745.5, "base_price": 7_500_000}


def test_the_tracker_marks_finished_and_current_steps():
    html = tracker(3)
    assert html.count("&#10003;") == 2  # Properties and Your choice are done
    assert all(label in html for label in STEPS)
    assert tracker_text(2) == "Properties > [Your choice] > Negotiable > Site visit > Final quotation"


def test_every_step_renders_a_full_document_with_the_rera_marker():
    for step in (1, 2, 3, 4, 5):
        html = render_email(step=step, subject="S", kicker="K", heading="H", body_html="<p>x</p>")
        assert html.startswith("<!doctype html>") and "<!--rera-->" in html and "Site visit" in html


def test_the_selection_email_records_the_home_and_says_whats_next():
    text, html = build_selection_email("Asha Rao", PROJECT, UNIT)
    for part in (text, html.replace("&lt;", "<").replace("&gt;", ">")):
        assert "Sky <Gardens>" in part and "A-1204" in part and "Rs. 75,00,000" in part
    assert "745.5 sq ft" in text and "quotation" in text.lower() and "site visit" in text.lower()
    assert "Sky <Gardens>" not in html  # escaped in the markup


async def test_choosing_a_home_emails_the_lead_once(monkeypatch):
    sent = []

    class Capture:
        name = "capture"

        async def send(self, **message):
            sent.append(message)
            return providers.ProviderResult(OutboxStatus.SENT, self.name)

    monkeypatch.setattr(providers, "get_email_provider", lambda: Capture())
    monkeypatch.setattr(settings, "estate360_force_email_channel", False, raising=False)
    db = AsyncMongoMockClient()["journey"]
    project = await db.property_projects.insert_one({**PROJECT, "rera_registration_number": "DEMO-RERA-001"})
    unit = await db.property_units.insert_one({**UNIT, "project_id": project.inserted_id})
    lead = await db.leads.insert_one({
        "name": "Asha Rao", "email": "asha@example.com", "phone": "+919800000001",
        "consent": {c: {"granted": True} for c in ("email", "whatsapp", "call")}, "customer_state": {"stage": "Qualified"},
    })
    deal_id = str(ObjectId())

    first = await send_selection_email(db, str(lead.inserted_id), deal_id, str(unit.inserted_id))
    again = await send_selection_email(db, str(lead.inserted_id), deal_id, str(unit.inserted_id))

    assert first == "sent" and again == "skipped:already_sent"
    assert len(sent) == 1 and sent[0]["subject"] == SELECTED_SUBJECT and sent[0]["html"].startswith("<!doctype html>")
    assert "RERA" in sent[0]["html"]  # the disclosure rides along (FR-GOV-004)
