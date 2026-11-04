"""Live-call behaviour of the Twilio voice pipeline (app/api/v1/voice.py).

Drives the real /media-stream WebSocket handler with a scripted fake Deepgram, a fake agent
runtime, fake TTS and fake persistence, so no network or database is touched.
"""
import asyncio
import json
import time
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.api.v1 import voice
from app.core.config import settings
from app.main import app
from app.services.agent_runtime.runtime import AgentRuntimeEvent, AgentRuntimeEventType
from app.services.voice.prompts import REPROMPT_TEXT, TROUBLE_TEXT

LEAD_ID = "6ac6921a05dc3d78800e1b53"
PHONE = "+918237488172"
CALL_SID = "CA0123456789abcdef0123456789abcdef"


def dg_result(text: str, *, final: bool = True, confidence: float = 0.95) -> dict:
    return {
        "type": "Results",
        "is_final": final,
        "channel": {"alternatives": [{"transcript": text, "confidence": confidence}]},
    }


class FakeDeepgram:
    """Async-iterable stand-in for the Deepgram socket; replays (delay_seconds, message) pairs."""

    def __init__(self, script, tail: float = 0.0):
        self.script = script
        self.tail = tail
        self._closed = asyncio.Event()

    async def send(self, _data):
        return None

    async def close(self):
        self._closed.set()

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for delay, message in self.script:
            await asyncio.sleep(delay)
            yield json.dumps(message)
        try:
            await asyncio.wait_for(self._closed.wait(), self.tail)
        except asyncio.TimeoutError:
            pass


class FakeDeepgramConnect:
    def __init__(self, dg: FakeDeepgram, urls: list, error: Exception | None = None):
        self.dg = dg
        self.urls = urls
        self.error = error

    def __call__(self, url, **_kwargs):
        self.urls.append(url)
        return self

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self.dg

    async def __aexit__(self, *_exc):
        return False


class FakeRuntime:
    def __init__(self, reply: str = "Okay, noted."):
        self.reply = reply
        self.requests = []

    async def run(self, request):
        self.requests.append(request)
        yield AgentRuntimeEvent(event_type=AgentRuntimeEventType.TEXT_DELTA, text=self.reply)


class CallHarness:
    def __init__(self):
        self.persistence = MagicMock()
        self.persistence.start_call = AsyncMock()
        self.persistence.append_turn = AsyncMock()
        self.persistence.update_call_state = AsyncMock()
        self.persistence.complete_call = AsyncMock()
        self.memory = MagicMock()
        self.memory.load_prior_memory = AsyncMock(return_value=None)
        self.memory.update_session_memory = AsyncMock()
        self.memory.summary_interval_turns = 1000
        self.runtime = FakeRuntime()
        self.db = AsyncMongoMockClient()["voice_test"]  # what the inbox hooks write to
        self.spoken: list[str] = []
        self.deepgram_urls: list[str] = []

    async def fake_tts(self, text: str) -> bytes:
        self.spoken.append(text)
        return b""


@contextmanager
def run_call(*, script=(), custom_parameters=None, hold: float = 1.0, window: float = 0.15,
             runtime=None, dg_error: Exception | None = None, ws_path: str = "/api/v1/voice/media-stream"):
    """Open a call, replay `script` from Deepgram, wait `hold` seconds, hang up.

    The fake Deepgram socket stays open for the whole call, as a real one does.
    `runtime` swaps the agent runtime; `dg_error` makes the Deepgram connection fail."""
    harness = CallHarness()
    if runtime is not None:
        harness.runtime = runtime
    dg = FakeDeepgram(list(script), tail=hold)
    connect = FakeDeepgramConnect(dg, harness.deepgram_urls, error=dg_error)
    with patch("app.db.mongo.get_db", lambda: harness.db), \
         patch.object(voice, "ws_connect", connect), \
         patch.object(voice, "get_agent_runtime", lambda provider=None: harness.runtime), \
         patch.object(voice, "tts", harness.fake_tts), \
         patch.object(voice, "get_voice_persistence", lambda: harness.persistence), \
         patch.object(voice, "get_conversation_memory", lambda: harness.memory), \
         patch.object(settings, "estate360_voice_turn_merge_window_seconds", window):
        client = TestClient(app)
        with client.websocket_connect(ws_path) as ws:
            start = {"streamSid": "MZtest", "callSid": CALL_SID, "customParameters": custom_parameters or {}}
            ws.send_text(json.dumps({"event": "start", "start": start}))
            time.sleep(hold)
            ws.send_text(json.dumps({"event": "stop"}))
        # allow the handler's cleanup to finish before assertions
        time.sleep(0.2)
    yield harness


# ─── Caller identity ────────────────────────────────────────────────────────────

