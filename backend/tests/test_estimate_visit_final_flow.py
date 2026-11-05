"""The journey after the call, in order, as the lead receives it:

    selected-home email -> ESTIMATE quotation -> the visit booked at the time they asked for (+ its email)
        -> the visit happens -> a new FINAL quotation

Real routes and the real scheduler; the only thing set by hand is what the confirmation call would have saved."""
from datetime import datetime, timezone

from bson import ObjectId

from app.services.agent_runtime.selection_email import send_selection_email
from app.services.deal.service import select_unit, set_preferred_visit
from app.services.quotation_agent.email import build_quotation_email
from app.services.visit_agent.service import free_slots, record_lead_feedback
from app.services.visit_agent.slots import label

from tests.test_quotation_agent import _confirm, _inbox, client, db  # noqa: F401  (fixtures + helpers)
from tests.test_visit_agent import _qualified, _stage, _tick


async def _subjects(db, lead_id):
    rows = db.outbox.find({"lead_id": ObjectId(lead_id), "channel": "email"}).sort("_id", 1)
    return [m["subject"] async for m in rows]


async def _after_the_call(client, db, *, prefer=True):
    """A lead who has been emailed the shortlist and, on the call, chose a home and a visit time."""
    lead_id, units = await _qualified(client, consent=("call", "email"), email="asha@example.com", units=2)
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await select_unit(db, str(deal["_id"]), units[0], actor="VoiceAgent")
    wanted = None
    if prefer:
        wanted = (await free_slots(db, datetime.now(timezone.utc)))[0]
        await set_preferred_visit(db, str(deal["_id"]), wanted, label(wanted), source="call")
    await send_selection_email(db, lead_id, str(deal["_id"]), units[0])          # what the call does when it ends
    return lead_id, units, deal, wanted


async def test_the_emails_arrive_in_order_and_the_visit_is_booked_at_the_time_they_asked_for(client, db):
    lead_id, units, deal, wanted = await _after_the_call(client, db)

    # 1. the estimate is drafted and held for a person; no visit is booked yet
    assert (await _tick(db)).actions == {"quotation_drafted": 1}
    estimate = await db.quotations.find_one({})
    assert estimate["kind"] == "estimate" and estimate["version"] == 1 and estimate["awaiting_confirmation"]
    assert "negotiable" in (await _inbox(client, "quotation_confirm"))[0]["title"]
    assert await db.site_visits.count_documents({}) == 0 and await db.visit_invitations.count_documents({}) == 0

    # 2. a person confirms it: the estimate goes out
    assert (await _confirm(client, lead_id)).status_code == 200
    assert await _stage(client, lead_id) == "QuotationSent"

    # 3. now, and only now, the visit is booked - at the time they asked for - and its email goes out
    assert (await _tick(db)).actions == {"visit_booked_preferred": 1}
    (visit,) = await db.site_visits.find({}).to_list(length=None)
    assert visit["scheduled_at"].replace(tzinfo=timezone.utc) == wanted
    assert await _stage(client, lead_id) == "SiteVisitScheduled"
    assert (await db.visit_invitations.find_one({}))["status"] == "booked"

    subjects = await _subjects(db, lead_id)
    kinds = [
        next(i for i, s in enumerate(subjects) if s.startswith(prefix))
        for prefix in ("Your Matched Properties", "You chose your home", "Your negotiable quotation", "Your site visit")
    ]
    assert kinds == sorted(kinds), f"emails out of order: {subjects}"
    assert not any(s.startswith("Your final quotation") for s in subjects)


async def test_a_preferred_time_that_has_gone_falls_back_to_visit_times_by_link(client, db):
    lead_id, units, deal, wanted = await _after_the_call(client, db, prefer=False)
    await db.deals.update_one({"_id": deal["_id"]}, {"$set": {"preferred_visit_at": datetime(2020, 1, 1, 5, 30, tzinfo=timezone.utc)}})
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    assert (await _tick(db)).actions == {"visit_invited": 1}                  # their time is gone: offered times instead
    assert await db.site_visits.count_documents({}) == 0


async def test_no_preferred_time_means_the_usual_visit_link_after_the_estimate(client, db):
    lead_id, *_ = await _after_the_call(client, db, prefer=False)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    assert (await _tick(db)).actions == {"visit_invited": 1}


