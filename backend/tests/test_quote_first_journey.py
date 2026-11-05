"""The buying journey as the lead lives it: shortlist email -> they choose a home -> the home is quoted ->
only then is a site visit offered. Real routes and the real scheduler, no network."""
import re
from datetime import datetime, timedelta, timezone

from bson import ObjectId

from tests.test_quotation_agent import _confirm, _quotes, client, db  # noqa: F401  (fixtures + helpers)
from tests.test_visit_agent import _last_token, _qualified, _stage, _tick

UTC = timezone.utc


async def _mails(db, lead_id, purpose=None):
    query = {"lead_id": ObjectId(lead_id), "channel": "email"}
    if purpose:
        query["related.purpose"] = purpose
    return [m async for m in db.outbox.find(query).sort("created_at", 1)]


async def _choose_home_from_email(client, db, lead_id):
    """Act as the lead: open the shortlist email's first 'Select this property' link and confirm it."""
    [shortlist] = await _mails(db, lead_id, "qualified_matches")
    token = re.search(r"Select this property: \S*?/p/([\w-]+)", shortlist["body"]).group(1)
    resp = await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {}})
    assert resp.status_code == 200, resp.text


async def test_the_visit_waits_for_the_lead_to_choose_and_for_the_quotation(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="asha@example.com", units=2)
    assert len(await _mails(db, lead_id, "qualified_matches")) == 1  # step 1: the shortlist email went out

    # Nothing is offered while the lead is still choosing.
    await _tick(db)
    assert await db.visit_invitations.count_documents({}) == 0 and await _quotes(client, lead_id) == []
    assert await _stage(client, lead_id) == "Qualified"

    # Step 2: they choose a home -> a written confirmation of the choice.
    await _choose_home_from_email(client, db, lead_id)
    [chosen] = await _mails(db, lead_id, "property_selected")
    assert chosen["subject"].startswith("You chose your home") and chosen["has_html"]

    # Step 3: the chosen home is quoted, held for a person to confirm. Still no visit.
    summary = await _tick(db)
    assert summary.actions == {"quotation_drafted": 1}
    assert await db.visit_invitations.count_documents({}) == 0
    assert await _stage(client, lead_id) == "Qualified"
    assert (await _tick(db)).actions == {}  # waiting for the person, not nagging

    assert (await _confirm(client, lead_id)).status_code == 200
    assert await _stage(client, lead_id) == "QuotationSent"
    [quote_mail] = [m for m in await _mails(db, lead_id) if m["subject"].startswith("Your negotiable quotation")]
    assert quote_mail["has_html"]

    # Step 4: now, and only now, the visit is offered.
    assert (await _tick(db)).actions == {"visit_invited": 1}
    [invitation] = [m for m in await _mails(db, lead_id) if "Choose your time" in m["body"]]
    assert invitation["has_html"]
    assert (await _tick(db)).actions.get("visit_invited") is None  # offered once


async def test_booking_the_visit_after_the_quotation_moves_the_deal_on(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="asha@example.com", units=2)
    await _choose_home_from_email(client, db, lead_id)
    await _tick(db)
    assert (await _confirm(client, lead_id)).status_code == 200
    await _tick(db)  # the visit invitation goes out

    token = await _last_token(client, lead_id)
    form = (await client.get(f"/api/v1/portal/{token}")).json()
    slot = form["fields"][0]["options"][0]["value"]
    assert (await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {"slot": slot}})).status_code == 200
    assert await _stage(client, lead_id) == "SiteVisitScheduled"
    assert any(m["subject"].startswith("Your site visit") for m in await _mails(db, lead_id))  # step 4 confirmation


async def test_without_a_shortlist_email_the_visit_is_offered_straight_away(client, db):
    """A lead with no email never got step 1, so the classic path (invite by their own channel) is unchanged."""
    lead_id, _ = await _qualified(client)
    assert (await _tick(db)).actions == {"visit_invited": 1}


async def test_a_lead_who_never_chooses_is_offered_the_visit_after_the_wait(client, db):
    lead_id, _ = await _qualified(client, consent=("call", "email"), email="asha@example.com", units=2)
    await _tick(db)
    assert await db.visit_invitations.count_documents({}) == 0
    later = datetime.now(UTC) + timedelta(days=4)
    assert (await _tick(db, now=later)).actions == {"visit_invited": 1}