async def _twiml(form: dict, **patches):
    transport = ASGITransport(app=app)
    with patch.object(settings, "estate360_app_env", "dev"), \
         patch.object(settings, "estate360_telephony_auth_token", ""):
        async with AsyncClient(transport=transport, base_url="https://example.com") as client:
            return await client.post("/api/v1/voice/twiml", data=form)


@pytest.mark.asyncio
async def test_twiml_sends_identifiers_as_stream_parameters_not_query_string():
    resp = await _twiml({"From": PHONE, "CallSid": CALL_SID})
    assert resp.status_code == 200
    stream = ET.fromstring(resp.text).find("Connect/Stream")
    assert stream is not None
    assert stream.get("url") == "wss://example.com/api/v1/voice/media-stream"
    params = {p.get("name"): p.get("value") for p in stream.findall("Parameter")}
    assert params == {"from": PHONE, "call_sid": CALL_SID}


@pytest.mark.asyncio
async def test_twiml_includes_authorized_lead_id_and_stays_well_formed():
    with patch.object(voice, "verify_caller_authorization", AsyncMock(return_value=True)), \
         patch("app.db.mongo.get_db", MagicMock()):
        resp = await _twiml({"From": PHONE, "CallSid": CALL_SID, "lead_id": LEAD_ID})
    stream = ET.fromstring(resp.text).find("Connect/Stream")
    params = {p.get("name"): p.get("value") for p in stream.findall("Parameter")}
    assert params["lead_id"] == LEAD_ID
    # the lead also rides in the URL path (Twilio drops query strings but keeps paths)
    assert stream.get("url") == f"wss://example.com/api/v1/voice/media-stream/{LEAD_ID}"


def test_media_stream_takes_lead_phone_and_call_sid_from_start_event():
    with run_call(custom_parameters={"lead_id": LEAD_ID, "from": PHONE, "call_sid": CALL_SID}) as h:
        pass
    kwargs = h.persistence.start_call.call_args.kwargs
    assert kwargs["lead_id"] == LEAD_ID
    assert kwargs["phone"] == PHONE
    assert kwargs["call_sid"] == CALL_SID


def test_media_stream_ignores_malformed_lead_id_in_start_event():
    with run_call(custom_parameters={"lead_id": "not-an-object-id", "from": PHONE}) as h:
        pass
    assert h.persistence.start_call.call_args.kwargs["lead_id"] is None


# ─── One spoken sentence = one agent turn ──────────────────────────────────────

def test_fragments_inside_the_window_become_one_turn():
    script = [
        (0.2, dg_result("Minimum")),
        (0.2, dg_result("three", final=False)),  # caller still talking
        (0.2, dg_result("3 crore and maximum 6 crore")),
    ]
    with run_call(script=script, window=0.5, hold=2.2) as h:
        pass
    assert [r.user_utterance for r in h.runtime.requests] == ["Minimum 3 crore and maximum 6 crore"]


def test_fragments_further_apart_than_the_window_stay_separate_turns():
    script = [(0.2, dg_result("I want a villa")), (0.9, dg_result("in Thane"))]
    with run_call(script=script, window=0.3, hold=2.2) as h:
        pass
    assert [r.user_utterance for r in h.runtime.requests] == ["I want a villa", "in Thane"]


# ─── Garbled audio is not sent to the LLM ──────────────────────────────────────

def test_low_confidence_speech_gets_a_repeat_request_not_an_llm_turn():
    script = [(0.2, dg_result("K. Then paste this", confidence=0.3))]
    with run_call(script=script, window=0.2, hold=1.5) as h:
        pass
    assert h.runtime.requests == []
    assert REPROMPT_TEXT in h.spoken


def test_caller_is_only_asked_to_repeat_twice_in_a_row():
    script = [
        (0.2, dg_result("mumble one", confidence=0.2)),
        (0.6, dg_result("mumble two", confidence=0.2)),
        (0.6, dg_result("mumble three", confidence=0.2)),
    ]
    with run_call(script=script, window=0.2, hold=2.8) as h:
        pass
    assert h.spoken.count(REPROMPT_TEXT) == 2
    assert [r.user_utterance for r in h.runtime.requests] == ["mumble three"]


def test_clear_speech_is_unaffected_by_the_confidence_gate():
    with run_call(script=[(0.2, dg_result("I want a villa", confidence=0.9))], window=0.2, hold=1.5) as h:
        pass
    assert [r.user_utterance for r in h.runtime.requests] == ["I want a villa"]
    assert REPROMPT_TEXT not in h.spoken


# ─── Calls that need a person land in the inbox ────────────────────────────────

class TransferRuntime:
    """Agent runtime that answers every turn with a human-transfer request."""

    def __init__(self):
        self.requests = []

    async def run(self, request):
        self.requests.append(request)
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.TRANSFER_REQUEST,
            text="I'll arrange a call back.",
            payload={"type": "HUMAN_ESCALATION_REQUEST", "reason": "explicit_request", "priority": "high"},
        )


