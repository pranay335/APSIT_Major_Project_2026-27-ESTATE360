"""Phase C — quotation automation: draft → a person confirms → forwarded to the
lead → the lead approves / asks for changes / declines → revisions, chasing and
escalations. Real routes, no network."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.llm.client import get_llm
from app.services.quotation.pdf import build_quotation_pdf, inr, rs
from app.services.quotation_agent.service import charges_for
from app.services.scheduler import service as scheduler
from app.services.visit_agent.service import record_lead_feedback

UTC = timezone.utc


# ------------------------------------------------------------------ pure

def test_indian_digit_grouping():
    assert [inr(x) for x in (0, 999, 1000, 100000, 7500000, 123456789)] == ["0", "999", "1,000", "1,00,000", "75,00,000", "12,34,56,789"]
    assert rs(7791000) == "Rs. 77,91,000"


def test_charges_are_computed_from_settings_on_the_discounted_price(monkeypatch):
    monkeypatch.setattr(settings, "estate360_quotation_gst_pct", 5.0)
    monkeypatch.setattr(settings, "estate360_quotation_registration_pct", 1.0)
    c = charges_for(1_000_000, 10)  # taxable = 900,000
    assert c.gst == 45_000 and c.registration == 9_000 and c.parking == 0 and c.amenity == 0


def test_the_pdf_is_a_real_pdf():
    pdf = build_quotation_pdf(
        quotation_no="Q-1", version=2, issued_on=datetime(2026, 10, 12), valid_until=datetime(2026, 10, 26), lead_name="Asha Rao",
        project_name="Sky Gardens", project_location="Thane",
        unit={"tower": "A", "floor": 3, "unit_number": "301", "configuration": "2BHK", "carpet_area": 700, "facing": None},
        base_price=7_500_000, discount_pct=2, discount_amount=150_000, charges={"gst": 367_500, "registration": 73_500}, total=7_791_000,
    )
    assert pdf.startswith(b"%PDF") and pdf.rstrip().endswith(b"%%EOF") and len(pdf) > 1500


# ------------------------------------------------------------------ setup

@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    app.dependency_overrides[get_llm] = lambda: None
    app.state.test_db = test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def db(client):
    return app.state.test_db


_n = [0]


async def _completed_lead(client, db, *, units=1, base_price=7_500_000, consent=("call", "whatsapp"), email=None,
                          head="loved", rating=5, intent="yes", head_unit=0, lead_unit=0):
    """A lead whose site visit has been evaluated. Returns (lead_id, unit_ids, visit_id)."""
    _n[0] += 1
    p = await client.post("/api/v1/property-projects", json={"name": "Sky Gardens", "location": "Thane", "rera_registration_number": f"R{_n[0]}"})
    unit_ids = []
    for i in range(units):
        u = await client.post("/api/v1/property-units", json={
            "project_id": p.json()["id"], "tower": "A", "floor": 3 + i, "unit_number": f"30{i + 1}",
            "configuration": "2BHK", "carpet_area": 700, "base_price": base_price + i * 100_000,
        })
        unit_ids.append(u.json()["id"])
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": f"98760{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    for _ in range(3):
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]

    when = (datetime.now(UTC) + timedelta(days=1)).replace(hour=5, minute=30, second=0, microsecond=0)  # 11:00 IST
    visit = (await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "scheduled_at": when.isoformat()})).json()
    review = {"outcome": head, "notes": "ok"}
    if head_unit is not None:
        review["liked_unit_id"] = unit_ids[head_unit]
    assert (await client.post(f"/api/v1/site-visits/{visit['id']}/site-head-review", json=review)).status_code == 201
    await record_lead_feedback(
        db, None, visit["id"], rating=rating, liked_unit_id=unit_ids[lead_unit] if lead_unit is not None else None, intent=intent, comments=None
    )
    return lead_id, unit_ids, visit["id"]


async def _tick(db, now=None):
    return await scheduler.run_tick(db, None, source="manual", ignore_switch=True, now=now)


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def _quotes(client, lead_id):
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    return (await client.get("/api/v1/quotations", params={"deal_id": deal["id"]})).json()  # newest first


async def _inbox(client, type_=None):
    items = (await client.get("/api/v1/inbox")).json()
    return [i for i in items if type_ is None or i["type"] == type_]


async def _outbox(client, lead_id):
    return (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()


async def _confirm(client, lead_id):
    item = (await _inbox(client, "quotation_confirm"))[0]
    return await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "confirm"})


def _token(outbox):
    for m in outbox:  # newest first
        found = re.search(r"/p/([\w-]+)", m["body"])
        if found:
            return found.group(1)
    raise AssertionError("no portal link sent")


async def _delivered(client, db):
    """Complete a visit → draft → confirm; returns (lead_id, units, quotation, token)."""
    lead_id, units, visit_id = await _completed_lead(client, db)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    q = (await _quotes(client, lead_id))[0]
    return lead_id, units, q, _token(await _outbox(client, lead_id))


# ------------------------------------------------------------------ drafting

async def test_a_positive_visit_is_turned_into_a_held_draft_with_a_pdf(client, db):
    lead_id, units, _ = await _completed_lead(client, db)
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    summary = await _tick(db)
    assert summary.actions == {"quotation_drafted": 1}

    q = (await _quotes(client, lead_id))[0]
    assert q["status"] == "Draft" and q["awaiting_confirmation"] and q["agent_generated"] and q["has_pdf"] and q["discount_pct"] == 0
    assert q["unit_id"] == units[0] and q["base_price"] == 7_500_000
    assert q["charges"]["gst"] == 375_000 and q["charges"]["registration"] == 75_000 and q["total_amount"] == 7_950_000
    assert await _stage(client, lead_id) == "SiteVisitCompleted"          # nothing moves until a person confirms
    assert await _outbox(client, lead_id) == [] or all("quotation" not in m["body"].lower() for m in await _outbox(client, lead_id))
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    assert deal["deal_value"] == 7_950_000

    pdf = await client.get(f"/api/v1/quotations/{q['id']}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")

    item = (await _inbox(client, "quotation_confirm"))[0]
    assert item["ref_type"] == "quotation" and item["ref_id"] == q["id"] and {o["key"] for o in item["options"]} == {"confirm", "cancel"}
    assert (await _tick(db)).actions == {}  # not drafted twice


async def test_only_a_positive_visit_is_drafted_automatically(client, db):
    lead_id, _, _ = await _completed_lead(client, db, head="neutral", rating=4, intent="yes")  # → positive
    other, _, _ = await _completed_lead(client, db, head="didnt_go_well", rating=1, intent="no")  # → negative → Nurturing
    assert await _stage(client, other) == "Nurturing"
    await _tick(db)
    assert len(await _quotes(client, lead_id)) == 1 and len(await _quotes(client, other)) == 0


async def test_a_lead_with_no_deliverable_channel_is_not_drafted(client, db):
    lead_id, _, _ = await _completed_lead(client, db, consent=("call",))
    assert (await _tick(db)).actions == {}
    assert await _quotes(client, lead_id) == []


async def test_cancelling_a_draft_pauses_the_agent_for_that_deal(client, db):
    lead_id, _, _ = await _completed_lead(client, db)
    await _tick(db)
    item = (await _inbox(client, "quotation_confirm"))[0]
    out = await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "cancel"})
    assert out.status_code == 200 and "Cancelled" in out.json()["resolution"]
    q = (await _quotes(client, lead_id))[0]
    assert q["status"] == "Expired" and not q["awaiting_confirmation"]
    assert (await _tick(db)).actions == {}  # does not draft again


# ------------------------------------------------------------------ confirming and forwarding

async def test_confirming_sends_it_and_forwards_it_on_whatsapp_and_email(client, db):
    lead_id, units, _ = await _completed_lead(client, db, consent=("call", "whatsapp", "email"), email="asha@example.com")
    await _tick(db)
    resp = await _confirm(client, lead_id)
    assert resp.status_code == 200 and "Sent to the lead" in resp.json()["resolution"]

    q = (await _quotes(client, lead_id))[0]
    assert q["status"] == "Sent" and q["delivered_at"] and not q["awaiting_confirmation"]
    assert await _stage(client, lead_id) == "QuotationSent"
    msgs = [m for m in await _outbox(client, lead_id) if "quotation" in m["body"].lower()]
    assert {m["channel"] for m in msgs} == {"whatsapp", "email"}
    email = next(m for m in msgs if m["channel"] == "email")
    assert email["attachments"] and email["attachments"][0]["filename"] == "Quotation.pdf" and email["attachments"][0]["size"] > 1000
    assert "Rs. 79,50,000" in email["body"] and "/p/" in email["body"]


async def test_the_confirm_endpoint_does_the_same_and_cannot_be_repeated(client, db):
    lead_id, _, _ = await _completed_lead(client, db)
    await _tick(db)
    q = (await _quotes(client, lead_id))[0]
    assert (await client.post(f"/api/v1/quotations/{q['id']}/confirm", json={})).status_code == 200
    assert (await _quotes(client, lead_id))[0]["status"] == "Sent"
    assert (await client.post(f"/api/v1/quotations/{q['id']}/confirm", json={})).status_code == 409
    assert (await _inbox(client, "quotation_confirm")) == []  # the inbox item was resolved too


async def test_a_lead_with_no_channel_at_send_time_raises_an_undeliverable_item(client, db):
    lead_id, _, _ = await _completed_lead(client, db)
    await _tick(db)
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "whatsapp", "granted": False})
    await _confirm(client, lead_id)
    assert (await _quotes(client, lead_id))[0]["status"] == "Sent"
    assert (await _quotes(client, lead_id))[0]["delivered_at"] is None
    assert len(await _inbox(client, "quotation_undeliverable")) == 1


async def test_a_deal_over_one_crore_waits_for_a_manager_before_the_lead_is_contacted(client, db):
    lead_id, _, _ = await _completed_lead(client, db, base_price=12_000_000)
    await _tick(db)
    await _confirm(client, lead_id)
    q = (await _quotes(client, lead_id))[0]
    assert q["status"] == "Draft" and q["delivered_at"] is None  # not "Sent" until the manager approves
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    assert all("quotation" not in m["body"].lower() for m in await _outbox(client, lead_id))
    held = (await _inbox(client, "quotation_high_value"))[0]

    await client.post(f"/api/v1/inbox/{held['id']}/resolve", json={"decision": "approve"})
    assert await _stage(client, lead_id) == "QuotationSent"
    q = (await _quotes(client, lead_id))[0]
    assert q["delivered_at"] and q["status"] == "Sent" and q["sent_at"]


async def test_holding_a_high_value_deal_sends_nothing(client, db):
    lead_id, _, _ = await _completed_lead(client, db, base_price=12_000_000)
    await _tick(db)
    await _confirm(client, lead_id)
    held = (await _inbox(client, "quotation_high_value"))[0]
    await client.post(f"/api/v1/inbox/{held['id']}/resolve", json={"decision": "hold"})
    assert await _stage(client, lead_id) == "SiteVisitCompleted" and (await _quotes(client, lead_id))[0]["delivered_at"] is None


# ------------------------------------------------------------------ which flat

async def test_when_the_site_head_and_lead_disagree_the_lead_is_asked_which_flat(client, db):
    lead_id, units, _ = await _completed_lead(client, db, units=2, head_unit=0, lead_unit=1)
    assert (await _tick(db)).actions == {"quotation_unit_requested": 1}
    assert await _quotes(client, lead_id) == []
    token = _token(await _outbox(client, lead_id))
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    assert len(form["fields"][0]["options"]) == 3 and form["fields"][0]["options"][-1]["label"] == "None of these"

    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"unit": units[0]}})
    assert resp.status_code == 200
    assert (await _tick(db)).actions == {"quotation_drafted": 1}
    assert (await _quotes(client, lead_id))[0]["unit_id"] == units[0]


async def test_none_of_these_flats_goes_to_a_person(client, db):
    lead_id, units, _ = await _completed_lead(client, db, units=2, head_unit=0, lead_unit=1)
    await _tick(db)
    token = _token(await _outbox(client, lead_id))
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"unit": "__none__"}})
    item = (await _inbox(client, "quotation_needs_human"))[0]
    assert "different home" in item["title"]
    assert (await _tick(db)).actions == {}


async def test_an_unanswered_flat_question_is_resent_then_escalated(client, db):
    lead_id, units, _ = await _completed_lead(client, db, units=2, head_unit=0, lead_unit=1)
    start = datetime.now(UTC)
    await _tick(db, now=start)
    assert (await _tick(db, now=start + timedelta(days=3))).actions == {"quotation_unit_requested": 1}
    assert (await _tick(db, now=start + timedelta(days=6))).actions == {"quotation_unit_requested": 1}
    assert (await _tick(db, now=start + timedelta(days=9))).actions == {"quotation_escalated": 1}


# ------------------------------------------------------------------ the lead responds

async def test_the_quotation_page_shows_the_numbers_and_offers_the_pdf(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    assert form["title"] == "Your quotation" and form["file_label"]
    labels = {d["label"]: d["value"] for d in form["details"]}
    assert labels["Total"] == "Rs. 79,50,000" and labels["Base price"] == "Rs. 75,00,000"
    file = await client.get(f"/api/v1/portal/{token}/file")
    assert file.status_code == 200 and file.headers["content-type"] == "application/pdf" and file.content.startswith(b"%PDF")
    assert (await client.get("/api/v1/portal/nope/file")).status_code == 404


async def test_approving_moves_the_lead_to_quotation_approved(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "approve"}})
    assert resp.status_code == 200 and "booking details" in resp.json()["message"]
    assert (await _quotes(client, lead_id))[0]["status"] == "Accepted"
    assert await _stage(client, lead_id) == "QuotationApproved"
    again = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price"}})
    assert again.status_code == 409  # already approved


async def test_declining_moves_the_lead_to_nurturing(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "decline"}})
    assert (await _quotes(client, lead_id))[0]["status"] == "Expired" and await _stage(client, lead_id) == "Nurturing"


async def test_a_change_needs_to_say_what_to_change(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change"}})
    assert resp.status_code == 409 and "what you'd like changed" in resp.json()["detail"]["error"]["message"]
    assert (await _quotes(client, lead_id))[0]["buyer_response"] is None  # nothing was recorded


# ------------------------------------------------------------------ revisions

async def test_a_price_change_becomes_a_new_draft_that_a_person_confirms(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price"}})
    assert resp.status_code == 200 and "updated quotation" in resp.json()["message"]

    quotes = await _quotes(client, lead_id)
    revised = quotes[0]
    assert revised["version"] == 2 and revised["status"] == "Draft" and revised["awaiting_confirmation"] and revised["discount_pct"] == 1.0
    assert "better price" in revised["change_note"]
    assert quotes[1]["status"] == "Sent"  # the original stays until the revision goes out
    item = (await _inbox(client, "quotation_confirm"))[0]
    assert "v2" in item["title"]

    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "confirm"})
    quotes = await _quotes(client, lead_id)
    assert quotes[0]["status"] == "Sent" and quotes[0]["delivered_at"] and quotes[1]["status"] == "Expired"
    update = (await _outbox(client, lead_id))[0]
    assert "updated quotation" in update["body"] and "1% discount" in update["body"]
    assert (await client.get(f"/api/v1/portal/{token}")).status_code == 410  # the old link no longer applies


async def test_a_small_requested_discount_is_honoured_up_to_the_limit(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price", "desired_discount": 3}})
    assert (await _quotes(client, lead_id))[0]["discount_pct"] == 3.0


async def test_a_discount_beyond_the_limit_goes_to_a_person_who_decides(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price", "desired_discount": 12}})
    assert len(await _quotes(client, lead_id)) == 1  # no draft yet
    item = (await _inbox(client, "quotation_discount_request"))[0]
    assert {o["key"] for o in item["options"]} == {"offer_max", "offer_requested", "decline"} and "12%" in item["reason"]

    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "offer_requested"})
    revised = (await _quotes(client, lead_id))[0]
    assert revised["discount_pct"] == 12.0 and revised["human_approval_required"] is True and revised["awaiting_confirmation"]
    confirm = (await _inbox(client, "quotation_confirm"))[0]
    assert "Approve discount" in confirm["options"][0]["label"]
    await client.post(f"/api/v1/inbox/{confirm['id']}/resolve", json={"decision": "confirm"})
    sent = (await _quotes(client, lead_id))[0]
    assert sent["status"] == "Sent" and sent["approved"] is True and sent["delivered_at"]


async def test_offering_only_the_maximum_discount(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price", "desired_discount": 12}})
    item = (await _inbox(client, "quotation_discount_request"))[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "offer_max"})
    revised = (await _quotes(client, lead_id))[0]
    assert revised["discount_pct"] == 5.0 and revised["human_approval_required"] is False


async def test_declining_the_discount_request_keeps_the_current_quotation(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price", "desired_discount": 12}})
    item = (await _inbox(client, "quotation_discount_request"))[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "decline"})
    assert len(await _quotes(client, lead_id)) == 1


async def test_a_different_flat_is_drafted_for_that_flat(client, db):
    lead_id, units, _ = await _completed_lead(client, db, units=2, head_unit=0, lead_unit=0)
    await _tick(db)
    await _confirm(client, lead_id)
    token = _token(await _outbox(client, lead_id))
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    unit_field = next(f for f in form["fields"] if f["name"] == "unit")
    assert len(unit_field["options"]) == 1 and unit_field["options"][0]["value"] == units[1]

    bad = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "flat"}})
    assert bad.status_code == 409  # must say which flat
    ok = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "flat", "unit": units[1]}})
    assert ok.status_code == 200
    revised = (await _quotes(client, lead_id))[0]
    assert revised["unit_id"] == units[1] and revised["version"] == 2


async def test_any_other_request_goes_to_a_person(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "other", "comments": "Can we move the possession date?"}})
    item = (await _inbox(client, "quotation_needs_human"))[0]
    assert "possession date" in item["reason"]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "handle"})
    assert (await db.deals.find_one({}))["quotation_paused"] is True


async def test_after_three_revisions_the_next_request_goes_to_a_person(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    for i in range(3):
        await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price"}})
        await client.post(f"/api/v1/inbox/{(await _inbox(client, 'quotation_confirm'))[0]['id']}/resolve", json={"decision": "confirm"})
        token = _token(await _outbox(client, lead_id))
    assert len(await _quotes(client, lead_id)) == 4
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"choice": "change", "change_type": "price"}})
    assert len(await _quotes(client, lead_id)) == 4
    assert "3 revisions" in (await _inbox(client, "quotation_needs_human"))[0]["reason"]


# ------------------------------------------------------------------ chasing and hand-made quotations

async def test_a_quiet_lead_is_reminded_then_escalated_and_the_decision_acts(client, db):
    lead_id, units, q, token = await _delivered(client, db)
    start = datetime.now(UTC)
    assert (await _tick(db, now=start + timedelta(days=1))).actions == {}
    assert (await _tick(db, now=start + timedelta(days=3))).actions == {"quotation_chased": 1}
    assert (await _tick(db, now=start + timedelta(days=6))).actions == {"quotation_chased": 1}
    assert (await _tick(db, now=start + timedelta(days=9))).actions == {"quotation_chased": 1}
    assert (await _tick(db, now=start + timedelta(days=12))).actions == {"quotation_escalated": 1}
    assert (await _tick(db, now=start + timedelta(days=15))).actions == {}
    reminders = [m for m in await _outbox(client, lead_id) if "checking in" in m["body"]]
    assert len(reminders) == 3 and "/p/" in reminders[0]["body"]

    item = (await _inbox(client, "quotation_no_response"))[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "resend"})
    assert (await _tick(db, now=start + timedelta(days=1))).actions == {}       # the round restarts after a wait
    assert (await _tick(db, now=start + timedelta(days=3))).actions == {"quotation_chased": 1}


async def test_a_quotation_made_by_hand_is_forwarded_automatically_if_recent(client, db):
    lead_id, units, _ = await _completed_lead(client, db)
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    await client.post("/api/v1/quotations", json={"deal_id": deal["id"], "lead_id": lead_id, "unit_id": units[0], "base_price": 7_500_000})
    assert await _stage(client, lead_id) == "QuotationSent"
    assert (await _tick(db)).actions == {"quotation_delivered": 1}
    assert (await _quotes(client, lead_id))[0]["delivered_at"]
    assert (await _tick(db)).actions == {}


async def test_an_old_hand_made_quotation_is_left_alone(client, db):
    lead_id, units, _ = await _completed_lead(client, db)
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    await client.post("/api/v1/quotations", json={"deal_id": deal["id"], "lead_id": lead_id, "unit_id": units[0], "base_price": 7_500_000})
    assert (await _tick(db, now=datetime.now(UTC) + timedelta(days=10))).actions == {}
    assert all("quotation" not in m["body"].lower() for m in await _outbox(client, lead_id))


async def test_a_hand_made_quotation_gets_its_pdf_on_first_view_and_unknown_ids_are_404(client, db):
    lead_id, units, _ = await _completed_lead(client, db)
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    made = (await client.post("/api/v1/quotations", json={"deal_id": deal["id"], "lead_id": lead_id, "unit_id": units[0], "base_price": 7_500_000})).json()
    assert made["has_pdf"] is False
    shown = await client.get(f"/api/v1/quotations/{made['id']}/pdf")
    assert shown.status_code == 200 and shown.content.startswith(b"%PDF") and shown.headers["content-disposition"].startswith("inline")
    assert (await client.get(f"/api/v1/quotations/{made['id']}/pdf?download=true")).headers["content-disposition"].startswith("attachment")
    assert (await client.get(f"/api/v1/quotations/{made['id']}")).json()["has_pdf"] is True  # kept for next time
    assert (await client.get("/api/v1/quotations/not-an-id/pdf")).status_code == 404
    assert (await client.post("/api/v1/quotations/64b000000000000000000000/confirm", json={})).status_code == 409


# ------------------------------------------------------------------ orchestrator

@pytest.fixture
def real_clock(monkeypatch):
    from app.services.orchestrator import service as orchestrator_service

    monkeypatch.setattr(orchestrator_service, "datetime", datetime)


async def test_orchestrator_prepares_the_quotation_then_hands_the_confirmation_to_a_person(client, db, real_clock):
    lead_id, _, _ = await _completed_lead(client, db)
    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "send_quotation" and nxt["agent"] == "Quotation Agent" and nxt["auto_executable"] is True
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "executed" and "confirms the PDF" in run["message"]
    after = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert after["action"] == "confirm_quotation" and after["agent"] == "Sales team" and after["auto_executable"] is False


async def test_orchestrator_does_not_auto_prepare_without_a_deliverable_channel(client, db, real_clock):
    lead_id, _, _ = await _completed_lead(client, db, consent=("call",))
    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "send_quotation" and nxt["governance_ok"] is False and nxt["auto_executable"] is False


async def test_orchestrator_leaves_a_paused_deal_to_people(client, db, real_clock):
    lead_id, _, _ = await _completed_lead(client, db)
    await db.deals.update_many({}, {"$set": {"quotation_paused": True}})
    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "send_quotation" and nxt["auto_executable"] is False