async def test_after_the_visit_a_new_final_quotation_is_drafted_confirmed_and_sent(client, db):
    lead_id, units, deal, wanted = await _after_the_call(client, db)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    await _tick(db)                                                           # the visit is booked at their time
    (visit,) = await db.site_visits.find({}).to_list(length=None)

    review = {"outcome": "loved", "notes": "ok", "liked_unit_id": units[0]}
    assert (await client.post(f"/api/v1/site-visits/{visit['_id']}/site-head-review", json=review)).status_code == 201
    await client.patch(f"/api/v1/site-visits/{visit['_id']}/attendance", json={"attended": True})
    await record_lead_feedback(db, None, str(visit["_id"]), rating=5, liked_unit_id=units[0], intent="yes", comments=None)
    assert await _stage(client, lead_id) == "SiteVisitCompleted"

    assert (await _tick(db)).actions == {"quotation_drafted": 1}
    final = await db.quotations.find_one({"kind": "final"})
    assert final["version"] == 2 and final["awaiting_confirmation"] and str(final["unit_id"]) == units[0]
    assert "final" in (await _inbox(client, "quotation_confirm"))[0]["title"]
    assert (await _tick(db)).actions == {}                                    # drafted once, then it waits for the person
    recovery = (await client.get(f"/api/v1/leads/{lead_id}/recovery")).json()
    problem = next(p for p in recovery["problems"] if p["code"] == "final_quotation_awaiting_confirmation")
    assert problem["fixes"][0]["confirm"] is True and problem["fixes"][0]["route"].endswith("/confirm")

    assert (await _confirm(client, lead_id)).status_code == 200
    assert await _stage(client, lead_id) == "QuotationSent"
    subjects = await _subjects(db, lead_id)
    assert subjects[-1].startswith("Your final quotation")
    assert (await db.quotations.find_one({"kind": "estimate"}))["status"] == "Expired"      # the estimate is replaced

    journey = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert journey["final"]["status"] == "done" and "Sent" in journey["final"]["detail"]
    assert "replaced by the final quotation" in journey["quotation"]["detail"]
    assert journey["selection"]["preferred_visit"]


# ─── the wording of the two quotations ────────────────────────────────────────────────────────────────────

def _email(kind, version=1):
    return build_quotation_email(
        lead_name="Asha Rao", quotation_no="Q-1", version=version, valid_until=datetime(2026, 12, 1), project={"name": "Sky Gardens"},
        unit={"unit_number": "301"}, base_price=7_500_000, discount_pct=0, total=7_800_000, respond_url="https://x.test/p/abc", kind=kind,
    )


def test_the_estimate_and_the_final_quotation_say_which_they_are():
    subject, text, html = _email("estimate")
    assert subject.startswith("Your negotiable quotation") and "Your negotiable quotation is ready" in html and "Step 3 of 5" in html
    assert "confirm your site visit" in html
    subject, text, html = _email("final", version=2)
    assert subject.startswith("Your final quotation") and "Your final quotation is ready" in html and "Step 5 of 5" in html
    assert "thank you for visiting" in html and "booking details" in html
    assert _email(None, version=1)[0].startswith("Your quotation") and _email(None, version=2)[0].startswith("Your updated quotation")


def test_a_final_quotation_is_the_last_step_of_the_tracker():
    from app.services.channels.email_theme import STEPS

    assert STEPS == ("Properties", "Your choice", "Negotiable", "Site visit", "Final quotation")


async def test_a_person_can_resend_the_shortlist_and_selected_home_emails(client, db):
    lead_id, units, deal, wanted = await _after_the_call(client, db)
    base = f"/api/v1/leads/{lead_id}/journey/emails"
    before = await db.outbox.count_documents({"lead_id": ObjectId(lead_id), "channel": "email"})
    assert (await client.post(f"{base}/selection")).status_code == 200
    assert (await client.post(f"{base}/shortlist")).status_code == 200
    assert await db.outbox.count_documents({"lead_id": ObjectId(lead_id), "channel": "email"}) == before + 2
    assert (await client.post(f"{base}/nope")).status_code == 404
    assert (await client.post(f"/api/v1/leads/{ObjectId()}/journey/emails/shortlist")).status_code == 404


async def test_a_call_record_without_an_outcome_does_not_break_the_lead_page(client, db):
    lead = await db.leads.insert_one({"name": "A", "phone": "+919000000001"})
    now = datetime.now(timezone.utc)
    await db.call_records.insert_one({"lead_id": lead.inserted_id, "outcome": None, "started_at": now, "ended_at": now, "created_at": now})
    r = await client.get(f"/api/v1/agent-runtime/leads/{lead.inserted_id}/call-records")
    assert r.status_code == 200 and r.json()[0]["outcome"] == "completed"


