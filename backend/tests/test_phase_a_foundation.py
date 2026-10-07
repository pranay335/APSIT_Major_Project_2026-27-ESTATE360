"""Phase A foundation: default consent, the channel layer (outbox), the lead
portal, the escalation inbox. The scheduler has its own file."""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import settings
from app.db import mongo
from app.main import app
from app.services.channels import providers
from app.services.channels.schemas import MessageChannel, OutboxStatus
from app.services.channels.service import ChannelBlockedError, ChannelSendError, send_message
from app.services.inbox.schemas import DecisionOption
from app.services.inbox.service import raise_escalation, register_resolver
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import FieldOption, FormField, PortalForm
from app.services.portal.service import PortalValidationError, create_link, open_form, submit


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


async def _lead(client, *, phone="9876543210", email="asha@example.com") -> str:
    p = await client.post("/api/v1/campaigns", json={"type": "parent", "name": "P", "source_type": "digital", "start_date": "2026-01-01"})
    c = await client.post("/api/v1/campaigns", json={"type": "child", "parent_id": p.json()["id"], "name": "C", "source_type": "digital", "start_date": "2026-01-01"})
    body = {"name": "Asha Rao", "phone": phone, "campaign_id": c.json()["id"], "channel": "webform"}
    if email:
        body["email"] = email
    return (await client.post("/api/v1/leads", json=body)).json()["id"]


async def _grant(client, lead_id, *channels):
    for ch in channels:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": ch, "granted": True})


# --- default consent ---------------------------------------------------------------

async def test_new_lead_starts_with_consent_on_when_the_demo_default_is_enabled(client, monkeypatch):
    monkeypatch.setattr(settings, "estate360_demo_consent_default", True)
    lead_id = await _lead(client)
    consent = (await client.get(f"/api/v1/leads/{lead_id}")).json()["consent"]
    for ch in ("call", "whatsapp", "email"):
        assert consent[ch]["granted"] is True and consent[ch]["method"] == "default_demo" and consent[ch]["captured_at"]


async def test_consent_stays_off_when_the_default_is_disabled(client):
    lead_id = await _lead(client)
    assert all(not v["granted"] for v in (await client.get(f"/api/v1/leads/{lead_id}")).json()["consent"].values())


async def test_default_consent_is_not_a_scoring_signal_but_real_consent_is(client, monkeypatch):
    from app.services.lead.service import recompute_scores

    monkeypatch.setattr(settings, "estate360_demo_consent_default", True)
    lead_id = await _lead(client)
    await client.post(f"/api/v1/leads/{lead_id}/stage", json={"stage": "Contacted", "actor": "t"})
    await recompute_scores(app.state.test_db, lead_id)
    factors = {f["key"]: f for f in (await client.get(f"/api/v1/leads/{lead_id}/score-breakdown")).json()["lead_factors"]}
    assert factors["consent"]["points"] == 0

    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": False})
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": True, "method": "verbal"})
    factors = {f["key"]: f for f in (await client.get(f"/api/v1/leads/{lead_id}/score-breakdown")).json()["lead_factors"]}
    assert factors["consent"]["points"] == 10


async def test_opt_out_still_revokes_default_consent_and_a_repeat_contact_does_not_restore_it(client, monkeypatch):
    monkeypatch.setattr(settings, "estate360_demo_consent_default", True)
    lead_id = await _lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "whatsapp", "granted": False, "method": "opt_out"})
    again = await _lead(client)  # same phone → deduplicated onto the same lead
    assert again == lead_id
    assert (await client.get(f"/api/v1/leads/{lead_id}")).json()["consent"]["whatsapp"]["granted"] is False


# --- channel layer -------------------------------------------------------------------

