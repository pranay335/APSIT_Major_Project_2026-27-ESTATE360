"""Fallback controls for a pipeline that breaks: correcting a lead's contact details (which un-sticks the shortlist),
a list that says who needs a person, the Inbox filtered to one lead, and a per-lead 'what is wrong and what do I press'."""
from datetime import datetime, timedelta, timezone

from bson import ObjectId

from tests.test_quotation_agent import client, db  # noqa: F401  (fixtures)
from tests.test_quote_first_journey import _choose_home_from_email
from tests.test_visit_agent import _qualified, _tick

NOW = datetime.now(timezone.utc)


async def _lead_doc(db, lead_id):
    return await db.leads.find_one({"_id": ObjectId(lead_id)})


async def _no_email_lead(client, **kw):
    """A Qualified lead with matched homes and email consent, but no email address on file."""
    return await _qualified(client, consent=("call", "email"), email=None, **kw)


def _codes(recovery):
    return [p["code"] for p in recovery["problems"]]


# ─── correcting contact details ────────────────────────────────────────────────────────────────────────────

async def test_a_wrong_email_can_be_fixed_and_the_change_is_in_the_leads_history(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="asha@exmaple.com")
    r = await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"email": "asha@example.com", "actor": "Priya"})
    assert r.status_code == 200 and r.json()["changed"] == ["email"] and r.json()["lead"]["email"] == "asha@example.com"
    events = (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()
    line = [e for e in events if e["reason"].startswith("Contact corrected")][-1]
    assert "asha@exmaple.com -> asha@example.com" in line["reason"] and line["actor"] == "Priya"


async def test_a_phone_is_normalised_and_bad_values_are_refused(client, db):
    lead_id, _ = await _qualified(client)
    ok = await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"phone": "98765 43210"})
    assert ok.status_code == 200 and ok.json()["lead"]["phone"] == "+919876543210"
    for body, word in (({"email": "not-an-email"}, "email"), ({"phone": "12345"}, "10 digits"), ({"name": "  "}, "name")):
        bad = await client.patch(f"/api/v1/leads/{lead_id}/contact", json=body)
        assert bad.status_code == 422 and word in bad.json()["detail"]["error"]["message"]
    assert (await client.patch(f"/api/v1/leads/{ObjectId()}/contact", json={"name": "X"})).status_code == 404


async def test_a_phone_or_email_that_belongs_to_another_lead_is_refused_and_names_them(client, db):
    first, _ = await _qualified(client, email="one@example.com")
    second, _ = await _qualified(client, email="two@example.com")
    other = await _lead_doc(db, first)
    clash_email = await client.patch(f"/api/v1/leads/{second}/contact", json={"email": "one@example.com"})
    assert clash_email.status_code == 409 and "email" in clash_email.json()["detail"]["error"]["message"] and other["name"] in clash_email.json()["detail"]["error"]["message"]
    clash_phone = await client.patch(f"/api/v1/leads/{second}/contact", json={"phone": other["phone"]})
    assert clash_phone.status_code == 409 and "phone number" in clash_phone.json()["detail"]["error"]["message"]
    assert (await _lead_doc(db, second))["email"] == "two@example.com"      # nothing changed


async def test_sending_the_same_details_changes_nothing(client, db):
    lead_id, _ = await _qualified(client, email="same@example.com")
    r = await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"email": "same@example.com"})
    assert r.status_code == 200 and r.json()["changed"] == [] and r.json()["shortlist_email"] is None


async def test_fixing_the_email_of_a_lead_who_never_got_the_shortlist_sends_it_exactly_once(client, db):
    lead_id, _ = await _no_email_lead(client, units=2)
    assert await db.outbox.count_documents({"lead_id": ObjectId(lead_id), "channel": "email"}) == 0   # nothing could go out

    r = await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"email": "asha@example.com"})
    assert r.json()["shortlist_email"] == "sent_matches"
    mails = [m async for m in db.outbox.find({"lead_id": ObjectId(lead_id), "related.purpose": "qualified_matches"})]
    assert len(mails) == 1 and mails[0]["to"] == "asha@example.com"

    again = await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"email": "asha2@example.com"})
    assert again.json()["shortlist_email"] == "skipped:already_sent"        # already delivered: never a second one
    assert await db.outbox.count_documents({"lead_id": ObjectId(lead_id), "related.purpose": "qualified_matches"}) == 1


async def test_correcting_only_the_name_does_not_touch_the_pipeline(client, db):
    lead_id, _ = await _no_email_lead(client)
    r = await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"name": "Asha R. Rao"})
    assert r.json()["changed"] == ["name"] and r.json()["shortlist_email"] is None


# ─── the lead list: who needs a person ─────────────────────────────────────────────────────────────────────

async def _ids(client, **params):
    return [l["id"] for l in (await client.get("/api/v1/leads", params=params)).json()]


