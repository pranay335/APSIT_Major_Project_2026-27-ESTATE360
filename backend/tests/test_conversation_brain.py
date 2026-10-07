"""Conversation Brain — through the real FastAPI routes with a scripted fake
LLM injected via the `get_llm` dependency (no network). Same client fixture
pattern as the other API smoke tests.
"""
import pytest
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.db import mongo
from app.main import app
from app.services.conversation.schemas import ExtractedPreferences, TurnAnalysis
from app.services.llm.client import LLMError, _extract_json, get_llm


class FakeLLM:
    """Returns queued replies in order; an Exception in the queue is raised."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    async def complete_json(self, messages):
        self.calls.append(messages)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _turn(reply="Noted.", *, interest="unknown", complete=False, stop=False, extracted=None, summary="s"):
    return {
        "reply": reply,
        "extracted": extracted or {},
        "interest": interest,
        "wants_stop": stop,
        "conversation_complete": complete,
        "summary": summary,
    }


@pytest.fixture
async def client():
    test_db = AsyncMongoMockClient()["estate360_test"]
    app.dependency_overrides[mongo.get_db] = lambda: test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


def _use_llm(llm):
    app.dependency_overrides[get_llm] = lambda: llm


async def _make_lead(client, *, consent=True) -> str:
    parent = await client.post("/api/v1/campaigns", json={
        "type": "parent", "name": "Digital Media", "source_type": "digital", "start_date": "2026-01-01",
    })
    child = await client.post("/api/v1/campaigns", json={
        "type": "child", "parent_id": parent.json()["id"], "name": "Instagram Ads",
        "source_type": "digital", "start_date": "2026-01-01",
    })
    lead = await client.post("/api/v1/leads", json={
        "name": "Rahul Sharma", "phone": "9876543210", "campaign_id": child.json()["id"], "channel": "webform",
    })
    lead_id = lead.json()["id"]
    if consent:
        await client.patch(f"/api/v1/leads/{lead_id}/consent", json={"channel": "call", "granted": True})
    return lead_id


async def _start(client, lead_id):
    resp = await client.post("/api/v1/conversations", json={"lead_id": lead_id})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _lead(client, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}")).json()


# --- start / governance ---------------------------------------------------

async def test_start_is_blocked_by_governance_without_consent(client):
    lead_id = await _make_lead(client, consent=False)
    resp = await client.post("/api/v1/conversations", json={"lead_id": lead_id})
    assert resp.status_code == 423
    assert resp.json()["detail"]["error"]["code"] == "governance_blocked"


async def test_start_opens_with_fixed_ai_and_recording_disclosure(client):
    lead_id = await _make_lead(client)
    resp = await client.post("/api/v1/conversations", json={"lead_id": lead_id})
    body = resp.json()
    opening = body["turns"][0]
    assert opening["role"] == "agent"
    assert "AI assistant" in opening["text"] and "recorded" in opening["text"]
    assert "Rahul" in opening["text"] and "Instagram Ads" in opening["text"]
    assert body["status"] == "active" and body["governance_decision"] == "Allowed"


async def test_second_active_conversation_is_rejected(client):
    lead_id = await _make_lead(client)
    await _start(client, lead_id)
    again = await client.post("/api/v1/conversations", json={"lead_id": lead_id})
    assert again.status_code == 409


async def test_lead_already_past_qualification_is_not_eligible(client):
    lead_id = await _make_lead(client)
    llm = FakeLLM(_turn(interest="interested", complete=True, extracted={"configuration_preference": "2BHK"}))
    _use_llm(llm)
    conv = await _start(client, lead_id)
    await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "2BHK please"})
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "Qualified"
    resp = await client.post("/api/v1/conversations", json={"lead_id": lead_id})
    assert resp.status_code == 409


# --- outcomes -------------------------------------------------------------

async def test_interested_lead_with_preferences_is_qualified_and_gets_a_deal(client):
    lead_id = await _make_lead(client)
    llm = FakeLLM(
        _turn("What budget are you thinking of?", interest="interested", extracted={"configuration_preference": "2 BHK"}),
        _turn(
            "Thanks, a sales executive will follow up.", interest="interested", complete=True, summary="Wants a 2BHK in Thane.",
            extracted={"configuration_preference": "2BHK", "budget_min": 6000000, "budget_max": 8000000, "location_preference": "Thane"},
        ),
    )
    _use_llm(llm)
    conv = await _start(client, lead_id)

    first = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Yes, I want a 2 BHK"})
    assert first.status_code == 200 and first.json()["ended"] is False

    last = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "60 to 80 lakh in Thane"})
    body = last.json()
    assert body["ended"] is True
    assert body["conversation"]["outcome"] == "qualified"
    assert body["conversation"]["stage_before"] == "New" and body["conversation"]["stage_after"] == "Qualified"

    lead = await _lead(client, lead_id)
    state = lead["customer_state"]
    assert state["stage"] == "Qualified"
    assert state["configuration_preference"] == "2BHK"
    assert state["budget_min"] == 6000000 and state["budget_max"] == 8000000
    assert state["location_preference"] == "Thane"
    assert state["intent"] == "interested" and state["memory_summary"] == "Wants a 2BHK in Thane."

    deals = (await client.get("/api/v1/deals", params={"lead_id": lead_id})).json()
    assert len(deals) == 1 and deals[0]["stage"] == "Qualified"

    history = (await client.get(f"/api/v1/leads/{lead_id}/stage-history")).json()
    assert [e["to_stage"] for e in history] == ["Contacted", "Qualified"]


async def test_history_is_sent_to_the_model_and_known_preferences_are_not_re_asked(client):
    lead_id = await _make_lead(client)
    await client.patch(f"/api/v1/leads/{lead_id}/preferences", json={"location_preference": "Pune"})
    llm = FakeLLM(_turn("Which configuration?"))
    _use_llm(llm)
    conv = await _start(client, lead_id)
    await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Yes, go ahead"})

    messages = llm.calls[0]
    assert messages[0]["role"] == "system" and "location: Pune" in messages[0]["content"]
    assert [m["role"] for m in messages[1:]] == ["assistant", "user"]  # opening line, then the lead's words
    assert messages[-1]["content"] == "Yes, go ahead"


async def test_not_interested_moves_lead_to_nurturing(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(_turn("No problem, thanks.", interest="not_interested", complete=True)))
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Not interested"})
    assert resp.json()["conversation"]["outcome"] == "not_interested"
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "Nurturing"


async def test_call_back_request_marks_lead_contacted_not_qualified(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(_turn("Sure, we'll call later.", interest="call_back", complete=True)))
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Can you call me back in the evening?"})
    assert resp.json()["conversation"]["outcome"] == "engaged"
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "Contacted"


async def test_interested_without_any_preference_is_not_qualified(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(_turn("Great, we'll be in touch.", interest="interested", complete=True)))
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Sounds good"})
    assert resp.json()["conversation"]["outcome"] == "engaged"
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "Contacted"


async def test_full_preferences_qualify_even_if_the_model_says_interest_unknown(client):
    """Seen on a real model: it shared config + budget + location but left interest 'unknown'."""
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(
        _turn("When do you plan to buy?", interest="unknown",
              extracted={"configuration_preference": "2BHK", "budget_min": 7000000, "budget_max": 9000000, "location_preference": "Pune"}),
    ))
    conv = await _start(client, lead_id)
    await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "2BHK in Pune, 70 to 90 lakh"})
    ended = (await client.post(f"/api/v1/conversations/{conv}/end")).json()
    assert ended["outcome"] == "qualified"
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "Qualified"


async def test_a_single_preference_with_unknown_interest_is_not_enough(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(_turn("Which area?", interest="unknown", extracted={"configuration_preference": "2BHK"})))
    conv = await _start(client, lead_id)
    await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "maybe a 2BHK"})
    assert (await client.post(f"/api/v1/conversations/{conv}/end")).json()["outcome"] == "engaged"


async def test_explicit_call_back_beats_the_preference_rule(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(_turn(
        "Sure, call you later.", interest="call_back", complete=True,
        extracted={"configuration_preference": "2BHK", "location_preference": "Pune"},
    )))
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "2BHK in Pune but call me tomorrow"})
    assert resp.json()["conversation"]["outcome"] == "engaged"


async def test_hanging_up_without_a_reply_counts_as_contact_attempted(client):
    lead_id = await _make_lead(client)
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/end")
    assert resp.status_code == 200 and resp.json()["outcome"] == "no_response"
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "ContactAttempted"


async def test_conversation_ends_itself_after_the_turn_cap(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(*[_turn("And?") for _ in range(12)]))
    conv = await _start(client, lead_id)
    resp = None
    for i in range(12):
        resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": f"reply {i}"})
    assert resp.json()["ended"] is True


# --- opt-out is deterministic ---------------------------------------------

async def test_stop_calling_is_honoured_without_any_model(client):
    lead_id = await _make_lead(client)
    _use_llm(None)  # no provider configured at all
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Please stop calling me"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ended"] is True and body["conversation"]["outcome"] == "do_not_contact"

    lead = await _lead(client, lead_id)
    assert lead["customer_state"]["stage"] == "Lost"
    assert lead["consent"]["call"]["granted"] is False

    # And governance now refuses any further call to this lead.
    retry = await client.post("/api/v1/conversations", json={"lead_id": lead_id})
    assert retry.status_code in (409, 423)


async def test_dont_call_now_is_not_mistaken_for_an_opt_out(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(_turn("Of course, when suits you?", interest="call_back", complete=True)))
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Don't call me now, I'm busy"})
    assert resp.json()["conversation"]["outcome"] == "engaged"
    lead = await _lead(client, lead_id)
    assert lead["consent"]["call"]["granted"] is True and lead["customer_state"]["stage"] == "Contacted"


# --- failure handling -----------------------------------------------------

async def test_invalid_model_output_twice_fails_the_turn_and_changes_nothing(client):
    lead_id = await _make_lead(client)
    llm = FakeLLM({"reply": ""}, {"nonsense": True})
    _use_llm(llm)
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Hello"})
    assert resp.status_code == 503 and len(llm.calls) == 2

    still = (await client.get(f"/api/v1/conversations/{conv}")).json()
    assert still["status"] == "active" and len(still["turns"]) == 1  # the failed turn wasn't recorded
    assert (await _lead(client, lead_id))["customer_state"]["stage"] == "New"


async def test_one_bad_reply_is_retried_and_recovers(client):
    lead_id = await _make_lead(client)
    llm = FakeLLM({"reply": ""}, _turn("Which area do you prefer?"))
    _use_llm(llm)
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Yes"})
    assert resp.status_code == 200 and resp.json()["reply"] == "Which area do you prefer?"


async def test_provider_error_returns_503(client):
    lead_id = await _make_lead(client)
    _use_llm(FakeLLM(LLMError("groq: HTTP 429"), LLMError("groq: HTTP 429")))
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Hi"})
    assert resp.status_code == 503


async def test_no_provider_configured_returns_503_for_a_normal_turn(client):
    lead_id = await _make_lead(client)
    _use_llm(None)
    conv = await _start(client, lead_id)
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "Hi there"})
    assert resp.status_code == 503 and "No LLM provider" in resp.json()["detail"]["error"]["message"]


async def test_turn_on_a_finished_conversation_is_rejected(client):
    lead_id = await _make_lead(client)
    conv = await _start(client, lead_id)
    await client.post(f"/api/v1/conversations/{conv}/end")
    _use_llm(FakeLLM(_turn()))
    resp = await client.post(f"/api/v1/conversations/{conv}/turns", json={"text": "hello?"})
    assert resp.status_code == 409


async def test_unknown_conversation_is_404(client):
    assert (await client.get("/api/v1/conversations/64b000000000000000000000")).status_code == 404
    assert (await client.get("/api/v1/conversations/not-an-id")).status_code == 404


async def test_conversations_are_listed_per_lead(client):
    lead_id = await _make_lead(client)
    conv = await _start(client, lead_id)
    await client.post(f"/api/v1/conversations/{conv}/end")
    listed = (await client.get(f"/api/v1/conversations/by-lead/{lead_id}")).json()
    assert [c["id"] for c in listed] == [conv]


# --- pure helpers ---------------------------------------------------------

def test_extract_json_tolerates_fences_and_surrounding_text():
    assert _extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _extract_json('Sure! {"a": 1} hope that helps') == {"a": 1}
    with pytest.raises(LLMError):
        _extract_json("no json here")
    with pytest.raises(LLMError):
        _extract_json("[1, 2]")


def test_extracted_preferences_normalise_model_sloppiness():
    p = ExtractedPreferences.model_validate(
        {"configuration_preference": "2 bhk", "budget_min": -5, "budget_max": "7500000", "location_preference": "  ", "timeline": "x" * 300}
    )
    assert p.configuration_preference.value == "2BHK"
    assert p.budget_min is None and p.budget_max == 7500000
    assert p.location_preference is None and len(p.timeline) == 100
    assert ExtractedPreferences.model_validate({"configuration_preference": "castle"}).configuration_preference is None


def test_turn_analysis_coerces_unknown_interest():
    assert TurnAnalysis.model_validate({"reply": "hi", "interest": "very keen"}).interest.value == "unknown"