def _inbox(h):
    return asyncio.run(h.db.escalations.find({}).to_list(length=None))


IDENTITY = {"lead_id": LEAD_ID, "from": PHONE, "call_sid": CALL_SID}


def test_a_human_transfer_request_puts_one_callback_item_in_the_inbox():
    script = [(0.2, dg_result("connect me to a human please"))]
    with run_call(script=script, custom_parameters=IDENTITY, runtime=TransferRuntime(), window=0.2, hold=1.5) as h:
        pass
    (item,) = _inbox(h)
    assert item["type"] == "call_human_requested" and item["status"] == "open"
    assert item["ref_type"] == "call" and item["ref_id"] == CALL_SID
    assert str(item["lead_id"]) == LEAD_ID
    assert PHONE in item["title"]  # no lead record in the fake db, so the number is shown
    assert "connect me to a human please" in item["reason"] and "explicit request" in item["reason"]
    assert {o["key"] for o in item["options"]} == {"called_back", "not_needed"}


def test_asking_for_a_human_twice_in_one_call_makes_one_item():
    script = [(0.2, dg_result("get me a person")), (0.9, dg_result("hello? a person please"))]
    with run_call(script=script, custom_parameters=IDENTITY, runtime=TransferRuntime(), window=0.2, hold=2.4) as h:
        pass
    assert len(_inbox(h)) == 1


def test_an_inbox_failure_never_breaks_the_call():
    script = [(0.2, dg_result("connect me to a human"))]
    with patch.object(voice.call_items, "raise_human_requested", AsyncMock(side_effect=RuntimeError("db down"))):
        with run_call(script=script, custom_parameters=IDENTITY, runtime=TransferRuntime(), window=0.2, hold=1.5) as h:
            pass
    h.persistence.complete_call.assert_awaited()  # the call still wrapped up normally


def test_a_call_that_breaks_down_is_flagged_for_a_callback_even_before_the_caller_is_identified():
    with run_call(dg_error=RuntimeError("401 unauthorized"), custom_parameters=IDENTITY, hold=0.6) as h:
        pass
    (item,) = _inbox(h)
    assert item["type"] == "call_failed" and item["status"] == "open"
    assert item["ref_id"].startswith("ws-")  # Twilio's start event was never read
    assert "401 unauthorized" in item["reason"]


def test_a_call_that_fails_before_twilio_says_start_still_names_the_lead_from_the_url_path():
    path = f"/api/v1/voice/media-stream/{LEAD_ID}"
    with run_call(dg_error=RuntimeError("401 unauthorized"), ws_path=path, hold=0.6) as h:
        pass  # no custom parameters: the lead can only have come from the path
    (item,) = _inbox(h)
    assert item["type"] == "call_failed" and str(item["lead_id"]) == LEAD_ID


# --- property call: the call that presents matched homes and books a visit -------------------------------

class FakePropertySession:
    """Stands in for the property-call conversation so only the call loop's wiring is under test."""

    def __init__(self):
        self.said: list[str] = []
        self.closed = False

    def disclosure(self) -> str:
        return "Hello Asha! I'm NEXUS, an AI assistant from Estate360. This call is recorded."

    async def opening(self) -> str:
        return "I have 2 options for you. Which one would you like to visit?"

    async def run(self, request):
        self.said.append(request.user_utterance)
        yield AgentRuntimeEvent(event_type=AgentRuntimeEventType.TEXT_DELTA, text="Great choice. Which time suits you?")
        yield AgentRuntimeEvent(event_type=AgentRuntimeEventType.FINAL, payload={"type": "PROPERTY_CALL_TURN"}, is_final=True)

    async def close(self) -> dict:
        self.closed = True
        return {"result": "hung_up", "step": "slot"}


def test_a_property_call_speaks_its_own_disclosure_then_the_pitch_and_the_lead_talks_to_it_not_the_general_agent():
    from app.services.property_call import service as property_call

    session = FakePropertySession()
    ended = AsyncMock()
    with patch.object(property_call, "build_session", AsyncMock(return_value=session)), \
         patch.object(property_call, "record_call_end", ended), \
         run_call(
             custom_parameters={"lead_id": LEAD_ID, "from": PHONE, "purpose": "property_call"},
             script=[(0.3, dg_result("the second one"))], hold=1.2,
         ) as call:
        pass
    assert call.spoken[0].startswith("Hello Asha!") and "AI assistant" in call.spoken[0]      # the AI disclosure comes first
    assert call.spoken[1].startswith("I have 2 options")                                       # then the properties
    assert any("Great choice" in s for s in call.spoken)                                       # and it answers the lead
    assert session.said == ["the second one"] and call.runtime.requests == []                  # not the general agent
    assert session.closed
    ended.assert_awaited_once()
    assert ended.await_args.args[2] == {"result": "hung_up", "step": "slot"}