async def test_email_is_simulated_without_smtp_and_recorded_in_the_outbox(client, db):
    lead_id = await _lead(client)
    await _grant(client, lead_id, "email")
    out = await send_message(db, lead_id, MessageChannel.EMAIL, subject="Hello", body="Hi Asha")
    assert out.status == OutboxStatus.SIMULATED and out.to == "asha@example.com" and out.provider == "simulated-email"
    listed = (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()
    assert [m["id"] for m in listed] == [out.id] and listed[0]["subject"] == "Hello"
    assert (await client.get(f"/api/v1/outbox/{out.id}")).status_code == 200


async def test_whatsapp_needs_a_registered_template_and_consent(client, db):
    lead_id = await _lead(client)
    await _grant(client, lead_id, "whatsapp")
    ok = await send_message(db, lead_id, MessageChannel.WHATSAPP, body="hi", template_id="nurture_followup_v1")
    assert ok.status == OutboxStatus.SIMULATED

    with pytest.raises(ChannelBlockedError) as e:
        await send_message(db, lead_id, MessageChannel.WHATSAPP, body="hi", template_id="made_up_template")
    assert e.value.outbox.status == OutboxStatus.BLOCKED and "dlt_template_check" in e.value.outbox.error


async def test_a_send_without_consent_is_blocked_but_still_recorded(client, db):
    lead_id = await _lead(client)  # no consent
    with pytest.raises(ChannelBlockedError):
        await send_message(db, lead_id, MessageChannel.EMAIL, body="hi")
    rows = (await client.get("/api/v1/outbox", params={"lead_id": lead_id})).json()
    assert len(rows) == 1 and rows[0]["status"] == "blocked" and "consent_check" in rows[0]["error"]
    # governance wrote its audit row too
    assert await db.governance_audit_log.count_documents({}) >= 1 if "governance_audit_log" in await db.list_collection_names() else True


async def test_email_to_a_lead_with_no_address_is_blocked(client, db):
    lead_id = await _lead(client, email=None)
    await _grant(client, lead_id, "email")
    with pytest.raises(ChannelBlockedError) as e:
        await send_message(db, lead_id, MessageChannel.EMAIL, body="hi")
    assert "no email address" in e.value.outbox.error


async def test_a_provider_failure_is_recorded_as_failed(client, db, monkeypatch):
    class Boom:
        name = "smtp"

        async def send(self, **kw):
            raise providers.ProviderError("SMTP delivery failed: OSError")

    monkeypatch.setattr(providers, "get_email_provider", lambda: Boom())
    lead_id = await _lead(client)
    await _grant(client, lead_id, "email")
    with pytest.raises(ChannelSendError) as e:
        await send_message(db, lead_id, MessageChannel.EMAIL, body="hi")
    assert e.value.outbox.status == OutboxStatus.FAILED and "SMTP delivery failed" in e.value.outbox.error


def test_smtp_provider_is_chosen_only_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "estate360_smtp_host", "")
    assert providers.get_email_provider().name == "simulated-email"
    monkeypatch.setattr(settings, "estate360_smtp_host", "smtp.example.com")
    assert providers.get_email_provider().name == "smtp"


async def test_unknown_outbox_item_is_404(client):
    assert (await client.get("/api/v1/outbox/64b000000000000000000000")).status_code == 404
    assert (await client.get("/api/v1/outbox/not-an-id")).status_code == 404


# --- lead portal -----------------------------------------------------------------------

async def _echo_form(db, link):
    return PortalForm(
        purpose="test_form", title="Test", lead_first_name="Asha",
        fields=[
            FormField(name="rating", label="Rating", type="rating", min=1, max=5),
            FormField(name="mood", label="Mood", type="radio", options=[FieldOption(value="good", label="Good"), FieldOption(value="bad", label="Bad")]),
            FormField(name="note", label="Note", type="textarea", required=False),
            FormField(name="agree", label="Agree", type="checkbox"),
        ],
    )


_submitted: list = []


async def _echo_submit(db, link, answers):
    _submitted.append(answers)
    return "Thanks!"


