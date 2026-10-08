"""Phase D — booking automation: form → a person confirms → booking created and
forwarded → payment reminders / reports / verification → completion. Lean set."""
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.booking_agent.plans import PLANS, build_schedule
from app.services.llm.client import get_llm
from app.services.scheduler import service as scheduler

UTC = timezone.utc


# ---------------------------------------------------------------- pure

@pytest.mark.parametrize("plan", list(PLANS))
def test_every_plan_adds_up_to_the_total(plan):
    amount, rows = build_schedule(7_950_000, plan, 10, date(2026, 10, 12))
    assert amount == 795_000
    assert round(amount + sum(r["amount_due"] for r in rows), 2) == 7_950_000
    dates = [r["due_date"] for r in rows]
    assert dates == sorted(dates) and dates[0] > date(2026, 10, 12)


def test_an_unknown_plan_is_refused():
    with pytest.raises(ValueError):
        build_schedule(1000, "Weekly", 10, date(2026, 1, 1))


# ---------------------------------------------------------------- setup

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


async def _approved_lead(client, *, consent=("call", "whatsapp")):
    """A lead whose quotation the buyer has approved. Returns (lead_id, unit_id, deal_id)."""
    _n[0] += 1
    p = await client.post("/api/v1/property-projects", json={"name": "Sky Gardens", "location": "Thane", "rera_registration_number": f"R{_n[0]}"})
    unit = (await client.post("/api/v1/property-units", json={
        "project_id": p.json()["id"], "tower": "A", "floor": 3, "unit_number": "301", "configuration": "2BHK", "carpet_area": 700, "base_price": 7_500_000,
    })).json()["id"]
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    lead_id = (await client.post("/api/v1/leads", json={"name": "Asha Rao", "phone": f"98750{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"})).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    for _ in range(3):
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    when = (datetime.now(UTC) + timedelta(days=1)).replace(hour=5, minute=30, second=0, microsecond=0)
    visit = (await client.post("/api/v1/site-visits", json={"lead_id": lead_id, "deal_id": deal["id"], "scheduled_at": when.isoformat()})).json()
    await client.patch(f"/api/v1/site-visits/{visit['id']}/attendance", json={"attended": True})
    quote = (await client.post("/api/v1/quotations", json={"deal_id": deal["id"], "lead_id": lead_id, "unit_id": unit, "base_price": 7_500_000})).json()
    await client.post(f"/api/v1/quotations/{quote['id']}/accept", json={})
    assert await _stage(client, lead_id) == "QuotationApproved"
    return lead_id, unit, deal["id"]


async def _tick(db, now=None):
    return await scheduler.run_tick(db, None, source="manual", ignore_switch=True, now=now)


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def _outbox(client, lead_id):
    return (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()


async def _inbox(client, type_):
    return [i for i in (await client.get("/api/v1/inbox")).json() if i["type"] == type_]


def _token(outbox):
    for m in outbox:
        found = re.search(r"/p/([\w-]+)", m["body"])
        if found:
            return found.group(1)
    raise AssertionError("no link sent")


async def _submitted(client, db, plan="Flexi"):
    lead_id, unit, deal_id = await _approved_lead(client)
    await _tick(db)
    token = _token(await _outbox(client, lead_id))
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"plan": plan, "payment_ref": "UTR123", "acknowledge": True}})
    assert resp.status_code == 200, resp.text
    return lead_id, unit, deal_id


async def _confirmed(client, db, plan="Flexi"):
    lead_id, unit, deal_id = await _submitted(client, db, plan)
    item = (await _inbox(client, "booking_confirm"))[0]
    assert (await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "confirm"})).status_code == 200
    booking = (await client.get("/api/v1/bookings", params={"lead_id": lead_id})).json()[0]
    sched = (await client.get(f"/api/v1/bookings/{booking['id']}/payment-schedule")).json()
    return lead_id, unit, booking, sched


# ---------------------------------------------------------------- the form