def test_an_ordinary_call_is_unchanged_by_property_calls():
    from app.services.property_call import service as property_call

    built = AsyncMock(return_value=None)
    with patch.object(property_call, "build_session", built), \
         run_call(custom_parameters={"lead_id": LEAD_ID, "from": PHONE}, script=[(0.3, dg_result("hello"))], hold=1.0) as call:
        pass
    built.assert_not_awaited()
    assert call.runtime.requests and not call.spoken[0].startswith("Hello Asha")


def test_a_property_call_with_nothing_to_present_falls_back_to_the_general_agent():
    from app.services.property_call import service as property_call

    with patch.object(property_call, "build_session", AsyncMock(return_value=None)), \
         run_call(custom_parameters={"lead_id": LEAD_ID, "from": PHONE, "purpose": "property_call"},
                  script=[(0.3, dg_result("hello"))], hold=1.0) as call:
        pass
    assert call.runtime.requests          # the ordinary agent handled the call


# ─── A turn that produces nothing must never leave the caller in silence ──────────

class ErroringRuntime:
    """The orchestrator reports its own failures as ERROR events instead of raising."""
    async def run(self, request):
        yield AgentRuntimeEvent(event_type=AgentRuntimeEventType.ERROR, text="boom", is_final=True,
                                metadata={"error_type": "NameError"})


class SilentRuntime:
    async def run(self, request):
        return
        yield  # pragma: no cover - makes this an async generator


class RaisingRuntime:
    async def run(self, request):
        raise RuntimeError("the language model is down")
        yield  # pragma: no cover


class StalledRuntime:
    async def run(self, request):
        await asyncio.sleep(30)
        yield  # pragma: no cover


@pytest.mark.parametrize("runtime", [ErroringRuntime(), SilentRuntime(), RaisingRuntime()])
def test_a_failed_turn_says_so_instead_of_going_silent(runtime):
    with run_call(script=[(0.2, dg_result("I am planning to buy a house"))], window=0.2, hold=1.5, runtime=runtime) as h:
        pass
    assert h.spoken.count(TROUBLE_TEXT) == 1
    assert [t for t in h.spoken if t not in (TROUBLE_TEXT, voice.DISCLOSURE_STATEMENT)] == []


def test_a_stalled_language_model_is_cut_off_and_the_caller_hears_the_fallback(monkeypatch):
    monkeypatch.setattr(voice, "TURN_LLM_TIMEOUT_SECONDS", 0.3)
    with run_call(script=[(0.2, dg_result("I am planning to buy a house"))], window=0.2, hold=2.0, runtime=StalledRuntime()) as h:
        pass
    assert h.spoken.count(TROUBLE_TEXT) == 1


def test_a_normal_reply_does_not_trigger_the_fallback():
    with run_call(script=[(0.2, dg_result("I want a villa"))], window=0.2, hold=1.5) as h:
        pass
    assert TROUBLE_TEXT not in h.spoken and "Okay, noted." in h.spoken


def test_the_context_is_built_off_the_event_loop(monkeypatch):
    """Building it can search the knowledge base; on the loop it would freeze the call's audio."""
    import threading

    from app.services.voice.context import ContextManager

    seen = []

    class Recording(ContextManager):
        def build_context(self, *args, **kwargs):
            seen.append(threading.current_thread() is threading.main_thread())
            return super().build_context(*args, **kwargs)

    monkeypatch.setattr(voice, "ContextManager", Recording)
    with run_call(script=[(0.2, dg_result("I want a villa"))], window=0.2, hold=1.5) as h:
        pass
    assert h.runtime.requests and seen and not any(seen)


# ─── Speech synthesis must reuse one connection (a new client per sentence cost ~4.2s) ──────────

async def test_tts_reuses_one_connection_for_every_sentence(monkeypatch):
    made = []

    class FakeResponse:
        status_code = 200
        content = b"audio"

    class FakeClient:
        is_closed = False

        def __init__(self, *args, **kwargs):
            made.append(self)

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(voice, "_tts_http", None)
    monkeypatch.setattr(voice.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(voice.httpx, "Limits", lambda **kw: None)

    assert [await voice.tts("One."), await voice.tts("Two."), await voice.tts("Three.")] == [b"audio"] * 3
    assert len(made) == 1


async def test_a_different_event_loop_gets_its_own_tts_client(monkeypatch):
    class FakeClient:
        is_closed = False

        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(voice.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(voice.httpx, "Limits", lambda **kw: None)
    monkeypatch.setattr(voice, "_tts_http", None)
    first = voice._tts_client()
    assert voice._tts_client() is first

    def on_another_loop():
        async def get():
            return voice._tts_client()
        return asyncio.run(get())

    assert await asyncio.to_thread(on_another_loop) is not first