async def test_the_list_says_who_has_an_open_inbox_item_and_can_filter_and_sort_by_it(client, db):
    quiet, _ = await _qualified(client, consent=("call", "email"), email="q@example.com")
    busy, _ = await _qualified(client, consent=("call", "email"), email="b@example.com")
    await db.escalations.insert_one({"type": "call_failed", "title": "Call failed", "reason": "x", "status": "open", "options": [],
                                     "lead_id": ObjectId(busy), "created_at": NOW})
    rows = {l["id"]: l for l in (await client.get("/api/v1/leads")).json()}
    assert rows[busy]["attention"]["open_items"] == 1 and rows[busy]["attention"]["top_item_type"] == "call_failed"
    assert rows[busy]["attention"]["needs_me"] is True and rows[quiet]["attention"]["needs_me"] is False

    assert await _ids(client, filter="needs_me") == [busy]
    ordered = await _ids(client, sort="attention")
    assert ordered.index(busy) < ordered.index(quiet)                      # the lead that needs someone comes first


async def test_the_list_flags_missing_emails_unchosen_homes_and_failed_calls(client, db):
    no_email, _ = await _no_email_lead(client, units=2)
    fine, units = await _qualified(client, consent=("call", "email"), email="f@example.com", units=2)
    failing, _ = await _qualified(client, consent=("call", "email"), email="c@example.com")
    deal = await db.deals.find_one({"lead_id": ObjectId(failing)})
    await db.property_calls.insert_one({"lead_id": ObjectId(failing), "deal_id": deal["_id"], "status": "fallback", "attempts": 3,
                                        "created_at": NOW, "last_call_at": NOW})

    assert await _ids(client, filter="no_email") == [no_email]
    assert failing in await _ids(client, filter="call_failed") and fine not in await _ids(client, filter="call_failed")
    assert {no_email, fine, failing} <= set(await _ids(client, filter="no_home"))
    row = {l["id"]: l for l in (await client.get("/api/v1/leads")).json()}[fine]["attention"]
    assert row["next_step"] == "Waiting for them to choose a home" and row["home_chosen"] is False and row["deal_stage"] == "Qualified"

    await _choose_home_from_email(client, db, fine)
    after = {l["id"]: l for l in (await client.get("/api/v1/leads")).json()}[fine]["attention"]
    assert after["home_chosen"] is True and after["next_step"] == "Draft the quotation"
    assert fine not in await _ids(client, filter="no_home")


async def test_an_unknown_filter_is_ignored_and_the_limit_is_honoured(client, db):
    for _ in range(3):
        await _qualified(client)
    assert len(await _ids(client, filter="nonsense")) == 3
    assert len(await _ids(client, limit=2)) == 2


async def test_the_inbox_can_be_read_for_one_lead(client, db):
    a, _ = await _qualified(client)
    b, _ = await _qualified(client)
    for lead in (a, b, b):
        await db.escalations.insert_one({"type": "call_failed", "title": "t", "reason": "r", "status": "open", "options": [],
                                         "lead_id": ObjectId(lead), "created_at": NOW})
    assert len((await client.get("/api/v1/inbox", params={"lead_id": a})).json()) == 1
    assert len((await client.get("/api/v1/inbox", params={"lead_id": b})).json()) == 2
    assert (await client.get("/api/v1/inbox", params={"lead_id": "nope"})).json() == []


# ─── what is wrong with this lead, and what to press ──────────────────────────────────────────────────────

async def _recovery(client, lead_id):
    r = await client.get(f"/api/v1/leads/{lead_id}/recovery")
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_lead_with_nothing_wrong_reports_healthy_and_unknown_leads_are_404(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="ok@example.com")
    assert (await _recovery(client, lead_id))["healthy"] is True
    assert (await client.get(f"/api/v1/leads/{ObjectId()}/recovery")).status_code == 404
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": "Lost"}})
    assert (await _recovery(client, lead_id))["healthy"] is True            # a closed lead needs nothing


async def test_no_email_is_the_first_problem_and_its_fix_is_the_contact_form(client, db):
    lead_id, _ = await _no_email_lead(client)
    rec = await _recovery(client, lead_id)
    assert rec["healthy"] is False and rec["problems"][0]["code"] == "no_email" and rec["problems"][0]["severity"] == "danger"
    assert [f["key"] for f in rec["problems"][0]["fixes"]] == ["edit_contact"]
    assert rec["problems"][0]["fixes"][0]["kind"] == "dialog" and rec["problems"][0]["fixes"][0]["confirm"] is False

    await client.patch(f"/api/v1/leads/{lead_id}/contact", json={"email": "asha@example.com"})
    assert "no_email" not in _codes(await _recovery(client, lead_id))        # fixed: the problem is gone


async def test_a_blocked_message_says_why_and_never_offers_to_grant_consent_for_the_lead(client, db):
    lead_id, _ = await _qualified(client, consent=("call",), email="a@example.com")     # no email consent
    await db.outbox.insert_one({"lead_id": ObjectId(lead_id), "channel": "email", "status": "blocked", "subject": "Shortlist",
                                "error": "Governance blocked it — consent_check: No consent on this channel.",
                                "related": {"purpose": "qualified_matches"}, "created_at": NOW})
    rec = await _recovery(client, lead_id)
    problem = next(p for p in rec["problems"] if p["code"] == "consent_missing_email")
    assert "Switch consent on only if the lead agreed" in problem["detail"]
    assert [(f["kind"], f["anchor"]) for f in problem["fixes"]] == [("anchor", "#consent")]    # a pointer, not a one-click grant
    assert all(f["method"] != "PATCH" for f in problem["fixes"])