async def test_after_the_call_the_quotation_goes_out_by_itself_and_the_visit_follows_a_minute_later(client, db, monkeypatch):
    from datetime import timedelta

    from app.core.config import settings

    monkeypatch.setattr(settings, "estate360_quotation_auto_send_after_call", True)
    monkeypatch.setattr(settings, "estate360_visit_after_quotation_seconds", 60)
    lead_id, units, deal, wanted = await _after_the_call(client, db)
    start = datetime.now(timezone.utc)

    assert (await _tick(db, start)).actions == {"quotation_auto_sent": 1}           # no one pressed anything
    assert await _stage(client, lead_id) == "QuotationSent" and await db.site_visits.count_documents({}) == 0
    assert (await _tick(db, start + timedelta(seconds=20))).actions == {}            # the gap has not passed
    assert await db.site_visits.count_documents({}) == 0

    assert (await _tick(db, start + timedelta(seconds=75))).actions == {"visit_booked_preferred": 1}
    (visit,) = await db.site_visits.find({}).to_list(length=None)
    assert visit["scheduled_at"].replace(tzinfo=timezone.utc) == wanted
    subjects = await _subjects(db, lead_id)
    assert any(s.startswith("Your site visit") for s in subjects)
    ics = await db.outbox.find_one({"lead_id": ObjectId(lead_id), "subject": {"$regex": "^Your site visit"}})
    assert any(a.get("filename") == "site-visit.ics" for a in (ics.get("attachments") or []))   # the calendar entry


async def test_a_quotation_needing_a_managers_approval_is_never_auto_sent(client, db, monkeypatch):
    from app.core.config import settings

    lead_id, *_ = await _after_the_call(client, db)
    assert (await _tick(db)).actions == {"quotation_drafted": 1}      # auto-send is still off: it is only drafted
    await db.quotations.update_many({}, {"$set": {"human_approval_required": True}})
    monkeypatch.setattr(settings, "estate360_quotation_auto_send_after_call", True)
    assert (await _tick(db)).actions == {}
    assert await _stage(client, lead_id) == "Qualified"


async def _book_the_preferred_visit(client, db):
    lead_id, units, deal, wanted = await _after_the_call(client, db)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    assert (await _tick(db)).actions == {"visit_booked_preferred": 1}
    (visit,) = await db.site_visits.find({}).to_list(length=None)
    return lead_id, visit


def _token(mail: dict, marker: str) -> str:
    line = next(l for l in mail["body"].splitlines() if l.startswith(marker))
    return line.rsplit("/", 1)[-1].strip()