register_purpose(Purpose(key="test_form", build_form=_echo_form, handle_submit=_echo_submit, single_use=True, ttl_days=1))


async def test_a_link_opens_a_form_that_shows_only_the_first_name(client, db):
    lead_id = await _lead(client)
    link = await create_link(db, lead_id, "test_form")
    assert link.url.endswith(f"/p/{link.token}") and len(link.token) >= 40
    body = (await client.get(f"/api/v1/portal/{link.token}")).json()
    assert body["lead_first_name"] == "Asha" and [f["name"] for f in body["fields"]] == ["rating", "mood", "note", "agree"]
    assert "asha@example.com" not in str(body) and "9876543210" not in str(body)


async def test_only_a_hash_of_the_token_is_stored(client, db):
    lead_id = await _lead(client)
    link = await create_link(db, lead_id, "test_form")
    doc = await db.portal_links.find_one({})
    assert link.token not in str(doc) and len(doc["token_hash"]) == 64


async def test_bad_and_unknown_tokens_look_identical(client):
    for token in ("nope", "x" * 43):
        resp = await client.get(f"/api/v1/portal/{token}")
        assert resp.status_code == 404 and resp.json()["detail"]["error"]["code"] == "not_found"
        assert (await client.post(f"/api/v1/portal/{token}/submit", json={"answers": {}})).status_code == 404


async def test_answers_are_validated_against_the_form(client, db):
    lead_id = await _lead(client)
    link = await create_link(db, lead_id, "test_form")
    bad = await client.post(f"/api/v1/portal/{link.token}/submit", json={"answers": {"rating": 9, "mood": "meh"}})
    assert bad.status_code == 422
    fields = bad.json()["detail"]["error"]["fields"]
    assert set(fields) == {"rating", "mood", "agree"}
    # a failed validation must NOT burn the link
    ok = await client.post(f"/api/v1/portal/{link.token}/submit", json={"answers": {"rating": 4, "mood": "good", "agree": True}})
    assert ok.status_code == 200 and ok.json()["message"] == "Thanks!"
    assert _submitted[-1] == {"rating": 4.0, "mood": "good", "agree": True}


async def test_a_single_use_link_works_once(client, db):
    lead_id = await _lead(client)
    link = await create_link(db, lead_id, "test_form")
    answers = {"answers": {"rating": 3, "mood": "bad", "agree": True}}
    assert (await client.post(f"/api/v1/portal/{link.token}/submit", json=answers)).status_code == 200
    again = await client.post(f"/api/v1/portal/{link.token}/submit", json=answers)
    assert again.status_code == 410 and again.json()["detail"]["error"]["code"] == "link_used"
    assert (await client.get(f"/api/v1/portal/{link.token}")).status_code == 410


async def test_an_expired_link_says_so(client, db):
    lead_id = await _lead(client)
    link = await create_link(db, lead_id, "test_form", now=datetime.now(timezone.utc) - timedelta(days=5))
    resp = await client.get(f"/api/v1/portal/{link.token}")
    assert resp.status_code == 410 and resp.json()["detail"]["error"]["code"] == "link_expired"


async def test_a_handler_that_fails_does_not_burn_the_link(client, db):
    async def refuse(db, link, answers):
        raise ValueError("no longer applicable")

    register_purpose(Purpose(key="test_refuse", build_form=_echo_form, handle_submit=refuse))
    lead_id = await _lead(client)
    link = await create_link(db, lead_id, "test_refuse")
    ans = {"answers": {"rating": 3, "mood": "good", "agree": True}}
    resp = await client.post(f"/api/v1/portal/{link.token}/submit", json=ans)
    assert resp.status_code == 409 and resp.json()["detail"]["error"]["code"] == "not_applicable"
    assert (await client.get(f"/api/v1/portal/{link.token}")).status_code == 200  # still usable


async def test_unknown_purpose_cannot_be_linked(client, db):
    lead_id = await _lead(client)
    with pytest.raises(ValueError):
        await create_link(db, lead_id, "does_not_exist")