async def test_the_lead_is_sent_a_booking_form_once(client, db):
    lead_id, _, _ = await _approved_lead(client)
    assert (await _tick(db)).actions == {"booking_form_sent": 1}
    token = _token(await _outbox(client, lead_id))
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    labels = {d["label"]: d["value"] for d in form["details"]}
    assert labels["Total (as quoted)"] == "Rs. 75,00,000" and labels["Booking amount (10%)"] == "Rs. 7,50,000"
    assert {o["value"] for o in form["fields"][0]["options"]} == {"DownPayment", "CLP", "Flexi"}
    assert (await _tick(db)).actions == {}


async def test_the_form_needs_the_acknowledgement_and_a_reference(client, db):
    lead_id, _, _ = await _approved_lead(client)
    await _tick(db)
    token = _token(await _outbox(client, lead_id))
    bad = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"plan": "CLP"}})
    assert bad.status_code == 422 and {"payment_ref", "acknowledge"} <= set(bad.json()["detail"]["error"]["fields"])


async def test_submitting_creates_a_confirmation_item_and_creates_no_booking_yet(client, db):
    lead_id, _, _ = await _submitted(client, db)
    item = (await _inbox(client, "booking_confirm"))[0]
    assert "UTR123" in item["reason"] and "Flexi" in item["reason"] and {o["key"] for o in item["options"]} == {"confirm", "cancel"}
    assert (await client.get("/api/v1/bookings", params={"lead_id": lead_id})).json() == []
    assert await _stage(client, lead_id) == "QuotationApproved"
    assert (await _tick(db)).actions == {}


async def test_an_unanswered_form_is_resent_then_escalated(client, db):
    lead_id, _, _ = await _approved_lead(client)
    start = datetime.now(UTC)
    await _tick(db, now=start)
    assert (await _tick(db, now=start + timedelta(days=3))).actions == {"booking_form_resent": 1}
    assert (await _tick(db, now=start + timedelta(days=6))).actions == {"booking_form_resent": 1}
    assert (await _tick(db, now=start + timedelta(days=9))).actions == {"booking_escalated": 1}
    assert (await _tick(db, now=start + timedelta(days=12))).actions == {}
    assert len(await _inbox(client, "booking_needs_human")) == 1


# ---------------------------------------------------------------- confirm / cancel

async def test_confirming_creates_the_booking_and_forwards_it(client, db):
    lead_id, unit, booking, sched = await _confirmed(client, db)
    assert await _stage(client, lead_id) == "Booked"
    assert booking["payment_plan_type"] == "Flexi" and booking["booking_amount_paid"] == 750_000 and booking["dispatch_confirmed_by"]
    assert sum(i["amount_due"] for i in sched) == pytest.approx(6_750_000)
    assert (await db.property_units.find_one({"_id": ObjectId(unit)}))["availability_status"] == "Booked"
    msg = (await _outbox(client, lead_id))[0]
    assert "booking is confirmed" in msg["body"] and "Rs. 7,50,000" in msg["body"] and "Instalment 1" in msg["body"]


async def test_the_confirm_endpoint_works_and_a_second_confirm_is_refused(client, db):
    lead_id, _, _ = await _submitted(client, db)
    req = (await client.get("/api/v1/bookings/requests", params={"lead_id": lead_id})).json()[0]
    assert req["status"] == "submitted" and req["booking_amount"] == 750_000 and len(req["schedule"]) == 2 and req["escalation_id"]
    assert (await client.post(f"/api/v1/bookings/requests/{req['id']}/confirm", json={"confirmed_by": "Priya"})).status_code == 200
    assert (await client.post(f"/api/v1/bookings/requests/{req['id']}/confirm", json={"confirmed_by": "Priya"})).status_code == 409
    assert await _stage(client, lead_id) == "Booked"


async def test_cancelling_pauses_the_agent_for_the_deal(client, db):
    lead_id, _, _ = await _submitted(client, db)
    item = (await _inbox(client, "booking_confirm"))[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "cancel"})
    assert (await client.get("/api/v1/bookings", params={"lead_id": lead_id})).json() == []
    assert (await db.deals.find_one({}))["booking_paused"] is True
    assert (await _tick(db)).actions == {}