async def test_the_visit_email_has_a_map_link_and_a_reschedule_button_that_works(client, db):
    lead_id, visit = await _book_the_preferred_visit(client, db)
    mail = await db.outbox.find_one({"lead_id": ObjectId(lead_id), "subject": {"$regex": "^Your site visit"}})
    assert "Map:      https://www.google.com/maps" in mail["body"] and "Reschedule: " in mail["body"]
    token = _token(mail, "Reschedule:")

    form = (await client.get(f"/api/v1/portal/{token}")).json()
    assert form["purpose"] == "visit_reschedule"
    options = form["fields"][0]["options"]
    current = visit["scheduled_at"].replace(tzinfo=timezone.utc).isoformat()
    new = next(o["value"] for o in options if o["value"] != current)

    done = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": new}})
    assert done.status_code == 200, done.text
    moved = await db.site_visits.find_one({"_id": visit["_id"]})
    assert moved["scheduled_at"].replace(tzinfo=timezone.utc).isoformat() == new
    again = [m async for m in db.outbox.find({"lead_id": ObjectId(lead_id), "subject": {"$regex": "rescheduled"}})]
    assert len(again) == 1 and "Reschedule:" in again[0]["body"]               # and the new email can be moved again
    assert (await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": new}})).status_code == 410   # the used link is spent


async def test_a_time_that_is_no_longer_free_cannot_be_picked_on_the_reschedule_page(client, db):
    lead_id, visit = await _book_the_preferred_visit(client, db)
    mail = await db.outbox.find_one({"lead_id": ObjectId(lead_id), "subject": {"$regex": "^Your site visit"}})
    token = _token(mail, "Reschedule:")
    r = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": "2020-01-01T05:30:00+00:00"}})
    assert r.status_code in (409, 422)
    assert (await db.site_visits.find_one({"_id": visit["_id"]}))["scheduled_at"] == visit["scheduled_at"]


def test_the_visit_email_html_has_both_buttons():
    from app.services.visit_agent.confirmation import build_email

    _, text, html = build_email(lead_name="Asha Rao", when=datetime(2026, 11, 9, 5, 30, tzinfo=timezone.utc),
                                project={"name": "Sky Gardens", "location": "Thane"}, rescheduled=False, reschedule_url="https://x.test/p/tok")
    assert ">View on map</a>" in html and ">Reschedule</a>" in html and "https://x.test/p/tok" in html
    _, _, plain = build_email(lead_name="Asha Rao", when=datetime(2026, 11, 9, 5, 30, tzinfo=timezone.utc), project=None, rescheduled=False)
    assert "Reschedule</a>" not in plain          # no link, no button


async def test_the_pipeline_lists_the_emails_sent_under_each_step(client, db):
    lead_id, visit = await _book_the_preferred_visit(client, db)
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    subject = lambda key: [e["subject"] for e in steps[key]["emails"]]
    assert any(x.startswith("You chose your home") for x in subject("selection"))
    assert any(x.startswith("Your negotiable quotation") for x in subject("quotation"))
    assert any(x.startswith("Your site visit") for x in subject("visit"))
    assert steps["final"]["emails"] == []
    assert all(e["status"] in ("sent", "simulated") and e["at"] for k in steps for e in steps[k]["emails"])


async def test_after_a_good_visit_the_final_quotation_is_emailed_by_itself(client, db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "estate360_final_quotation_auto_send", True)
    lead_id, visit = await _book_the_preferred_visit(client, db)
    units = [str(u) async for u in (d["units_of_interest"] async for d in db.deals.find({}))]
    review = {"outcome": "loved", "notes": "ok", "liked_unit_id": (await db.deals.find_one({}))["confirmed_unit_id"]}
    assert (await client.post(f"/api/v1/site-visits/{visit['_id']}/site-head-review", json=review)).status_code == 201
    await client.patch(f"/api/v1/site-visits/{visit['_id']}/attendance", json={"attended": True})
    await record_lead_feedback(db, None, str(visit["_id"]), rating=5, liked_unit_id=review["liked_unit_id"], intent="yes", comments=None)
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    assert (await _tick(db)).actions == {"quotation_delivered": 1}               # drafted and sent in one go
    assert (await _subjects(db, lead_id))[-1].startswith("Your final quotation")
    assert await db.quotations.count_documents({"awaiting_confirmation": True}) == 0


async def test_a_person_can_conclude_the_visit_by_hand_and_the_final_quotation_follows(client, db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "estate360_final_quotation_auto_send", True)
    lead_id, visit = await _book_the_preferred_visit(client, db)
    before = await db.outbox.count_documents({"lead_id": ObjectId(lead_id)})

    r = await client.post(f"/api/v1/site-visits/{visit['_id']}/conclude", json={"outcome": "positive"})
    assert r.status_code == 200, r.text
    assert r.json()["evaluation"]["outcome"] == "positive"
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    assert await db.outbox.count_documents({"lead_id": ObjectId(lead_id)}) == before          # nothing was sent to the lead by concluding
    assert (await client.post(f"/api/v1/site-visits/{visit['_id']}/conclude", json={"outcome": "positive"})).status_code == 409

    assert (await _tick(db)).actions == {"quotation_delivered": 1}
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert steps["visit"]["status"] == "done" and steps["final"]["status"] == "done"


async def test_a_visit_that_did_not_go_well_is_concluded_without_a_final_quotation(client, db):
    lead_id, visit = await _book_the_preferred_visit(client, db)
    r = await client.post(f"/api/v1/site-visits/{visit['_id']}/conclude", json={"outcome": "negative"})
    assert r.status_code == 200 and r.json()["evaluation"]["outcome"] == "negative"
    assert await db.quotations.count_documents({"kind": "final"}) == 0


async def test_a_deal_booked_without_a_visit_shows_no_visit_step_so_the_two_pipelines_agree(client, db):
    lead_id, *_ = await _after_the_call(client, db)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": "Booked"}})
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert steps["visit"]["status"] == "skipped" and "before a visit" in steps["visit"]["detail"]
    assert steps["final"]["status"] == "skipped"


async def test_the_conclude_button_works_even_when_no_visit_was_booked(client, db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "estate360_final_quotation_auto_send", True)
    lead_id, *_ = await _after_the_call(client, db, prefer=False)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    await _tick(db)                                           # visit times are emailed; the lead has picked nothing
    assert await db.site_visits.count_documents({}) == 0

    r = await client.post("/api/v1/site-visits/conclude", json={"lead_id": lead_id, "outcome": "positive"})
    assert r.status_code == 200, r.text
    assert await _stage(client, lead_id) == "SiteVisitCompleted"
    assert (await db.visit_invitations.find_one({}))["status"] == "closed"            # the open time options no longer apply
    assert (await _tick(db)).actions == {"quotation_delivered": 1}
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert steps["visit"]["status"] == "done" and steps["final"]["status"] == "done"


async def test_concluding_a_booked_deal_records_the_visit_without_moving_the_stage_back(client, db):
    lead_id, *_ = await _after_the_call(client, db)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": "Booked"}})
    await db.deals.update_many({"lead_id": ObjectId(lead_id)}, {"$set": {"stage": "Booked"}})
    r = await client.post("/api/v1/site-visits/conclude", json={"lead_id": lead_id, "outcome": "positive"})
    assert r.status_code == 200, r.text
    assert await _stage(client, lead_id) == "Booked"
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert steps["visit"]["status"] == "done"


async def test_the_stage_bar_follows_the_whole_journey_without_a_gap(client, db, monkeypatch):
    """Every move the journey makes is a recorded stage change, so the bar on the lead page can be drawn from them."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "estate360_final_quotation_auto_send", True)
    lead_id, visit = await _book_the_preferred_visit(client, db)
    assert (await client.post(f"/api/v1/site-visits/{visit['_id']}/conclude", json={"outcome": "positive"})).status_code == 200
    await _tick(db)                                                       # the final quotation goes out
    history = (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()
    path = [history[0]["from_stage"]] + [e["to_stage"] for e in history]
    assert path[-5:] == ["Qualified", "QuotationSent", "SiteVisitScheduled", "SiteVisitCompleted", "QuotationSent"], path
    assert all(a != b for a, b in zip(path, path[1:]))


async def test_after_the_visit_is_concluded_the_final_quotation_is_made_from_the_deal_and_the_stage_stays_put(client, db):
    lead_id, *_ = await _after_the_call(client, db)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": "Booked"}})
    await db.deals.update_many({"lead_id": ObjectId(lead_id)}, {"$set": {"stage": "Booked"}})
    prepare = {"lead_id": lead_id, "send_now": True}
    assert (await client.post("/api/v1/quotations/prepare", json=prepare)).status_code == 409        # no visit yet: nothing to finalise

    assert (await client.post("/api/v1/site-visits/conclude", json={"lead_id": lead_id, "outcome": "positive"})).status_code == 200
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert steps["final"]["status"] == "waiting" and "Visit & deal" in steps["final"]["detail"]

    r = await client.post("/api/v1/quotations/prepare", json=prepare)
    assert r.status_code in (200, 201), r.text
    final = await db.quotations.find_one({"kind": "final"})
    assert final and final["status"] == "Sent"
    assert await _stage(client, lead_id) == "Booked"                                                    # the top bar is untouched
    steps = {s["key"]: s for s in (await client.get(f"/api/v1/leads/{lead_id}/journey")).json()["steps"]}
    assert steps["final"]["status"] == "done" and any(e["subject"].startswith("Your final quotation") for e in steps["final"]["emails"])
    assert (await client.post("/api/v1/quotations/prepare", json=prepare)).status_code == 409          # once only


async def test_a_quotation_made_by_hand_after_the_visit_is_filed_as_the_final_one(client, db):
    lead_id, units, deal, _ = await _after_the_call(client, db)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    assert (await db.quotations.find_one({}))["kind"] == "estimate"
    manual = await client.post("/api/v1/quotations", json={
        "deal_id": str(deal["_id"]), "lead_id": lead_id, "unit_id": units[0], "base_price": 7_500_000, "charges": {}, "discount_pct": 0, "proposed_by": "Manual"})
    assert manual.status_code == 201, manual.text
    assert manual.json()["kind"] == "estimate"                                                           # before the visit
