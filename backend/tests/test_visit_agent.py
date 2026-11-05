"""Phase B — site visit automation: slots, the invitation → booking flow,
reminders, the site head's review + the lead's feedback, deciding, and the
inbox escalations. Real routes, no network (templates / scripted fake LLM)."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.llm.client import LLMError, get_llm
from app.services.scheduler import service as scheduler
from app.services.visit_agent.evaluation import evaluate_reviews, lead_signal
from app.services.visit_agent.slots import IST, generate_slots, label, pick_slots

UTC = timezone.utc


# ---------------------------------------------------------------- pure: slots

def _slots(now, taken=(), **over):
    kw = dict(days_ahead=7, start_hour=10, end_hour=18, duration_min=60, capacity=1, min_notice_hours=4, days_off={6})
    kw.update(over)
    return generate_slots(now, list(taken), **kw)


def _ist(y, m, d, h):
    return datetime(y, m, d, h, tzinfo=IST).astimezone(UTC)


def test_slots_stay_inside_the_window_skip_days_off_and_respect_notice():
    now = _ist(2026, 10, 12, 9)  # a Monday, 09:00 IST
    slots = _slots(now)
    ist = [s.astimezone(IST) for s in slots]
    assert all(10 <= t.hour < 18 for t in ist) and all(t.weekday() != 6 for t in ist)
    assert min(slots) >= now + timedelta(hours=4)  # 13:00 IST is the earliest today
    assert ist[0].hour == 13 and ist[0].day == 12
    assert slots == sorted(slots)


def test_a_taken_slot_is_not_offered_and_capacity_allows_more():
    now = _ist(2026, 10, 12, 6)
    taken = [_ist(2026, 10, 13, 11)]
    assert _ist(2026, 10, 13, 11) not in _slots(now, taken)
    assert _ist(2026, 10, 13, 11) in _slots(now, taken, capacity=2)


def test_pick_slots_offers_variety_across_days():
    now = _ist(2026, 10, 12, 6)
    picks = pick_slots(_slots(now), 3)
    assert len(picks) == 3 and len({p.astimezone(IST).date() for p in picks}) == 3 and picks == sorted(picks)
    assert pick_slots([], 3) == []
    assert len(pick_slots(_slots(now, days_ahead=0), 3)) <= 3


def test_label_is_in_ist():
    assert label(_ist(2026, 10, 13, 11)) == "Tue 13 Oct, 11:00 AM IST"


# ---------------------------------------------------------- pure: evaluation

def test_lead_signal_mapping():
    assert lead_signal(None, "yes") is None
    assert [lead_signal(r, None) for r in (1, 2, 3, 4, 5)] == [-2, -1, 0, 1, 2]
    assert lead_signal(5, "yes") == 2 and lead_signal(3, "yes") == 1 and lead_signal(3, "no") == -1 and lead_signal(1, "no") == -2


@pytest.mark.parametrize("head, rating, intent, outcome", [
    ("loved", 5, "yes", "positive"),
    ("went_well", 4, "maybe", "positive"),
    ("went_well", None, None, "positive"),          # head alone
    ("neutral", 4, "yes", "positive"),              # lead keen, head neutral
    ("neutral", 3, "maybe", "neutral"),
    ("neutral", None, None, "neutral"),
    ("didnt_go_well", 2, "no", "negative"),
    ("didnt_go_well", None, None, "negative"),
    ("neutral", 2, "no", "negative"),
    ("loved", 1, "no", "conflict"),
    ("went_well", 2, "maybe", "conflict"),
    ("didnt_go_well", 5, "yes", "conflict"),
    ("may_revisit", 5, "yes", "revisit"),
    ("may_revisit", None, None, "revisit"),
])
def test_evaluation_table(head, rating, intent, outcome):
    assert evaluate_reviews(head, rating, intent).outcome == outcome


def test_evaluation_says_whether_it_used_both_views():
    assert evaluate_reviews("loved", 5, "yes").method == "both"
    assert evaluate_reviews("loved", None, None).method == "site_head_only"


# ------------------------------------------------------------------- API flow

class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)

    async def complete_json(self, messages):
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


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


async def _qualified(client, *, consent=("call", "whatsapp"), email=None, units=1) -> tuple[str, list[str]]:
    """A Qualified lead with an open deal that has `units` unit(s) of interest."""
    _n[0] += 1
    p = await client.post("/api/v1/property-projects", json={"name": "Sky Gardens", "location": "Thane", "rera_registration_number": f"R{_n[0]}"})
    unit_ids = []
    for i in range(units):
        u = await client.post("/api/v1/property-units", json={
            "project_id": p.json()["id"], "tower": "A", "floor": 3 + i, "unit_number": f"30{i + 1}",
            "configuration": "2BHK", "carpet_area": 700, "base_price": 7500000,
        })
        unit_ids.append(u.json()["id"])
    camp = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    child = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": camp.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": f"98765{_n[0]:05d}", "campaign_id": child.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    lead_id = (await client.post("/api/v1/leads", json=body)).json()["id"]
    for ch in consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"configuration_preference": "2BHK", "location_preference": "Thane"})
    for _ in range(3):
        await client.post(f"/api/v1/agent-runtime/leads/{lead_id}/run-qualification-agent")
    return lead_id, unit_ids


async def _tick(db, now=None):
    return await scheduler.run_tick(db, None, source="manual", ignore_switch=True, now=now)


async def _stage(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()["customer_state"]["stage"]


async def _outbox(client, lead_id):
    return (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()


async def _last_token(client, lead_id):
    for m in await _outbox(client, lead_id):  # newest first
        found = re.search(r"/p/([\w-]+)", m["body"])
        if found:
            return found.group(1)
    raise AssertionError("no portal link in the outbox")


async def _invite_and_book(client, db, lead_id, pick=0):
    """Run a tick (sends the invitation), then act as the lead choosing a slot."""
    await _tick(db)
    token = await _last_token(client, lead_id)
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    slot = form["fields"][0]["options"][pick]["value"]
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": slot}})
    assert resp.status_code == 200, resp.text
    visit = (await client.get("/api/v1/site-visits", params={"lead_id": lead_id})).json()[0]
    return visit, slot, resp.json()["message"]


# --- invitation -----------------------------------------------------------------

async def test_a_qualified_lead_with_units_is_invited_with_three_real_slots(client, db):
    lead_id, _ = await _qualified(client)
    summary = await _tick(db)
    assert summary.actions == {"visit_invited": 1}
    msgs = await _outbox(client, lead_id)
    assert len(msgs) == 1 and msgs[0]["channel"] == "whatsapp" and msgs[0]["status"] == "simulated"
    assert "/p/" in msgs[0]["body"] and "Choose your time" in msgs[0]["body"]
    inv = await db.visit_invitations.find_one({})
    assert inv["status"] == "pending" and len(inv["slots"]) == 3 and inv["sends"] == 1
    assert (await _tick(db)).actions == {}  # not re-sent while it's fresh


async def test_the_invitation_form_offers_the_slots_plus_a_none_option(client, db):
    lead_id, _ = await _qualified(client)
    await _tick(db)
    form = (await client.get(f"/api/v1/portal/{await _last_token(client, lead_id)}")).json()
    options = form["fields"][0]["options"]
    assert len(options) == 4 and options[-1]["label"] == "None of these work for me"
    assert all("IST" in o["label"] for o in options[:-1])


async def test_no_invitation_without_units_or_without_a_messaging_channel(client, db):
    no_units, _ = await _qualified(client, units=0)
    await _tick(db)  # (the pinned test clock makes this lead look old, so a no-inventory escalation may fire — not an invitation)
    assert await db.visit_invitations.count_documents({}) == 0

    call_only, _ = await _qualified(client, consent=("call",), units=1)
    await _tick(db)
    assert await db.visit_invitations.count_documents({"lead_id": ObjectId(call_only)}) == 0
    assert await _outbox(client, call_only) == []


# --- booking --------------------------------------------------------------------------

async def test_picking_a_slot_books_the_visit_moves_the_stage_and_confirms(client, db):
    lead_id, _ = await _qualified(client)
    visit, slot, message = await _invite_and_book(client, db, lead_id)
    assert "booked" in message and await _stage(client, lead_id) == "SiteVisitScheduled"
    assert visit["status"] == "scheduled" and visit["assigned_agent_id"] == "Site head"
    assert (await db.visit_invitations.find_one({}))["status"] == "booked"
    bodies = [m["body"] for m in await _outbox(client, lead_id)]
    assert any("confirmed" in b for b in bodies)


async def test_a_used_invitation_link_cannot_book_twice(client, db):
    lead_id, _ = await _qualified(client)
    await _invite_and_book(client, db, lead_id)
    token = next(re.search(r"/p/([\w-]+)", m["body"]).group(1) for m in await _outbox(client, lead_id) if "Choose your time" in m["body"])   # the invite, not the confirmation's reschedule link
    assert (await client.get(f"/api/v1/portal/{token}")).status_code in (404, 410)


async def test_none_of_these_work_closes_the_invitation_and_asks_a_person(client, db):
    lead_id, _ = await _qualified(client)
    await _tick(db)
    token = await _last_token(client, lead_id)
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": "__none__"}})
    assert resp.status_code == 200 and "team will reach out" in resp.json()["message"]
    item = (await client.get("/api/v1/inbox")).json()[0]
    assert item["type"] == "visit_not_scheduling" and item["lead_name"] == "Asha Rao"
    assert {o["key"] for o in item["options"]} == {"send_new_slots", "nurture", "lost"}

    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "send_new_slots"})
    assert (await _tick(db)).actions == {"visit_invited": 1}


async def test_nurture_decision_moves_the_lead(client, db):
    lead_id, _ = await _qualified(client)
    await _tick(db)
    token = await _last_token(client, lead_id)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": "__none__"}})
    item = (await client.get("/api/v1/inbox")).json()[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "nurture"})
    assert await _stage(client, lead_id) == "Nurturing"


async def test_a_slot_taken_in_the_meantime_is_refused_and_new_ones_are_offered(client, db):
    lead_id, _ = await _qualified(client)
    await _tick(db)
    token = await _last_token(client, lead_id)
    inv = await db.visit_invitations.find_one({})
    chosen = inv["slots"][0]
    chosen = chosen if chosen.tzinfo else chosen.replace(tzinfo=UTC)
    await db.site_visits.insert_one({"lead_id": ObjectId(), "deal_id": ObjectId(), "scheduled_at": chosen, "attended": None})
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": chosen.isoformat()}})
    assert resp.status_code == 409 and "just taken" in resp.json()["detail"]["error"]["message"]
    assert await _stage(client, lead_id) == "Qualified"
    assert (await _tick(db)).actions == {"visit_invited": 1}  # a fresh invitation goes out


async def test_unanswered_invitations_are_re_sent_then_escalated(client, db):
    lead_id, _ = await _qualified(client)
    start = datetime.now(UTC)
    await _tick(db, now=start)
    assert (await _tick(db, now=start + timedelta(days=3))).actions == {"visit_reinvited": 1}
    assert (await _tick(db, now=start + timedelta(days=6))).actions == {"visit_reinvited": 1}
    assert (await _tick(db, now=start + timedelta(days=9))).actions == {"visit_escalated": 1}
    item = (await client.get("/api/v1/inbox")).json()[0]
    assert item["type"] == "visit_not_scheduling" and "3 invitations" in item["reason"]
    assert len(await _outbox(client, lead_id)) == 3
    assert (await _tick(db, now=start + timedelta(days=12))).actions == {}  # raised once


# --- reminders and overdue visits ------------------------------------------------------------

async def _booked_visit(client, db):
    lead_id, unit_ids = await _qualified(client, units=2)
    visit, slot, _ = await _invite_and_book(client, db, lead_id)
    when = (await db.site_visits.find_one({"_id": ObjectId(visit["id"])}))["scheduled_at"]
    when = when if when.tzinfo else when.replace(tzinfo=UTC)
    # pretend it was booked well ahead so the 24h reminder applies
    await db.site_visits.update_one({"_id": ObjectId(visit["id"])}, {"$set": {"created_at": when - timedelta(days=3)}})
    return lead_id, unit_ids, visit["id"], when


async def test_reminders_go_out_once_each_at_24h_and_2h(client, db):
    lead_id, _, visit_id, when = await _booked_visit(client, db)
    assert (await _tick(db, now=when - timedelta(hours=30))).actions == {}
    assert (await _tick(db, now=when - timedelta(hours=23))).actions == {"visit_reminded": 1}
    assert (await _tick(db, now=when - timedelta(hours=20))).actions == {}
    assert (await _tick(db, now=when - timedelta(hours=1))).actions == {"visit_reminded": 1}
    assert (await _tick(db, now=when - timedelta(minutes=30))).actions == {}
    reminders = [m["body"] for m in await _outbox(client, lead_id) if "Reminder" in m["body"]]
    assert len(reminders) == 2 and "tomorrow" in reminders[1] and "2 hours" in reminders[0]


async def test_a_visit_booked_at_short_notice_skips_the_24h_reminder(client, db):
    lead_id, _ = await _qualified(client)
    visit, _, _ = await _invite_and_book(client, db, lead_id)
    when = (await db.site_visits.find_one({"_id": ObjectId(visit["id"])}))["scheduled_at"]
    when = when if when.tzinfo else when.replace(tzinfo=UTC)
    await db.site_visits.update_one({"_id": ObjectId(visit["id"])}, {"$set": {"created_at": when - timedelta(hours=10)}})
    assert (await _tick(db, now=when - timedelta(hours=9))).actions == {}
    assert (await _tick(db, now=when - timedelta(hours=1))).actions == {"visit_reminded": 1}


async def test_a_visit_with_no_review_is_escalated_and_a_no_show_is_rescheduled(client, db):
    lead_id, _, visit_id, when = await _booked_visit(client, db)
    assert (await _tick(db, now=when + timedelta(hours=1))).actions == {}
    assert (await _tick(db, now=when + timedelta(hours=3))).actions == {"visit_escalated": 1}
    item = (await client.get("/api/v1/inbox")).json()[0]
    assert item["type"] == "visit_overdue" and {o["key"] for o in item["options"]} == {"no_show", "will_review"}

    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "no_show"})
    visit = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    assert visit["attended"] is False and visit["status"] == "no_show"

    later = when + timedelta(hours=4)
    assert (await _tick(db, now=later)).actions == {"visit_invited": 1}
    token = await _last_token(client, lead_id)
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": form["fields"][0]["options"][0]["value"]}})
    rebooked = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    assert rebooked["attended"] is None and rebooked["status"] == "scheduled"
    assert await _stage(client, lead_id) == "SiteVisitScheduled"


# --- site head review + lead feedback ---------------------------------------------------------

async def _review(client, visit_id, outcome="loved", unit=None, notes="Great response to the layout"):
    body = {"outcome": outcome, "notes": notes}
    if unit:
        body["liked_unit_id"] = unit
    return await client.post(f"/api/v1/site-visits/{visit_id}/site-head-review", json=body)


async def _lead_feedback(client, lead_id, rating=5, intent="yes", unit=None, comments="Loved the view"):
    token = await _last_token(client, lead_id)
    answers = {"rating": rating, "intent": intent, "comments": comments}
    if unit:
        answers["liked_unit"] = unit
    return await client.post(f"/api/v1/portal/{token}/submit", json={"answers": answers})


async def test_the_site_head_review_marks_it_attended_and_asks_the_lead_for_feedback(client, db):
    lead_id, units, visit_id, when = await _booked_visit(client, db)
    resp = await _review(client, visit_id, unit=units[0])
    assert resp.status_code == 201
    body = resp.json()
    assert body["attended"] is True and body["status"] == "awaiting_lead" and body["site_head_review"]["outcome"] == "loved"
    assert body["feedback_requested_at"]
    assert await _stage(client, lead_id) == "SiteVisitScheduled"  # not completed until both views are in
    ask = (await _outbox(client, lead_id))[0]
    assert "feedback" in ask["body"] and "/p/" in ask["body"]


async def test_the_feedback_form_lists_the_flats_and_both_positive_completes_the_visit(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "loved", unit=units[0])
    token = await _last_token(client, lead_id)
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    unit_field = next(f for f in form["fields"] if f["name"] == "liked_unit")
    assert len(unit_field["options"]) == 3 and unit_field["options"][-1]["label"] == "None of them"

    resp = await _lead_feedback(client, lead_id, 5, "yes", unit=units[1])
    assert resp.status_code == 200
    visit = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    ev = visit["evaluation"]
    assert visit["status"] == "completed" and ev["outcome"] == "positive" and ev["method"] == "both"
    assert ev["summary"] and "loved" in ev["summary"].lower() and ev["unit_conflict"] is True  # head said unit 0, lead said unit 1
    assert ev["liked_unit_id"] == units[1]  # the lead's choice wins
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    lead = (await client.get(f"/api/v1/leads/{lead_id}")).json()
    assert lead["customer_state"]["visit_outcome"] == "positive" and lead["customer_state"]["memory_summary"] == ev["summary"]
    deal = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()[0]
    assert deal["units_of_interest"][0] == units[1]


async def test_the_lead_can_only_give_feedback_once(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "went_well")
    token = await _last_token(client, lead_id)
    first = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"rating": 4, "intent": "yes"}})
    assert first.status_code == 200
    again = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"rating": 1, "intent": "no"}})
    assert again.status_code == 410


async def test_head_only_decision_after_the_wait_and_a_reminder_in_between(client, db):
    lead_id, units, visit_id, when = await _booked_visit(client, db)
    t0 = datetime.now(UTC)
    await _review(client, visit_id, "went_well", unit=units[0])
    assert (await _tick(db, now=t0 + timedelta(hours=5))).actions == {}
    assert (await _tick(db, now=t0 + timedelta(days=1, hours=1))).actions == {"visit_feedback_reminded": 1}
    assert (await _tick(db, now=t0 + timedelta(days=1, hours=2))).actions == {}
    assert (await _tick(db, now=t0 + timedelta(days=2, hours=1))).actions == {"visit_evaluated": 1}
    ev = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()["evaluation"]
    assert ev["outcome"] == "positive" and ev["method"] == "site_head_only" and "no feedback" in ev["summary"].lower()
    assert await _stage(client, lead_id) == "SiteVisitCompleted"


async def test_a_negative_visit_completes_then_moves_the_lead_to_nurturing(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "didnt_go_well", notes="Not the right fit")
    await _lead_feedback(client, lead_id, 2, "no", comments="Too small")
    visit = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    assert visit["evaluation"]["outcome"] == "negative"
    assert await _stage(client, lead_id) == "Nurturing"
    history = (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()
    assert [e["to_stage"] for e in history][-2:] == ["SiteVisitCompleted", "Nurturing"]


async def test_disagreeing_reviews_go_to_a_person_and_each_decision_acts(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "loved")
    await _lead_feedback(client, lead_id, 1, "no", comments="Not for us")
    visit = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    assert visit["status"] == "needs_decision" and visit["evaluation"] is None and visit["evaluation_draft"]["outcome"] == "conflict"
    assert await _stage(client, lead_id) == "SiteVisitScheduled"
    item = (await client.get("/api/v1/inbox")).json()[0]
    assert item["type"] == "visit_reviews_conflict" and "disagree" in item["title"]

    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "positive"})
    done = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    assert done["evaluation"]["outcome"] == "positive" and done["evaluation"]["method"] == "human"
    assert await _stage(client, lead_id) == "SiteVisitCompleted"


async def test_disagreement_resolved_as_nurture(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "loved")
    await _lead_feedback(client, lead_id, 1, "no")
    item = (await client.get("/api/v1/inbox")).json()[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "nurture"})
    assert await _stage(client, lead_id) == "Nurturing"


async def test_a_lukewarm_visit_is_escalated_not_guessed(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "neutral")
    await _lead_feedback(client, lead_id, 3, "maybe")
    item = (await client.get("/api/v1/inbox")).json()[0]
    assert "lukewarm" in item["title"]
    assert {o["key"] for o in item["options"]} == {"positive", "nurture", "second_visit"}
    assert await _stage(client, lead_id) == "SiteVisitScheduled"


async def test_may_revisit_clears_the_visit_and_offers_new_slots(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "may_revisit", notes="Wants to bring family")
    assert (await client.get(f"/api/v1/site-visits/{visit_id}")).json()["status"] == "awaiting_lead"  # like any review, it waits for the lead
    await _lead_feedback(client, lead_id, 4, "maybe")
    visit = (await client.get(f"/api/v1/site-visits/{visit_id}")).json()
    assert visit["site_head_review"] is None and visit["evaluation"] is None and visit["attended"] is None
    stored = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    assert len(stored["history"]) == 1 and stored["history"][0]["site_head_review"]["outcome"] == "may_revisit"
    assert await _stage(client, lead_id) == "SiteVisitScheduled"
    assert (await _tick(db)).actions == {"visit_invited": 1}  # new slots for the same visit
    assert (await db.visit_invitations.find_one({"status": "pending"}))["reschedule_visit_id"] == visit_id


async def test_second_visit_decision_rebooks(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await _review(client, visit_id, "loved")
    await _lead_feedback(client, lead_id, 1, "no")
    item = (await client.get("/api/v1/inbox")).json()[0]
    await client.post(f"/api/v1/inbox/{item['id']}/resolve", json={"decision": "second_visit"})
    assert (await db.visit_invitations.find_one({"status": "pending"}))["reschedule_visit_id"] == visit_id


async def test_review_guards(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    assert (await _review(client, visit_id)).status_code == 201
    assert (await _review(client, visit_id)).status_code == 409  # already reviewed
    assert (await client.post("/api/v1/site-visits/64b000000000000000000000/site-head-review", json={"outcome": "loved"})).status_code == 404
    assert (await client.post(f"/api/v1/site-visits/{visit_id}/site-head-review", json={"outcome": "amazing"})).status_code == 422


async def test_a_no_show_visit_cannot_be_reviewed(client, db):
    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    await client.patch(f"/api/v1/site-visits/{visit_id}/attendance", json={"attended": False})
    assert (await _review(client, visit_id)).status_code == 409


# --- the LLM is optional and checked -----------------------------------------------------------

async def test_invitation_wording_uses_the_llm_but_rejects_rule_breaking_text(client, db):
    lead_id, _ = await _qualified(client)
    app.dependency_overrides[get_llm] = lambda: None
    ok = FakeLLM({"subject": None, "message": "Hi Asha, we'd love to show you around Sky Gardens."})
    await scheduler.run_tick(db, ok, source="manual", ignore_switch=True)
    assert "show you around Sky Gardens" in (await _outbox(client, lead_id))[0]["body"]

    lead2, _ = await _qualified(client)
    bad = FakeLLM({"message": "Amazing offer! 20% off if you visit this week!"})
    await scheduler.run_tick(db, bad, source="manual", ignore_switch=True)
    body = (await _outbox(client, lead2))[0]["body"]
    assert "offer" not in body.lower() and "20%" not in body


async def test_the_summary_comes_from_the_llm_when_available_and_falls_back_when_it_fails(client, db):
    from app.services.site_visit.schemas import SiteHeadReviewIn
    from app.services.visit_agent.service import submit_site_head_review

    lead_id, units, visit_id, _ = await _booked_visit(client, db)
    llm = FakeLLM({"summary": "Asha liked the layout and wants to move ahead."})
    await submit_site_head_review(db, llm, visit_id, SiteHeadReviewIn(outcome="went_well", notes="Positive"))
    token = await _last_token(client, lead_id)
    await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"rating": 4, "intent": "yes"}})
    assert (await client.get(f"/api/v1/site-visits/{visit_id}")).json()["evaluation"]["summary"].startswith("Site head: visit went well")  # feedback path has no LLM
    # head-only path with an LLM that errors → template summary
    lead2, units2, visit2, _ = await _booked_visit(client, db)
    await submit_site_head_review(db, FakeLLM(LLMError("429")), visit2, SiteHeadReviewIn(outcome="went_well", notes="ok"))
    await _tick(db, now=datetime.now(UTC) + timedelta(days=3))
    assert (await client.get(f"/api/v1/site-visits/{visit2}")).json()["evaluation"]["summary"].startswith("Site head:")


# --- orchestrator + endpoints ---------------------------------------------------------------------

@pytest.fixture
def real_clock(monkeypatch):
    from app.services.orchestrator import service as orchestrator_service

    monkeypatch.setattr(orchestrator_service, "datetime", datetime)


async def test_orchestrator_offers_slots_to_a_qualified_lead_then_waits(client, db, real_clock):
    lead_id, _ = await _qualified(client)
    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "schedule_site_visit" and nxt["agent"] == "Site Visit Agent" and nxt["auto_executable"] is True
    run = (await client.post(f"/api/v1/orchestrator/leads/{lead_id}/run")).json()
    assert run["status"] == "executed" and "time options" in run["message"]
    waiting = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert waiting["action"] == "no_action" and "waiting" in waiting["reason"]


async def test_orchestrator_will_not_offer_slots_without_a_messaging_channel(client, db, real_clock):
    lead_id, _ = await _qualified(client, consent=("call",))
    nxt = (await client.get(f"/api/v1/orchestrator/leads/{lead_id}/next-action")).json()
    assert nxt["action"] == "schedule_site_visit" and nxt["governance_ok"] is False and nxt["auto_executable"] is False


async def test_the_invitations_endpoint_lists_them(client, db):
    lead_id, _ = await _qualified(client)
    await _tick(db)
    rows = (await client.get("/api/v1/site-visits/invitations", params={"lead_id": lead_id})).json()
    assert len(rows) == 1 and rows[0]["status"] == "pending" and len(rows[0]["slots"]) == 3 and rows[0]["is_reschedule"] is False