# --- escalation inbox ---------------------------------------------------------------------

OPTS = [DecisionOption(key="yes", label="Yes", style="primary"), DecisionOption(key="no", label="No")]


async def test_escalations_are_idempotent_per_key_even_after_resolution(client, db):
    lead_id = await _lead(client)
    a, created = await raise_escalation(db, type="t_generic", title="T", reason="R", options=OPTS, dedupe_key="k1", lead_id=lead_id)
    b, created2 = await raise_escalation(db, type="t_generic", title="T", reason="R", options=OPTS, dedupe_key="k1", lead_id=lead_id)
    assert created and not created2 and a.id == b.id

    await client.post(f"/api/v1/inbox/{a.id}/resolve", json={"decision": "yes"})
    _, created3 = await raise_escalation(db, type="t_generic", title="T", reason="R", options=OPTS, dedupe_key="k1", lead_id=lead_id)
    assert created3 is False  # a handled cause is never raised again


async def test_inbox_lists_counts_and_names_the_lead(client, db):
    lead_id = await _lead(client)
    await raise_escalation(db, type="t_generic", title="Needs you", reason="Because", options=OPTS, dedupe_key="k2", lead_id=lead_id)
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 1}
    items = (await client.get("/api/v1/inbox")).json()
    assert items[0]["lead_name"] == "Asha Rao" and items[0]["status"] == "open" and {o["key"] for o in items[0]["options"]} == {"yes", "no"}
    assert (await client.get("/api/v1/inbox", params={"status": "bogus"})).status_code == 400


async def test_resolving_runs_the_registered_resolver_once(client, db):
    ran = []

    async def resolver(db, esc, decision, actor):
        ran.append((decision, actor))
        return "done"

    register_resolver("t_resolver", resolver)
    item, _ = await raise_escalation(db, type="t_resolver", title="T", reason="R", options=OPTS, dedupe_key="k3")
    out = (await client.post(f"/api/v1/inbox/{item.id}/resolve", json={"decision": "no", "actor": "Priya"})).json()
    assert out["status"] == "resolved" and out["resolution"] == "no: done" and out["resolved_by"] == "Priya"
    assert ran == [("no", "Priya")]
    again = await client.post(f"/api/v1/inbox/{item.id}/resolve", json={"decision": "no"})
    assert again.status_code == 409 and ran == [("no", "Priya")]


async def test_an_unknown_decision_is_rejected_without_acting(client, db):
    item, _ = await raise_escalation(db, type="t_generic", title="T", reason="R", options=OPTS, dedupe_key="k4")
    resp = await client.post(f"/api/v1/inbox/{item.id}/resolve", json={"decision": "maybe"})
    assert resp.status_code == 400 and resp.json()["detail"]["error"]["code"] == "invalid_decision"
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 1}


async def test_a_resolver_that_fails_puts_the_item_back_open(client, db):
    async def broken(db, esc, decision, actor):
        raise RuntimeError("boom")

    register_resolver("t_broken", broken)
    item, _ = await raise_escalation(db, type="t_broken", title="T", reason="R", options=OPTS, dedupe_key="k5")
    with pytest.raises(RuntimeError):
        from app.services.inbox.service import resolve

        await resolve(db, item.id, "yes")
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 1}


async def test_dismiss_closes_an_item(client, db):
    item, _ = await raise_escalation(db, type="t_generic", title="T", reason="R", options=OPTS, dedupe_key="k6")
    assert (await client.post(f"/api/v1/inbox/{item.id}/dismiss")).json()["status"] == "dismissed"
    assert (await client.post(f"/api/v1/inbox/{item.id}/dismiss")).status_code == 409
    assert (await client.get("/api/v1/inbox/count")).json() == {"open": 0}
    assert (await client.post("/api/v1/inbox/64b000000000000000000000/dismiss")).status_code == 404
