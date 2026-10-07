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

from app.api.v1 import voice
from app.core.config import settings
from app.main import app
from app.services.agent_runtime.runtime import AgentRuntimeEvent, AgentRuntimeEventType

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

    async def send(self, _data):
        return None

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for delay, message in self.script:
            await asyncio.sleep(delay)
            yield json.dumps(message)
        await asyncio.sleep(self.tail)


class FakeDeepgramConnect:
    def __init__(self, dg: FakeDeepgram, urls: list):
        self.dg = dg
        self.urls = urls

    def __call__(self, url, **_kwargs):
        self.urls.append(url)
        return self

    async def __aenter__(self):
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
        self.spoken: list[str] = []
        self.deepgram_urls: list[str] = []

    async def fake_tts(self, text: str) -> bytes:
        self.spoken.append(text)
        return b""


@contextmanager
def run_call(*, script=(), custom_parameters=None, hold: float = 1.0, tail: float = 0.0, window: float = 0.15):
    """Open a call, replay `script` from Deepgram, wait `hold` seconds, hang up."""
    harness = CallHarness()
    dg = FakeDeepgram(list(script), tail=tail)
    connect = FakeDeepgramConnect(dg, harness.deepgram_urls)
    with patch.object(voice, "ws_connect", connect), \
         patch.object(voice, "get_agent_runtime", lambda provider=None: harness.runtime), \
         patch.object(voice, "tts", harness.fake_tts), \
         patch.object(voice, "get_voice_persistence", lambda: harness.persistence), \
         patch.object(voice, "get_conversation_memory", lambda: harness.memory):
        client = TestClient(app)
        with client.websocket_connect("/api/v1/voice/media-stream") as ws:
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
