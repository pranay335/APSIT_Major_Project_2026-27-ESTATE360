"""The quotation PDF template and the HTML email that carries it."""
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.channels import providers
from app.services.channels.schemas import OutboxStatus
from app.services.llm.client import get_llm
from app.services.quotation.pdf import amount_in_words, build_quotation_pdf
from app.services.quotation_agent.email import build_quotation_email

from tests.test_quotation_prepare import _attended_by_hand


@pytest.fixture(autouse=True)
def agent(monkeypatch):
    monkeypatch.setattr(settings, "estate360_agent_name", "Priya Sharma")
    monkeypatch.setattr(settings, "estate360_agent_phone", "+91 98765 43210")
    monkeypatch.setattr(settings, "estate360_agent_email", "priya@vastu.example")


@pytest.mark.parametrize("amount,words", [
    (0, "Zero Rupees Only"),
    (105, "One Hundred Five Rupees Only"),
    (7_791_000, "Seventy Seven Lakh Ninety One Thousand Rupees Only"),
    (12_345_678, "One Crore Twenty Three Lakh Forty Five Thousand Six Hundred Seventy Eight Rupees Only"),
])
def test_amounts_are_written_in_indian_words(amount, words):
    assert amount_in_words(amount) == words


def _pdf(**over):
    args = dict(
        quotation_no="Q-1", version=1, issued_on=datetime(2026, 10, 12), valid_until=datetime(2026, 10, 26), lead_name="Asha Rao",
        project_name="Skyline", project_location="Thane", unit={"tower": "A", "floor": 3, "unit_number": "A-301", "configuration": "2BHK", "carpet_area": 700},
        base_price=7_500_000, discount_pct=0, discount_amount=0, charges={"gst": 375_000}, total=7_875_000,
    )
    args.update(over)
    return build_quotation_pdf(**args)


def test_the_pdf_is_a_single_valid_page_with_the_key_details():
    pdf = _pdf(contact_lines=["Priya Sharma", "+91 98765 43210"], rera_number="P5170001", booking_amount_pct=10, note="Held for 14 days")
    assert pdf.startswith(b"%PDF") and pdf.rstrip().endswith(b"%%EOF")
    assert pdf.count(b"/Type /Page\n") == 1 or pdf.count(b"/Type /Page ") + pdf.count(b"/Type /Page\n") == 1
    assert len(pdf) > 3000


def test_the_pdf_still_builds_with_only_the_original_arguments():
    assert _pdf().startswith(b"%PDF")


def test_the_email_has_the_headlines_a_respond_button_and_the_agent():
    subject, text, html = build_quotation_email(
        lead_name="Asha Rao", quotation_no="Q-1", version=2, valid_until=datetime(2026, 10, 26),
        project={"name": "Skyline", "location": "Thane"}, unit={"tower": "A", "floor": 3, "unit_number": "A-301", "configuration": "2BHK"},
        base_price=7_500_000, discount_pct=2, total=7_791_000, respond_url="https://x.test/p/abc",
    )
    assert "updated quotation" in subject and "Q-1" in subject
    for part in (text, html):
        assert "Rs. 77,91,000" in part and "Tower A" in part and "Unit A-301" in part and "Priya Sharma" in part and "26 Oct 2026" in part
    assert 'href="https://x.test/p/abc"' in html and "Review &amp; respond" in html and 'href="tel:+919876543210"' in html


def test_email_values_are_escaped():
    _, _, html = build_quotation_email(
        lead_name="<b>Asha</b>", quotation_no="Q-1", version=1, valid_until=datetime(2026, 10, 26),
        project={"name": "A & B", "location": "T"}, unit=None, base_price=1, discount_pct=0, total=1, respond_url="https://x.test/?a=1&b=2",
    )
    assert "<b>Asha</b>" not in html and "A &amp; B" in html and "a=1&amp;b=2" in html


class Capture:
    name = "capture"

    def __init__(self):
        self.all = []

    async def send(self, *, to, subject, body, attachments, html=None):
        self.all.append({"to": to, "subject": subject, "body": body, "attachments": attachments, "html": html})
        return providers.ProviderResult(OutboxStatus.SENT, "capture")


@pytest.fixture
async def client(monkeypatch):
    db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = db
    box = Capture()
    monkeypatch.setattr(providers, "get_email_provider", lambda: box)
    app.state.box = box
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_the_lead_gets_an_html_email_with_the_pdf_attached(client):
    lead_id, _ = await _attended_by_hand(client, consent=("call", "whatsapp", "email"), email="asha@example.com")
    app.state.box.all.clear()

    r = await client.post("/api/v1/quotations/prepare", json={"lead_id": lead_id, "discount_pct": 2})

    assert r.status_code == 201 and r.json()["result"] == "delivered"
    [mail] = [m for m in app.state.box.all if m["html"]]
    assert mail["to"] == "asha@example.com" and "quotation" in mail["subject"].lower()
    assert "Review &amp; respond" in mail["html"] and "Priya Sharma" in mail["html"]
    [att] = mail["attachments"]
    assert att.filename == "Quotation.pdf" and att.content_type == "application/pdf" and att.data.startswith(b"%PDF")
    assert "RERA" in mail["html"]  # the disclosure rides along


async def test_a_quotation_made_by_hand_gets_its_pdf_when_it_is_sent(client):
    """The Deal panel's plain form creates a quotation with no PDF; sending it builds one."""
    lead_id, units = await _attended_by_hand(client, consent=("call", "whatsapp", "email"), email="asha@example.com")
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    q = (await client.post("/api/v1/quotations", json={"deal_id": deal["id"], "lead_id": lead_id, "unit_id": units[0], "base_price": 7_500_000})).json()
    assert q["has_pdf"] is False
    app.state.box.all.clear()

    from app.services.quotation_agent.service import deliver

    assert await deliver(app.state.test_db, q["id"]) is True
    [mail] = [m for m in app.state.box.all if m["html"]]
    assert mail["attachments"][0].data.startswith(b"%PDF")