# ---------------------------------------------------------------- payments

async def test_reminders_reports_verification_overdue_and_completion(client, db):
    lead_id, _, booking, sched = await _confirmed(client, db)
    first_due = datetime.fromisoformat(sched[0]["due_date"]).replace(tzinfo=UTC) if isinstance(sched[0]["due_date"], str) else datetime.combine(sched[0]["due_date"], datetime.min.time(), UTC)
    noon = first_due.replace(hour=6)  # 11:30 IST on the due date

    assert (await _tick(db, now=noon - timedelta(days=10))).actions == {}
    assert (await _tick(db, now=noon - timedelta(days=6))).actions == {"booking_reminded": 1}       # 7-day reminder
    assert (await _tick(db, now=noon - timedelta(days=5))).actions == {}                              # once only
    assert (await _tick(db, now=noon)).actions == {"booking_reminded": 1}                             # due-date reminder
    t0 = (await _outbox(client, lead_id))[0]
    assert "due today" in t0["body"]

    # the lead reports paying the first instalment → a person verifies
    token = _token(await _outbox(client, lead_id))
    amount = sched[0]["amount_due"]
    assert (await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"amount": amount, "reference": "TXN9"}})).status_code == 200
    item = (await _inbox(client, "payment_verify"))[0]
    assert "TXN9" in item["reason"]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "verify"})
    paid = (await client.get(f"/api/v1/bookings/{booking['id']}/payment-schedule")).json()
    assert paid[0]["status"] == "Paid" and paid[0]["receipt_ref"] == "TXN9" and paid[1]["status"] != "Paid"

    # the second instalment goes overdue: reminders, then one escalation
    second_due = datetime.fromisoformat(paid[1]["due_date"]).replace(tzinfo=UTC, hour=6)
    assert (await _tick(db, now=second_due - timedelta(days=3))).actions == {"booking_reminded": 1}
    assert (await _tick(db, now=second_due)).actions == {"booking_reminded": 1}
    assert (await _tick(db, now=second_due + timedelta(days=3))).actions == {}                        # not overdue long enough yet
    assert (await _tick(db, now=second_due + timedelta(days=7))).actions == {"booking_escalated": 1}  # +7 days: notice + manager alert
    assert (await _tick(db, now=second_due + timedelta(days=8))).actions == {}
    assert len(await _inbox(client, "payment_overdue")) == 1

    # payment arrives → everything paid → a person is asked to mark Won
    token = _token(await _outbox(client, lead_id))
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"amount": paid[1]["amount_due"], "reference": "TXN10"}})
    await client.post(f"/api/v1/inbox/{(await _inbox(client, 'payment_verify'))[0]['id']}/resolve", json={"decision": "verify"})
    assert (await _tick(db, now=second_due + timedelta(days=5))).actions == {"booking_escalated": 1}
    done = (await _inbox(client, "booking_complete"))[0]
    await client.post(f"/api/v1/inbox/{done['id']}/resolve", json={"decision": "won"})
    assert await _stage(client, lead_id) == "Won"


def _due_noon(row) -> datetime:
    d = row["due_date"]
    base = datetime.fromisoformat(d) if isinstance(d, str) else datetime.combine(d, datetime.min.time())
    return base.replace(tzinfo=UTC, hour=6)  # 11:30 IST on the due date


async def _reminders(client, lead_id):
    """Payment reminders and overdue notices (WhatsApp messages carry no subject, so match the text)."""
    return [m for m in await _outbox(client, lead_id) if "a reminder:" in m["body"] or "formal notice" in m["body"]]


def _notices(messages):
    return [m for m in messages if "formal notice" in m["body"]]


async def test_the_three_day_reminder_goes_by_email_when_the_lead_has_one(client, db):
    lead_id, _, _, sched = await _confirmed(client, db)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"email": "asha@example.com", "consent.email": {"granted": True}}})

    assert (await _tick(db, now=_due_noon(sched[0]) - timedelta(days=3))).actions == {"booking_reminded": 1}

    (mail,) = await _reminders(client, lead_id)
    assert mail["channel"] == "email" and "is due on" in mail["body"]