async def test_a_message_that_was_blocked_and_then_delivered_is_not_a_problem(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="a@example.com")
    base = {"lead_id": ObjectId(lead_id), "channel": "email", "subject": "Shortlist", "related": {"purpose": "qualified_matches"}}
    await db.outbox.insert_one({**base, "status": "blocked", "error": "consent", "created_at": NOW - timedelta(hours=2)})
    await db.outbox.insert_one({**base, "status": "sent", "created_at": NOW})
    assert not [c for c in _codes(await _recovery(client, lead_id)) if c.startswith("consent_missing")]


async def test_a_quotation_waiting_for_a_person_offers_confirm_and_send_with_a_warning(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="a@example.com", units=2)
    await _choose_home_from_email(client, db, lead_id)
    await _tick(db)                                                          # the quotation is drafted and held
    problem = next(p for p in (await _recovery(client, lead_id))["problems"] if p["code"] == "quotation_awaiting_confirmation")
    fix = problem["fixes"][0]
    assert fix["method"] == "POST" and fix["route"].startswith("/quotations/") and fix["route"].endswith("/confirm")
    assert fix["confirm"] is True and "sends the quotation PDF" in fix["confirm_text"]


async def test_a_call_that_never_reported_back_offers_to_ring_again_with_a_warning(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="a@example.com")
    deal = await db.deals.find_one({"lead_id": ObjectId(lead_id)})
    await db.property_calls.insert_one({"lead_id": ObjectId(lead_id), "deal_id": deal["_id"], "status": "calling", "attempts": 1,
                                        "last_call_at": NOW - timedelta(hours=2), "outcome": None, "created_at": NOW - timedelta(hours=2)})
    problem = next(p for p in (await _recovery(client, lead_id))["problems"] if p["code"] == "call_stalled")
    ring = problem["fixes"][0]
    assert ring["route"] == f"/voice/leads/{lead_id}/confirmation-call" and ring["confirm"] is True and "places a phone call" in ring["confirm_text"]


async def test_a_lead_who_has_not_chosen_after_a_day_offers_to_confirm_the_top_match_for_them(client, db):
    lead_id, units = await _qualified(client, consent=("call", "email"), email="a@example.com", units=2)
    assert "choice_overdue" not in _codes(await _recovery(client, lead_id))           # just emailed: give them time
    await db.outbox.update_many({"lead_id": ObjectId(lead_id), "related.purpose": "qualified_matches"},
                                {"$set": {"created_at": NOW - timedelta(days=2)}})
    problem = next(p for p in (await _recovery(client, lead_id))["problems"] if p["code"] == "choice_overdue")
    keys = {f["key"]: f for f in problem["fixes"]}
    assert keys["confirm_top_home"]["route"].endswith("/confirm-unit") and keys["confirm_top_home"]["confirm"] is True
    assert keys["ring_now"]["confirm"] is True and problem["severity"] == "info"


async def test_open_inbox_items_and_the_problems_are_listed_most_urgent_first(client, db):
    lead_id, _ = await _no_email_lead(client)
    await db.escalations.insert_one({"type": "deal_stalled", "title": "Gone quiet", "reason": "r", "status": "open", "options": [],
                                     "lead_id": ObjectId(lead_id), "created_at": NOW})
    rec = await _recovery(client, lead_id)
    order = [p["severity"] for p in rec["problems"]]
    assert order == sorted(order, key=["danger", "warning", "info"].index) and rec["problems"][0]["code"] == "no_email"
    inbox = next(p for p in rec["problems"] if p["code"] == "open_inbox")
    assert "Gone quiet" in inbox["detail"] and inbox["fixes"][0]["route"] == "/inbox"


async def test_an_early_lead_nobody_has_reached_for_days_offers_to_call_or_qualify_by_hand(client, db):
    lead_id, _ = await _qualified(client)
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.stage": "Contacted",
                                                                  "customer_state.last_interaction_at": NOW - timedelta(days=4)}})
    problem = next(p for p in (await _recovery(client, lead_id))["problems"] if p["code"] == "not_qualified")
    fixes = {f["key"]: f for f in problem["fixes"]}
    assert "No contact for 4 days" in problem["detail"]
    assert fixes["call_again"]["route"] == f"/voice/leads/{lead_id}/call" and fixes["call_again"]["confirm"] is True
    assert fixes["qualify_manually"]["route"].endswith("/qualify-manually") and "Use it only if you have already confirmed" in fixes["qualify_manually"]["confirm_text"]
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"customer_state.last_interaction_at": NOW}})
    assert "not_qualified" not in _codes(await _recovery(client, lead_id))          # recently contacted: leave it alone