async def test_the_three_day_reminder_falls_back_to_whatsapp_when_there_is_no_email(client, db):
    lead_id, _, _, sched = await _confirmed(client, db)  # consented to WhatsApp only

    assert (await _tick(db, now=_due_noon(sched[0]) - timedelta(days=3))).actions == {"booking_reminded": 1}

    (msg,) = await _reminders(client, lead_id)
    assert msg["channel"] == "whatsapp"


async def test_the_seven_day_reminder_is_skipped_once_the_three_day_one_has_gone(client, db):
    lead_id, _, _, sched = await _confirmed(client, db)
    noon = _due_noon(sched[0])
    await _tick(db, now=noon - timedelta(days=3))
    assert (await _tick(db, now=noon - timedelta(days=2))).actions == {}
    assert len(await _reminders(client, lead_id)) == 1


async def test_seven_days_overdue_sends_a_formal_notice_and_alerts_a_manager_once(client, db):
    lead_id, _, _, sched = await _confirmed(client, db)
    noon = _due_noon(sched[0])
    await _tick(db, now=noon)  # due-date reminder
    assert (await _tick(db, now=noon + timedelta(days=6))).actions == {}
    assert await _inbox(client, "payment_overdue") == []

    assert (await _tick(db, now=noon + timedelta(days=7))).actions == {"booking_escalated": 1}

    notices = _notices(await _reminders(client, lead_id))
    assert len(notices) == 1 and "7 days overdue" in notices[0]["body"]
    (item,) = await _inbox(client, "payment_overdue")
    assert "overdue" in item["title"]
    assert (await _tick(db, now=noon + timedelta(days=9))).actions == {}
    assert len(_notices(await _reminders(client, lead_id))) == 1


async def test_a_payment_that_cannot_be_verified_is_cleared_so_the_lead_can_report_again(client, db):
    lead_id, _, booking, sched = await _confirmed(client, db)
    first_due = datetime.fromisoformat(sched[0]["due_date"]).replace(tzinfo=UTC, hour=6)
    await _tick(db, now=first_due)
    token = _token(await _outbox(client, lead_id))
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"amount": 100, "reference": "BAD"}})
    item = (await _inbox(client, "payment_verify"))[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "reject"})
    inst = await db.payment_installments.find_one({"booking_id": ObjectId(booking["id"]), "installment_number": 1})
    assert inst["status"] != "Paid" and "reported" not in inst


async def test_a_booking_made_by_hand_is_left_alone(client, db):
    lead_id, unit, deal_id = await _approved_lead(client)
    before = await _outbox(client, lead_id)  # the site-visit confirmation sent when the visit was booked
    await client.post("/api/v1/bookings", json={
        "deal_id": deal_id, "lead_id": lead_id, "unit_id": unit, "payment_plan_type": "CLP", "booking_amount_paid": 100000,
        "installments": [{"due_date": "2020-01-01", "amount_due": 5000}],
    })
    assert await _stage(client, lead_id) == "Booked"
    assert (await _tick(db)).actions == {}
    assert await _outbox(client, lead_id) == before  # the agent sent nothing new


# ---------------------------------------------------------------- orchestrator

@pytest.fixture
def real_clock(monkeypatch):
    from app.services.orchestrator import service as orchestrator_service

    monkeypatch.setattr(orchestrator_service, "datetime", datetime)


async def test_orchestrator_sends_the_form_then_hands_the_confirmation_to_a_person(client, db, real_clock):
    lead_id, _, _ = await _approved_lead(client)
    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "create_booking" and nxt["agent"] == "Booking Agent" and nxt["auto_executable"] is True
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "executed" and "Booking form sent" in run["message"]
    assert (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()["action"] == "no_action"
    token = _token(await _outbox(client, lead_id))
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"plan": "CLP", "payment_ref": "R1", "acknowledge": True}})
    after = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert after["action"] == "confirm_booking" and after["auto_executable"] is False
