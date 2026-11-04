"""Voice and Telephony endpoints.
Handles incoming Twilio webhooks for TwiML and WebSocket media streams.
"""
import asyncio
import base64
import json
import time
from typing import Any

from datetime import datetime, timezone
from xml.sax.saxutils import quoteattr
import httpx
from fastapi import APIRouter, Depends, HTTPException, WebSocket, Request, Response
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from websockets.asyncio.client import connect as ws_connect
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.config import settings
from app.services.agent_runtime.runtime import (
    AgentRuntime,
    AgentRuntimeEvent,
    AgentRuntimeEventType,
    AgentRuntimeRequest,
    get_agent_runtime,
)
from app.services.agent_runtime.schemas import CallOutcome
from app.services.inbox import call_items
from app.services.lead.dedup import normalize_phone
from app.services.voice.chunker import SentenceChunker
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
    create_intelligence_provider,
)
from app.services.voice.memory import get_conversation_memory
from app.services.voice.outbound import CallPlacementError, place_ai_call
from app.services.property_call import service as property_call
from app.services.voice.observability import log_voice_event, operational_metrics
from app.services.voice.persistence import get_voice_persistence
from app.services.voice.prompts import DISCLOSURE_STATEMENT, REPROMPT_TEXT, TROUBLE_TEXT, build_system_prompt
from app.services.voice.security import (
    reconstruct_public_webhook_url,
    validate_lead_id,
    validate_twilio_signature,
    verify_caller_authorization,
    voice_call_limiter,
    webhook_rate_limiter,
)
from app.services.lead.schemas import LeadStage
from app.services.voice.vocabulary import stt_keywords_query
from app.services.voice.state import (
    KNOWN_LOCATIONS,
    ConversationState,
    advance_question_target,
    build_state_context_prompt,
    get_missing_slots,
    ingest_user_utterance,
)

router = APIRouter()

# ─── Config ───────────────────────────────────────────────────────────────────
DEEPGRAM_API_KEY = settings.estate360_deepgram_api_key
SEND_CHUNK_SIZE = 4000
TURN_LLM_TIMEOUT_SECONDS = 12.0  # a phone caller will not wait longer than this for the first words
SILENCE_1SEC = b"\x7f" * 8000

DG_STT_URL = (
    "wss://api.deepgram.com/v1/listen"
    "?encoding=mulaw"
    "&sample_rate=8000"
    "&channels=1"
    "&endpointing=400"
    "&interim_results=true"
    "&smart_format=true"
    f"&model={settings.estate360_deepgram_model}"
    f"&language={settings.estate360_deepgram_language}"
)
if settings.estate360_deepgram_keywords_enabled:
    DG_STT_URL += stt_keywords_query(KNOWN_LOCATIONS)

DG_TTS_URL = (
    "https://api.deepgram.com/v1/speak"
    "?model=aura-asteria-en"
    "&encoding=mulaw"
    "&sample_rate=8000"
    "&container=none"
)


def is_meaningful_speech(transcript: str) -> bool:
    """Evaluates whether transcript contains meaningful speech rather than empty noise or punctuation.

    Returns True if transcript contains alphanumeric speech content.
    """
    if not transcript:
        return False
    cleaned = transcript.strip()
    if not cleaned:
        return False
    return any(c.isalnum() for c in cleaned)


class CallSessionState:
    """Manages active call state, concurrency, and barge-in coordination for a single session."""

    def __init__(self, stream_sid: str | None = None):
        self.stream_sid = stream_sid
        self.assistant_is_speaking: bool = False
        self.user_is_speaking: bool = False
        self.interruption_requested: bool = False
        self.current_generation_id: int = 0
        self.barge_in_count: int = 0
        self.current_generation_task: asyncio.Task | None = None
        self.current_tts_task: asyncio.Task | None = None
        self.active_tts_tasks: set[asyncio.Task] = set()
        self.current_playback_task: asyncio.Task | None = None
        self.background_tasks: set[asyncio.Task] = set()
        self.conversation_state: ConversationState = ConversationState(session_id=stream_sid)
        self.call_sid: str | None = None
        self.phone: str | None = None
        self.lead_id: str | None = None
        self.transcript: list[dict] = []
        self.latency_metrics: dict = {}
        self.completed: bool = False

    def request_interruption(self) -> int:
        """Flags an interruption, increments generation_id and barge_in_count, and cancels all active generation tasks."""
        self.interruption_requested = True
        self.assistant_is_speaking = False
        self.current_generation_id += 1
        self.barge_in_count += 1

        if self.current_generation_task and not self.current_generation_task.done():
            self.current_generation_task.cancel()

        if self.current_tts_task and not self.current_tts_task.done():
            self.current_tts_task.cancel()

        for task in list(self.active_tts_tasks):
            if not task.done():
                task.cancel()
        self.active_tts_tasks.clear()

        if self.current_playback_task and not self.current_playback_task.done():
            self.current_playback_task.cancel()

        return self.current_generation_id

    def cleanup_all_tasks(self) -> None:
        """Deterministic cancellation and cleanup of all tasks belonging to this session."""
        if self.current_generation_task and not self.current_generation_task.done():
            self.current_generation_task.cancel()

        if self.current_tts_task and not self.current_tts_task.done():
            self.current_tts_task.cancel()

        for task in list(self.active_tts_tasks):
            if not task.done():
                task.cancel()
        self.active_tts_tasks.clear()

        if self.current_playback_task and not self.current_playback_task.done():
            self.current_playback_task.cancel()

        for task in list(self.background_tasks):
            if not task.done():
                task.cancel()
        self.background_tasks.clear()

    def track_background_task(self, task: asyncio.Task) -> asyncio.Task:
        """Track a background task for deterministic lifecycle cleanup."""
        self.background_tasks.add(task)
        task.add_done_callback(self.background_tasks.discard)
        return task

    async def send_clear(self, ws: WebSocket) -> None:
        """Sends the Twilio Media Stream clear event to immediately purge playback buffers."""
        if self.stream_sid:
            try:
                await ws.send_text(json.dumps({
                    "event": "clear",
                    "streamSid": self.stream_sid,
                }))
            except Exception as e:
                print(f"[Twilio Clear Error] {e}")

    def is_generation_current(self, gen_id: int) -> bool:
        """Checks if a generation ID is still valid and has not been superseded or interrupted."""
        return gen_id == self.current_generation_id and not self.interruption_requested


async def _raise_call_item(raise_fn, **kwargs) -> None:
    """Put a callback task in the inbox. Best effort: an inbox problem must never disturb a live call."""
    try:
        from app.db.mongo import get_db

        await raise_fn(get_db(), **kwargs)
    except Exception as e:
        log_voice_event("inbox_failure", {"error": str(e)})
        print(f"[Inbox] Could not raise call item: {e}")


@router.get("/leads/{lead_id}/property-call")
async def get_property_call(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """How the automatic "call about the matched properties" is going for this lead (null if it never started)."""
    return await property_call.get_state(db, lead_id)


@router.post("/leads/{lead_id}/call")
async def call_lead_again(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """The lead page's "Call again": the AI agent rings this lead now (governance applies)."""
    try:
        return await place_ai_call(db, lead_id, actor="Manual")
    except CallPlacementError as e:
        raise HTTPException(status_code=e.status, detail={"error": {"code": e.code, "message": str(e)}})


@router.post("/leads/{lead_id}/confirmation-call")
@router.post("/leads/{lead_id}/site-visit-call")  # the old name, kept for existing callers
async def trigger_confirmation_call(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    """The lead page's "Call about the matched homes": ring now to confirm which emailed home the lead wants.
    Same record and guards as the automatic call (the conversation needs the record to start)."""
    try:
        return await property_call.ring_now(db, lead_id, actor="Manual")
    except CallPlacementError as e:
        raise HTTPException(status_code=e.status, detail={"error": {"code": e.code, "message": str(e)}})


@router.get("/metrics")
async def get_voice_metrics():
    """Retrieve operational metrics for voice calls."""
    return operational_metrics.get_summary()


@router.api_route("/twiml", methods=["GET", "POST"])
async def get_twiml(request: Request):
    """Twilio Webhook: Validates request signature, checks authorization, and instructs Twilio to open a WebSocket stream."""
    client_ip = request.client.host if request.client else "unknown"
    if not webhook_rate_limiter.is_allowed(client_ip):
        return Response(content="Rate limit exceeded", status_code=429)

    # 1. Operational Kill Switch check
    if not settings.estate360_voice_enabled:
        log_voice_event("call_rejected_kill_switch", {"reason": "voice_disabled"})
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Estate360 voice service is currently offline for maintenance. Please try again later or visit our website.</Say>
    <Hangup/>
</Response>"""
        return Response(content=twiml, media_type="application/xml")

    # 2. HTTPS enforcement in production
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if settings.is_production and proto != "https":
        return Response(content="HTTPS is required in production", status_code=403)

    from_num = request.query_params.get("From", "")
    call_sid = request.query_params.get("CallSid", "")
    lead_id = request.query_params.get("lead_id", "")
    purpose = request.query_params.get("purpose", "")

    form_data: dict[str, Any] = {}
    if request.method == "POST":
        try:
            body = await request.body()
            if body:
                from urllib.parse import parse_qs
                parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True)
                form_data = {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}
                from_num = form_data.get("From", from_num)
                call_sid = form_data.get("CallSid", call_sid)
                lead_id = form_data.get("lead_id", lead_id)
                purpose = form_data.get("purpose", purpose)
        except Exception:
            pass

    # 3. Signature verification (with reverse proxy headers support)
    signature = request.headers.get("X-Twilio-Signature")
    if not validate_twilio_signature(str(request.url), form_data, signature, headers=dict(request.headers)):
        return Response(content="Invalid Twilio signature", status_code=403)

    # For an outbound call Twilio's From is our own number; the person being called is To.
    # Identify the caller as the callee so lead authorization and memory lookups match the lead.
    if str(form_data.get("Direction", "")).startswith("outbound") and form_data.get("To"):
        from_num = form_data["To"]

    # 4. Input normalization
    if from_num:
        try:
            from_num = normalize_phone(from_num)
        except Exception:
            pass

    # 5. Live Call Pilot safeguards
    if settings.estate360_live_call_pilot:
        allowed_list = [
            normalize_phone(num.strip())
            for num in settings.estate360_pilot_allowed_numbers.split(",")
            if num.strip()
        ]
        if not from_num or from_num not in allowed_list:
            log_voice_event("pilot_call_rejected_not_allowlisted", {"phone_redacted": "[REDACTED]"})
            twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Thank you for calling Estate360. This number is not enrolled in our pilot test program. Goodbye.</Say>
    <Hangup/>
</Response>"""
            return Response(content=twiml, media_type="application/xml")

        current_active = operational_metrics.get_summary()["active_concurrent_calls"]
        if current_active >= settings.estate360_max_concurrent_pilot_calls:
            log_voice_event("pilot_call_rejected_capacity", {
                "active": current_active,
                "max": settings.estate360_max_concurrent_pilot_calls,
            })
            twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Estate360 is currently handling pilot calls at maximum capacity. Please try again shortly.</Say>
    <Hangup/>
</Response>"""
            return Response(content=twiml, media_type="application/xml")

    # 6. Lead ID validation & caller authorization
    lead_id = validate_lead_id(lead_id)
    if lead_id and from_num:
        from app.db.mongo import get_db
        try:
            is_auth = await verify_caller_authorization(get_db(), lead_id, from_num)
            if not is_auth:
                lead_id = None
        except Exception:
            lead_id = None

    # Twilio drops any query string on a <Stream> URL, so identifiers travel as <Parameter>
    # elements and arrive in the WebSocket "start" event under customParameters.
    stream_params = {
        "from": from_num, "call_sid": call_sid, "lead_id": lead_id,
        "purpose": purpose if purpose == property_call.PURPOSE else "",   # only known purposes are passed on
    }
    param_xml = "".join(
        f"\n            <Parameter name={quoteattr(k)} value={quoteattr(str(v))} />"
        for k, v in stream_params.items()
        if v
    )

    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost:8000"
    stream_url = f"wss://{host}/api/v1/voice/media-stream"
    if lead_id:
        # Unlike a query string, a path segment survives Twilio. It lets the WebSocket name the lead
        # from the first byte, even if the call fails before Twilio's "start" event arrives.
        stream_url += f"/{lead_id}"

    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url={quoteattr(stream_url)}>{param_xml}
        </Stream>
    </Connect>
    <Pause length="120"/>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


_CALL_STATUS_PROBLEMS = {
    "failed": "could not be connected",
    "busy": "found the line busy",
    "no-answer": "was not answered",
    "canceled": "was cancelled before it connected",
}


@router.post("/status")
async def twilio_call_status(request: Request):
    """Twilio's final word on a call this app placed. A call that never connected is a callback task."""
    client_ip = request.client.host if request.client else "unknown"
    if not webhook_rate_limiter.is_allowed(client_ip):
        return Response(content="Rate limit exceeded", status_code=429)

    from urllib.parse import parse_qs

    parsed = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    form = {k: v[0] if len(v) == 1 else v for k, v in parsed.items()}
    signature = request.headers.get("X-Twilio-Signature")
    if not validate_twilio_signature(str(request.url), form, signature, headers=dict(request.headers)):
        return Response(content="Invalid Twilio signature", status_code=403)

    status = str(form.get("CallStatus", "")).lower()
    if request.query_params.get("purpose") == property_call.PURPOSE:
        # A property call we placed ourselves: the scheduler retries, then sends the slot link, so there is no
        # "call failed" task for a person — just remember how this attempt ended.
        from app.db.mongo import get_db as _db
        await property_call.record_call_status(
            _db(), validate_lead_id(request.query_params.get("lead_id")), form.get("CallSid"), status,
            f"duration {form.get('CallDuration', '?')}s",
        )
        return Response(status_code=204)
    problem = _CALL_STATUS_PROBLEMS.get(status)
    cause = "The phone network reported that the call did not connect"
    detail = f"Twilio status: {status}"
    if problem:
        if form.get("ErrorCode"):
            detail += f", error {form['ErrorCode']}: {form.get('ErrorMessage') or 'no message'}"
    elif status == "completed" and str(form.get("CallDuration", "")).isdigit():
        # Carrier voicemail "answers" at once, so an unanswered call often shows up as a very short
        # completed call rather than as no-answer.
        seconds = int(form["CallDuration"])
        if seconds <= settings.estate360_short_call_seconds:
            problem = "ended after a few seconds, so it was probably not answered"
            cause = "The call connected but ended almost at once, which usually means voicemail or no pick-up"
            detail += f", lasted {seconds}s"
    if problem:
        await _raise_call_item(
            call_items.raise_call_failed,
            call_ref=form.get("CallSid") or "unknown",
            lead_id=validate_lead_id(request.query_params.get("lead_id")),
            phone=form.get("To"), detail=detail, what=problem, cause=cause,
        )
    return Response(status_code=204)


_tts_http: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def _tts_client() -> httpx.AsyncClient:
    """One keep-alive HTTPS client for every sentence of every call.

    Building a client per sentence cost ~4.2s on Windows (it rebuilds the TLS certificate store each time);
    a reused connection answers in ~0.35s. A client belongs to the event loop that made it, so a different
    loop (tests, a reload) gets its own."""
    global _tts_http
    loop = asyncio.get_running_loop()
    if _tts_http is None or _tts_http[0] is not loop or getattr(_tts_http[1], "is_closed", False):
        _tts_http = (loop, httpx.AsyncClient(
            timeout=8.0, limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=60.0),
        ))
    return _tts_http[1]


async def tts(text: str) -> bytes:
    """Convert text to mulaw 8kHz audio via Deepgram Aura TTS with timeout and safe single retry."""
    if not text or not text.strip():
        return b""
    headers = {
        "Authorization": f"Token {DEEPGRAM_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {"text": text.strip()}

    for attempt in range(2):
        try:
            resp = await _tts_client().post(DG_TTS_URL, headers=headers, json=payload)
            if resp.status_code == 200:
                return resp.content
            print(f"[TTS Error {resp.status_code}] {resp.text[:200]}")
            if attempt == 1:
                operational_metrics.record_tts_error()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if attempt == 0:
                await asyncio.sleep(0.05)
                continue
            operational_metrics.record_tts_error()
            print(f"[TTS Exception] {e}")
    return b""


async def play_audio(
    ws: WebSocket,
    audio_bytes: bytes,
    stream_sid: str,
    mark_name: str,
    generation_id: int,
    session_state: CallSessionState,
):
    """Sends audio to Twilio in packets, checking for cancellation or stale generation."""
    try:
        for i in range(0, len(audio_bytes), SEND_CHUNK_SIZE):
            if not session_state.is_generation_current(generation_id):
                return
            chunk = audio_bytes[i:i + SEND_CHUNK_SIZE]
            await ws.send_text(json.dumps({
                "event": "media",
                "streamSid": stream_sid,
                "media": {
                    "payload": base64.b64encode(chunk).decode("ascii")
                }
            }))
            await asyncio.sleep(0.001)

        if not session_state.is_generation_current(generation_id):
            return

        await ws.send_text(json.dumps({
            "event": "mark",
            "streamSid": stream_sid,
            "mark": {"name": mark_name}
        }))
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[Playback error] {e}")


@router.websocket("/media-stream")
@router.websocket("/media-stream/{lead_id}")
async def media_stream(ws: WebSocket, lead_id: str | None = None):
    """Main Twilio Media Stream WebSocket handler supporting full-duplex audio, streaming LLM, and barge-in."""
    await ws.accept()

    # 1. Operational Kill switch
    if not settings.estate360_voice_enabled:
        await ws.close(code=1008)
        return

    session_id = id(ws)
    if not voice_call_limiter.try_acquire(str(session_id)):
        log_voice_event("call_rejected_capacity", {"reason": "max_concurrent_calls_exceeded"})
        await ws.close(code=1013)
        return

    print("\n[Twilio] WebSocket connected")
    call_start_time = time.perf_counter()
    operational_metrics.record_call_start(str(session_id))

    session_state = CallSessionState()
    persistence = get_voice_persistence()
    memory_service = get_conversation_memory()
    query_params = ws.query_params
    session_state.phone = query_params.get("from") or query_params.get("From")
    session_state.call_sid = query_params.get("call_sid") or query_params.get("CallSid")
    session_state.lead_id = validate_lead_id(lead_id) or query_params.get("lead_id")
    if session_state.lead_id:
        session_state.conversation_state.lead_id = session_state.lead_id

    messages: list = []
    intelligence_provider = create_intelligence_provider(temperature=0.3)
    agent_runtime: AgentRuntime = get_agent_runtime(provider=intelligence_provider)
    context_manager = ContextManager(max_recent_turns=6)
    stop_event = asyncio.Event()
    dg_ws_holder = [None]
    property_holder: list = [None]   # the property-call conversation, when this call is one

    async def deliver_disclosure(gen_id: int):
        """Generates and plays the mandatory initial disclosure statement."""
        if property_holder[0]:
            disclosure = property_holder[0].disclosure()
        elif (
            session_state.conversation_state.stage == LeadStage.QUALIFIED
            or session_state.conversation_state.goal == "site_visit"
        ):
            from app.services.voice.prompts import SITE_VISIT_DISCLOSURE_STATEMENT
            disclosure = SITE_VISIT_DISCLOSURE_STATEMENT
        else:
            disclosure = DISCLOSURE_STATEMENT
        try:
            session_state.assistant_is_speaking = True
            tts_task = asyncio.create_task(tts(disclosure))
            session_state.active_tts_tasks.add(tts_task)
            session_state.current_tts_task = tts_task
            audio = await tts_task
            session_state.active_tts_tasks.discard(tts_task)

            if not session_state.is_generation_current(gen_id):
                session_state.assistant_is_speaking = False
                return

            if audio and session_state.stream_sid:
                mark_name = f"disclosure_gen_{gen_id}"
                playback_task = asyncio.create_task(
                    play_audio(ws, audio, session_state.stream_sid, mark_name, gen_id, session_state)
                )
                session_state.current_playback_task = playback_task
                await playback_task
            else:
                session_state.assistant_is_speaking = False

            messages.append(AIMessage(content=disclosure))
            session_state.conversation_state.disclosure_confirmed = True

            # Phase 6: Persist disclosure turn
            disc_entry = {
                "role": "assistant",
                "text": disclosure,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            session_state.transcript.append(disc_entry)
            if session_state.stream_sid:
                session_state.track_background_task(
                    asyncio.create_task(
                        persistence.append_turn(
                            session_state.stream_sid,
                            "assistant",
                            disclosure,
                        )
                    )
                )

            # A property call goes on to present the matched homes straight after the disclosure.
            if property_holder[0] and session_state.is_generation_current(gen_id):
                pitch = await property_holder[0].opening()
                session_state.assistant_is_speaking = True
                pitch_audio = await tts(pitch)
                if pitch_audio and session_state.stream_sid and session_state.is_generation_current(gen_id):
                    pb = asyncio.create_task(
                        play_audio(ws, pitch_audio, session_state.stream_sid, f"pitch_gen_{gen_id}", gen_id, session_state)
                    )
                    session_state.current_playback_task = pb
                    await pb
                else:
                    session_state.assistant_is_speaking = False
                messages.append(AIMessage(content=pitch))
                session_state.conversation_state.last_assistant_response = pitch
                session_state.transcript.append(
                    {"role": "assistant", "text": pitch, "timestamp": datetime.now(timezone.utc).isoformat()}
                )
                if session_state.stream_sid:
                    session_state.track_background_task(
                        asyncio.create_task(persistence.append_turn(session_state.stream_sid, "assistant", pitch))
                    )
        except asyncio.CancelledError:
            session_state.assistant_is_speaking = False
        except Exception as e:
            session_state.assistant_is_speaking = False
            print(f"[Disclosure error] {e}")

    async def process_turn(transcript: str, gen_id: int, stt_final_time: float):
        """Pipelined turn execution: AgentRuntime -> Sentence Chunker -> Parallel TTS -> Ordered Playback."""
        playback_queue: asyncio.Queue = asyncio.Queue()
        playback_worker_task: asyncio.Task | None = None
        turn_error: str | None = None
        timed_out = False

        try:
            # Phase 3: Application-managed conversation state & slot tracking
            # (A property call is a scripted pick-and-book: prices or numbers the lead mentions must not overwrite
            # their stored budget and preferences, so nothing is mined from it.)
            ingest_user_utterance(session_state.conversation_state, transcript, extract=property_holder[0] is None)

            # Phase 14: Check for requirement changes during active conversation
            from app.services.voice.state import detect_requirement_change
            if property_holder[0] is None and detect_requirement_change(transcript, session_state.conversation_state):
                session_state.conversation_state.invalidate_for_requirement_change()
                operational_metrics.record_requirement_change()

            # Determine next target & record in ledger if slot is targeted (once per turn, however many
            # layers ask - the agent below calls the same function and gets the same answer)
            next_target = advance_question_target(session_state.conversation_state)

            # "Send me the details": the caller wants it by email. That goes through the governed shortlist email
            # (consent, RERA footer, outbox record, once per deal) and only to a lead we know. It used to send a
            # hard-coded demo brochure straight to the lead's address - or to a hard-coded Gmail when the caller was
            # unknown - with no consent check and no trace.
            t_low = transcript.lower()
            if (
                property_holder[0] is None and session_state.lead_id
                and any(k in t_low for k in ("brochure", "send me details", "mail me", "email me", "send pdf", "share on mail", "share on email"))
            ):
                async def _email_the_details(lead_id: str):
                    try:
                        from app.db.mongo import get_db as _db
                        from app.services.agent_runtime.qualified_email import send_qualified_email

                        result = await send_qualified_email(_db(), lead_id)
                        log_voice_event("details_email_requested", {"lead_id": lead_id, "result": result})
                    except Exception as e:
                        print(f"[Details email] could not send: {e}")

                session_state.track_background_task(asyncio.create_task(_email_the_details(session_state.lead_id)))

            # Phase 4: Context Manager builds structured, bounded conversation context
            # (Off the event loop: it can search the knowledge base, and a stalled event loop stops the
            # call's audio in both directions.)
            conv_context = await asyncio.to_thread(
                context_manager.build_context,
                state=session_state.conversation_state,
                recent_messages=list(messages),
                current_user_utterance=transcript,
            )

            # Phase 8: AgentRuntime Request Envelope
            active_goal = next_target
            if not active_goal or (active_goal in ("qualification", "configuration", "budget", "location", "timeline") and session_state.conversation_state.stage == LeadStage.QUALIFIED):
                from app.services.agent_runtime.orchestrator import detect_turn_goal
                active_goal = detect_turn_goal(transcript, session_state.conversation_state, current_goal=session_state.conversation_state.goal)

            req_meta = {
                "phone": session_state.phone,
                "call_sid": session_state.call_sid,
            }
            if session_state.conversation_state.selected_property_id:
                req_meta["selected_property_id"] = session_state.conversation_state.selected_property_id
                req_meta["property_id"] = session_state.conversation_state.selected_property_id


            runtime_req = AgentRuntimeRequest(
                session_id=session_state.stream_sid or "unknown",
                turn_id=session_state.conversation_state.turn_count,
                lead_id=session_state.lead_id,
                user_utterance=transcript,
                conversation_context=conv_context,
                conversation_state=session_state.conversation_state,
                current_goal=active_goal,
                metadata=req_meta,
            )

            messages.append(HumanMessage(content=transcript))
            print(f"[Caller] {transcript}")

            # Phase 6: Persist user turn
            user_entry = {
                "role": "user",
                "text": transcript,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            session_state.transcript.append(user_entry)
            if session_state.stream_sid:
                session_state.track_background_task(
                    asyncio.create_task(
                        persistence.append_turn(
                            session_state.stream_sid,
                            "user",
                            transcript,
                        )
                    )
                )

            llm_start_time = time.perf_counter()

            first_llm_token_time: float | None = None
            first_sentence_time: float | None = None
            first_audio_sent_time: float | None = None

            chunker = SentenceChunker(min_chunk_len=10, max_chunk_len=120)
            full_response_parts: list[str] = []

            async def playback_worker():
                nonlocal first_audio_sent_time
                seq = 0
                try:
                    while True:
                        item = await playback_queue.get()
                        if item is None:
                            break

                        item_seq, chunk_text, tts_task = item

                        if not session_state.is_generation_current(gen_id):
                            break

                        audio = await tts_task
                        session_state.active_tts_tasks.discard(tts_task)

                        if not session_state.is_generation_current(gen_id):
                            break

                        if audio and session_state.stream_sid:
                            if seq == 0:
                                first_audio_sent_time = time.perf_counter()
                                ttft_ms = (first_llm_token_time - llm_start_time) * 1000 if first_llm_token_time else 0.0
                                ttfs_ms = (first_sentence_time - llm_start_time) * 1000 if first_sentence_time else 0.0
                                ttfa_ms = (first_audio_sent_time - stt_final_time) * 1000
                                session_state.latency_metrics = {
                                    "ttft_ms": round(ttft_ms, 1),
                                    "ttfs_ms": round(ttfs_ms, 1),
                                    "ttfa_ms": round(ttfa_ms, 1),
                                    "turn_count": session_state.conversation_state.turn_count,
                                    "barge_in_count": session_state.barge_in_count,
                                }
                                log_voice_event("tts_first_audio", {
                                    "session_id": session_state.stream_sid,
                                    "call_sid": session_state.call_sid,
                                    "turn_id": session_state.conversation_state.turn_count,
                                    "ttfa_ms": round(ttfa_ms, 1),
                                })
                                print(
                                    f"[Latency] TTFT: {ttft_ms:.1f}ms | "
                                    f"TTF-Sentence: {ttfs_ms:.1f}ms | "
                                    f"TTF-Audio: {ttfa_ms:.1f}ms"
                                )

                            session_state.assistant_is_speaking = True
                            mark_name = f"reply_gen_{gen_id}_{seq}"
                            pb_task = asyncio.create_task(
                                play_audio(
                                    ws, audio, session_state.stream_sid, mark_name, gen_id, session_state
                                )
                            )
                            session_state.current_playback_task = pb_task
                            await pb_task
                            seq += 1

                except asyncio.CancelledError:
                    pass
                finally:
                    if session_state.is_generation_current(gen_id):
                        session_state.assistant_is_speaking = False

            playback_worker_task = asyncio.create_task(playback_worker())
            seq_counter = 0

            log_voice_event("llm_started", {
                "session_id": session_state.stream_sid,
                "call_sid": session_state.call_sid,
                "turn_id": session_state.conversation_state.turn_count,
            })

            # Stream tokens incrementally from AgentRuntime (with timeout protection)
            try:
                async with asyncio.timeout(TURN_LLM_TIMEOUT_SECONDS):
                    async for event in (property_holder[0] or agent_runtime).run(runtime_req):
                        if not session_state.is_generation_current(gen_id):
                            break

                        if event.type == AgentRuntimeEventType.FINAL:
                            if event.payload and isinstance(event.payload, dict):
                                if "handoff" in event.payload:
                                    handoff = event.payload["handoff"]
                                    to_agent = handoff.get("to_agent")
                                    if to_agent:
                                        session_state.conversation_state.goal = to_agent
                                if "selected_property_id" in event.payload:
                                    session_state.conversation_state.selected_property_id = event.payload["selected_property_id"]
                                if event.payload.get("type") == "SITE_VISIT_BOOKED":
                                    session_state.conversation_state.site_visit_status = "booked"
                                    operational_metrics.record_booking()
                                elif event.payload.get("type") == "SITE_VISIT_CANCELLED":
                                    session_state.conversation_state.site_visit_status = "cancelled"
                            continue

                        if event.type == AgentRuntimeEventType.TRANSFER_REQUEST:
                            session_state.conversation_state.goal = "human_escalation"
                            operational_metrics.record_transfer_attempt()
                            log_voice_event("transfer_requested", {
                                "session_id": session_state.stream_sid,
                                "call_sid": session_state.call_sid,
                                "lead_id": session_state.lead_id,
                                "payload": event.payload,
                            })
                            payload = event.payload if isinstance(event.payload, dict) else {}
                            session_state.track_background_task(asyncio.create_task(_raise_call_item(
                                call_items.raise_human_requested,
                                call_ref=session_state.call_sid or session_state.stream_sid or "unknown",
                                lead_id=session_state.lead_id, phone=session_state.phone,
                                reason=str(payload.get("reason") or "caller_requested_human"),
                                priority=str(payload.get("priority") or "normal"),
                                last_words=session_state.conversation_state.last_user_utterance,
                            )))
                            continue

                        if event.type == AgentRuntimeEventType.ERROR:
                            # The runtime reports its own failures as events. They used to be dropped here, which
                            # left the caller in silence with nothing in the logs.
                            turn_error = event.error_message or "unknown error"
                            operational_metrics.record_llm_error()
                            log_voice_event("agent_error", {
                                "session_id": session_state.stream_sid,
                                "call_sid": session_state.call_sid,
                                "turn_id": session_state.conversation_state.turn_count,
                                "error_type": (event.metadata or {}).get("error_type"),
                                "error": turn_error[:300],
                            })
                            print(f"[Agent error] {(event.metadata or {}).get('error_type', '')}: {turn_error[:300]}")
                            continue

                        if event.type != AgentRuntimeEventType.TEXT_DELTA:
                            continue

                        token = event.text_delta
                        if not token:
                            continue

                        if first_llm_token_time is None:
                            first_llm_token_time = time.perf_counter()
                            log_voice_event("llm_first_token", {
                                "session_id": session_state.stream_sid,
                                "call_sid": session_state.call_sid,
                                "turn_id": session_state.conversation_state.turn_count,
                                "ttft_ms": round((first_llm_token_time - llm_start_time) * 1000, 1),
                            })

                        full_response_parts.append(token)
                        new_chunks = chunker.add_token(token)

                        for chunk in new_chunks:
                            if not chunk.strip():
                                continue
                            if first_sentence_time is None:
                                first_sentence_time = time.perf_counter()

                            tts_task = asyncio.create_task(tts(chunk))
                            session_state.active_tts_tasks.add(tts_task)
                            session_state.current_tts_task = tts_task
                            await playback_queue.put((seq_counter, chunk, tts_task))
                            seq_counter += 1
            except TimeoutError:
                timed_out = True
                print(f"[LLM timeout] no complete reply within {TURN_LLM_TIMEOUT_SECONDS:g}s")
                log_voice_event("llm_timeout", {
                    "session_id": session_state.stream_sid,
                    "call_sid": session_state.call_sid,
                    "turn_id": session_state.conversation_state.turn_count,
                })

            # Flush any remaining text at end of stream
            if session_state.is_generation_current(gen_id):
                for chunk in chunker.flush():
                    if not chunk.strip():
                        continue
                    if first_sentence_time is None:
                        first_sentence_time = time.perf_counter()

                    tts_task = asyncio.create_task(tts(chunk))
                    session_state.active_tts_tasks.add(tts_task)
                    session_state.current_tts_task = tts_task
                    await playback_queue.put((seq_counter, chunk, tts_task))
                    seq_counter += 1

                await playback_queue.put(None)
                await playback_worker_task

                full_reply = "".join(full_response_parts).strip()
                if full_reply:
                    messages.append(AIMessage(content=full_reply))
                    session_state.conversation_state.last_assistant_response = full_reply
                    session_state.conversation_state.turn_count += 1
                    print(f"[NEXUS] {full_reply}")

                    # Phase 15: Brochure-dispatched guard — detect closing line and set flag
                    _CLOSING_MARKER = "our site visit scheduling agent will call you back"
                    if _CLOSING_MARKER.lower() in full_reply.lower():
                        session_state.conversation_state.brochure_dispatched = True

                    # Phase 6: Persist assistant turn and update intermediate qualification state
                    asst_entry = {
                        "role": "assistant",
                        "text": full_reply,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                    session_state.transcript.append(asst_entry)
                    if session_state.stream_sid:
                        session_state.track_background_task(
                            asyncio.create_task(
                                persistence.append_turn(
                                    session_state.stream_sid,
                                    "assistant",
                                    full_reply,
                                )
                            )
                        )
                        session_state.track_background_task(
                            asyncio.create_task(
                                persistence.update_call_state(
                                    session_state.stream_sid,
                                    session_state.conversation_state,
                                )
                            )
                        )

                        # Phase 7: Periodic background summarization (non-blocking)
                        if (
                            session_state.conversation_state.turn_count > 0
                            and session_state.conversation_state.turn_count % memory_service.summary_interval_turns == 0
                        ):
                            session_state.track_background_task(
                                asyncio.create_task(
                                    memory_service.update_session_memory(
                                        session_id=session_state.stream_sid,
                                        state=session_state.conversation_state,
                                        turns=list(session_state.transcript),
                                        outcome="in_progress",
                                        lead_id=session_state.lead_id,
                                    )
                                )
                            )
                else:
                    # Nothing was said for this turn: the agent failed, timed out or returned no words.
                    # Never leave the caller in silence - say so and invite them to repeat.
                    log_voice_event("turn_no_reply", {
                        "session_id": session_state.stream_sid,
                        "call_sid": session_state.call_sid,
                        "turn_id": session_state.conversation_state.turn_count,
                        "error": (turn_error or "")[:300] or None,
                        "timed_out": timed_out,
                    })
                    print(f"[No reply] error={turn_error!r} timed_out={timed_out} - speaking the fallback line")
                    await speak_canned(TROUBLE_TEXT, gen_id, None)

        except asyncio.CancelledError:
            session_state.assistant_is_speaking = False
            if playback_worker_task and not playback_worker_task.done():
                playback_worker_task.cancel()
        except Exception as e:
            session_state.assistant_is_speaking = False
            operational_metrics.record_llm_error()
            print(f"[LLM/TTS streaming error] {type(e).__name__}: {e}")
            if session_state.is_generation_current(gen_id):
                await speak_canned(TROUBLE_TEXT, gen_id, None)
        finally:
            for task in list(session_state.active_tts_tasks):
                if not task.done():
                    task.cancel()
            session_state.active_tts_tasks.clear()

    async def receiver():
        try:
            async for raw in ws.iter_text():
                # Live pilot safeguard: Maximum call duration enforcement
                if settings.estate360_live_call_pilot:
                    elapsed = time.perf_counter() - call_start_time
                    if elapsed > settings.estate360_max_pilot_call_duration_seconds:
                        log_voice_event("pilot_call_max_duration_exceeded", {
                            "session_id": session_state.stream_sid,
                            "call_sid": session_state.call_sid,
                            "elapsed": elapsed,
                            "limit": settings.estate360_max_pilot_call_duration_seconds,
                        })
                        stop_event.set()
                        break

                msg = json.loads(raw)
                event = msg.get("event")

                if event == "start":
                    start_info = msg["start"]
                    custom = start_info.get("customParameters") or {}
                    session_state.call_sid = start_info.get("callSid") or custom.get("call_sid") or session_state.call_sid
                    session_state.lead_id = validate_lead_id(custom.get("lead_id")) or session_state.lead_id
                    session_state.phone = custom.get("from") or session_state.phone
                    if session_state.lead_id:
                        session_state.conversation_state.lead_id = session_state.lead_id
                    session_state.stream_sid = start_info["streamSid"]
                    session_state.conversation_state.session_id = session_state.stream_sid
                    log_voice_event("call_started", {
                        "session_id": session_state.stream_sid,
                        "call_sid": session_state.call_sid,
                        "phone": session_state.phone,
                        "lead_id": session_state.lead_id,
                    })

                    # Phase 6: Start durable call record
                    session_state.track_background_task(
                        asyncio.create_task(
                            persistence.start_call(
                                call_id=session_state.stream_sid,
                                stream_sid=session_state.stream_sid,
                                call_sid=session_state.call_sid,
                                phone=session_state.phone,
                                lead_id=session_state.lead_id,
                            )
                        )
                    )

                    # Load lead document from MongoDB to populate stage & preferences
                    try:
                        from bson import ObjectId
                        from app.db.mongo import get_db as _db
                        from app.services.lead.dedup import normalize_phone
                        _q = {}
                        if session_state.lead_id and ObjectId.is_valid(session_state.lead_id):
                            _q = {"_id": ObjectId(session_state.lead_id)}
                        elif session_state.phone:
                            _q = {"phone": normalize_phone(session_state.phone)}
                        if _q:
                            ldoc = await _db().leads.find_one(_q)
                            if ldoc:
                                session_state.lead_id = str(ldoc["_id"])
                                session_state.conversation_state.lead_id = session_state.lead_id
                                cs = ldoc.get("customer_state", {})
                                raw_stage = cs.get("stage", LeadStage.NEW.value)
                                if raw_stage in LeadStage._value2member_map_:
                                    session_state.conversation_state.stage = LeadStage(raw_stage)
                                session_state.conversation_state.configuration = cs.get("configuration_preference")
                                session_state.conversation_state.location = cs.get("location_preference")
                                session_state.conversation_state.budget_min = cs.get("budget_min")
                                session_state.conversation_state.budget_max = cs.get("budget_max")
                                if raw_stage == LeadStage.QUALIFIED.value or custom.get("purpose") in ("property_call", "site_visit"):
                                    session_state.conversation_state.goal = "site_visit"
                                    print(f"[Voice] Lead {session_state.lead_id} is in QUALIFIED stage. Initializing Site Visit Scheduling mode.")
                    except Exception as e:
                        print(f"[LeadInit] Could not load lead state: {e}")

                    # Phase 7: Cross-call memory - Load prior memory summary for returning caller
                    async def init_session_memory():
                        try:
                            prior = await memory_service.load_prior_memory(
                                lead_id=session_state.lead_id,
                                phone=session_state.phone,
                            )
                            if prior:
                                session_state.conversation_state.conversation_summary = prior
                        except Exception as e:
                            print(f"[Memory] Failed to load prior memory: {e}")

                    session_state.track_background_task(asyncio.create_task(init_session_memory()))

                    # A call we placed to confirm which emailed home the lead wants gets its own deterministic
                    # conversation (property_call/session.py). Without one - nothing to present, or a manual call -
                    # it falls back to the general voice agent in site-visit mode.
                    if custom.get("purpose") == property_call.PURPOSE and session_state.lead_id:
                        try:
                            from app.db.mongo import get_db as _db
                            property_holder[0] = await property_call.build_session(_db(), session_state.lead_id)
                        except Exception as e:
                            print(f"[PropertyCall] Could not prepare the call: {e}")
                        log_voice_event("property_call_started" if property_holder[0] else "property_call_unavailable", {
                            "session_id": session_state.stream_sid, "lead_id": session_state.lead_id,
                        })
                    if property_holder[0] is None and custom.get("purpose") in (property_call.PURPOSE, "site_visit"):
                        session_state.conversation_state.goal = "site_visit"
                        log_voice_event("site_visit_call_started", {
                            "session_id": session_state.stream_sid, "lead_id": session_state.lead_id,
                        })

                    gen_id = session_state.current_generation_id
                    session_state.current_generation_task = asyncio.create_task(
                        deliver_disclosure(gen_id)
                    )

                elif event == "media":
                    # Full-duplex: ALWAYS forward audio to Deepgram even while assistant speaks
                    if dg_ws_holder[0]:
                        chunk = base64.b64decode(msg["media"]["payload"])
                        try:
                            await dg_ws_holder[0].send(chunk)
                        except Exception:
                            pass

                elif event == "mark":
                    mark_name = msg.get("mark", {}).get("name", "")
                    if f"gen_{session_state.current_generation_id}" in mark_name:
                        session_state.assistant_is_speaking = False

                elif event == "stop":
                    stop_event.set()
                    break

        except Exception:
            stop_event.set()
        finally:
            # The Twilio side is finished; close Deepgram now so the call is finalized promptly
            # instead of waiting for Deepgram's own idle timeout.
            stop_event.set()
            if dg_ws_holder[0]:
                try:
                    await dg_ws_holder[0].close()
                except Exception:
                    pass

    async def keepalive():
        try:
            while not stop_event.is_set():
                await asyncio.sleep(5)
                if dg_ws_holder[0]:
                    try:
                        await dg_ws_holder[0].send(json.dumps({"type": "KeepAlive"}))
                    except Exception:
                        break
        except asyncio.CancelledError:
            pass

    async def speak_canned(text: str, gen_id: int, heard: str | None):
        """Speaks a fixed line (no LLM) and records it; used to ask the caller to repeat. `heard` is what
        the caller said that was unclear, or None when the line is our own fallback (nothing to record of theirs)."""
        try:
            session_state.assistant_is_speaking = True
            tts_task = asyncio.create_task(tts(text))
            session_state.active_tts_tasks.add(tts_task)
            session_state.current_tts_task = tts_task
            audio = await tts_task
            session_state.active_tts_tasks.discard(tts_task)

            if not session_state.is_generation_current(gen_id):
                session_state.assistant_is_speaking = False
                return

            if audio and session_state.stream_sid:
                playback_task = asyncio.create_task(
                    play_audio(ws, audio, session_state.stream_sid, f"reprompt_gen_{gen_id}", gen_id, session_state)
                )
                session_state.current_playback_task = playback_task
                await playback_task
            else:
                session_state.assistant_is_speaking = False

            now = datetime.now(timezone.utc).isoformat()
            lines = ([("user", f"[unclear] {heard}")] if heard is not None else []) + [("assistant", text)]
            for role, line in lines:
                session_state.transcript.append({"role": role, "text": line, "timestamp": now})
                if session_state.stream_sid:
                    session_state.track_background_task(
                        asyncio.create_task(persistence.append_turn(session_state.stream_sid, role, line))
                    )
        except asyncio.CancelledError:
            session_state.assistant_is_speaking = False
        except Exception as e:
            session_state.assistant_is_speaking = False
            print(f"[Reprompt error] {e}")

    async def transcriber():
        dg_ws = dg_ws_holder[0]
        # Deepgram splits one spoken sentence into several finals at every short pause. Hold them
        # for a moment and answer the whole utterance once, instead of replying to each fragment.
        pending: list[tuple[str, float]] = []
        flush_task: asyncio.Task | None = None
        reprompts_in_row = 0
        last_final_time = 0.0

        def cancel_flush():
            nonlocal flush_task
            if flush_task and not flush_task.done():
                flush_task.cancel()
            flush_task = None

        async def dispatch_pending():
            nonlocal flush_task, reprompts_in_row
            await asyncio.sleep(settings.estate360_voice_turn_merge_window_seconds)
            parts = list(pending)
            pending.clear()
            flush_task = None
            if not parts:
                return

            text = " ".join(t for t, _ in parts)
            words = sum(len(t.split()) for t, _ in parts) or 1
            confidence = sum(c * len(t.split()) for t, c in parts) / words
            log_voice_event("stt_final", {
                "session_id": session_state.stream_sid,
                "call_sid": session_state.call_sid,
                "length": len(text),
                "fragments": len(parts),
                "confidence": round(confidence, 3),
            })

            session_state.current_generation_id += 1
            gen_id = session_state.current_generation_id

            if confidence < settings.estate360_voice_min_stt_confidence and reprompts_in_row < 2:
                reprompts_in_row += 1
                print(f"[Caller unclear] confidence={confidence:.2f} heard={text!r}")
                log_voice_event("stt_low_confidence", {
                    "session_id": session_state.stream_sid,
                    "call_sid": session_state.call_sid,
                    "confidence": round(confidence, 3),
                })
                session_state.current_generation_task = asyncio.create_task(
                    speak_canned(REPROMPT_TEXT, gen_id, text)
                )
                return

            reprompts_in_row = 0
            session_state.current_generation_task = asyncio.create_task(
                process_turn(text, gen_id, last_final_time)
            )

        try:
            async for raw in dg_ws:
                if stop_event.is_set():
                    break
                try:
                    result = json.loads(raw)
                except Exception:
                    continue

                alts = result.get("channel", {}).get("alternatives", [])
                if not alts:
                    continue

                transcript = alts[0].get("transcript", "").strip()
                confidence = float(alts[0].get("confidence", 1.0) or 0.0)
                is_final = result.get("is_final", False)

                if not transcript:
                    continue

                # Barge-in: user began speaking while assistant is speaking
                if session_state.assistant_is_speaking and is_meaningful_speech(transcript):
                    print(f"[Barge-in] Interruption detected: {transcript!r}")
                    session_state.request_interruption()
                    operational_metrics.record_barge_in()
                    log_voice_event("barge_in", {
                        "session_id": session_state.stream_sid,
                        "call_sid": session_state.call_sid,
                        "barge_in_count": session_state.barge_in_count,
                    })
                    await session_state.send_clear(ws)

                if not is_final:
                    session_state.user_is_speaking = True
                    if is_meaningful_speech(transcript):
                        cancel_flush()  # caller is still talking: keep collecting
                    continue

                # Final transcript received for caller utterance
                session_state.user_is_speaking = False
                session_state.interruption_requested = False

                if not is_meaningful_speech(transcript):
                    continue

                pending.append((transcript, confidence))
                last_final_time = time.perf_counter()
                cancel_flush()
                flush_task = session_state.track_background_task(asyncio.create_task(dispatch_pending()))

        except asyncio.CancelledError:
            pass
        except Exception as e:
            operational_metrics.record_stt_error()
            print(f"[Transcriber error] {e}")
        finally:
            cancel_flush()

    call_error = False
    call_error_detail = ""
    try:
        async with ws_connect(
            DG_STT_URL,
            additional_headers={"Authorization": f"Token {DEEPGRAM_API_KEY}"},
        ) as dg_ws:
            dg_ws_holder[0] = dg_ws
            ka_task = asyncio.create_task(keepalive())
            try:
                await asyncio.gather(
                    receiver(),
                    transcriber(),
                )
            finally:
                stop_event.set()
                ka_task.cancel()
                session_state.request_interruption()
    except Exception as e:
        call_error = True
        call_error_detail = f"{type(e).__name__}: {e}"[:200]
        operational_metrics.record_stt_error()
        log_voice_event("call_error", {
            "session_id": session_state.stream_sid,
            "call_sid": session_state.call_sid,
            "error": str(e),
        })
        print(f"[Deepgram connection error] {e}")
    finally:
        voice_call_limiter.release(str(session_id))
        call_duration_s = round(time.perf_counter() - call_start_time, 2)
        operational_metrics.record_call_end(str(session_id), duration=call_duration_s, success=not call_error)
        session_state.latency_metrics["call_duration_s"] = call_duration_s
        session_state.latency_metrics["barge_in_count"] = session_state.barge_in_count

        # A broken call needs a person to call back. This runs even if Twilio's "start" event was
        # never read (e.g. Deepgram refused the connection), so the caller may be unidentified.
        if call_error:
            await _raise_call_item(
                call_items.raise_call_failed,
                call_ref=session_state.call_sid or session_state.stream_sid or f"ws-{session_id}",
                lead_id=session_state.lead_id, phone=session_state.phone, detail=call_error_detail,
            )

        # Phase 6: Finalize call record and lead synchronization
        if session_state.stream_sid and not session_state.completed:
            session_state.completed = True
            missing = get_missing_slots(session_state.conversation_state)
            if call_error:
                outcome = CallOutcome.AGENT_ERROR
            elif not missing:
                outcome = CallOutcome.COMPLETED
            else:
                outcome = CallOutcome.CALLER_DISCONNECTED

            # Phase 7: Final conversation summarization before completing the call
            outcome_str = outcome.value if hasattr(outcome, "value") else str(outcome)
            try:
                await memory_service.update_session_memory(
                    session_id=session_state.stream_sid,
                    state=session_state.conversation_state,
                    turns=list(session_state.transcript),
                    outcome=outcome_str,
                    lead_id=session_state.lead_id,
                )
            except Exception as e:
                log_voice_event("memory_failure", {
                    "session_id": session_state.stream_sid,
                    "call_sid": session_state.call_sid,
                    "error": str(e),
                })
                print(f"[Memory] Error in final call summarization: {e}")

            try:
                await persistence.complete_call(
                    call_id=session_state.stream_sid,
                    state=session_state.conversation_state,
                    transcript=session_state.transcript,
                    outcome=outcome,
                    metrics=session_state.latency_metrics,
                )
            except Exception as e:
                log_voice_event("mongo_failure", {
                    "session_id": session_state.stream_sid,
                    "call_sid": session_state.call_sid,
                    "error": str(e),
                })
                print(f"[VoicePersistence] Error finalizing call: {e}")

        # Deterministic session memory and background tasks cleanup
        if session_state.stream_sid:
            memory_service.cleanup_session(session_state.stream_sid)

        if property_holder[0] is not None:
            try:
                from app.db.mongo import get_db as _db
                summary = await property_holder[0].close()
                await property_call.record_call_end(_db(), session_state.lead_id, summary, call_sid=session_state.call_sid)
                if session_state.stream_sid:
                    await _db().call_records.update_one(
                        {"$or": [{"call_id": session_state.stream_sid}, {"stream_sid": session_state.stream_sid}]},
                        {"$set": {"purpose": property_call.PURPOSE, "property_call": summary}},
                    )
            except Exception as e:
                print(f"[PropertyCall] Could not record how the call went: {e}")

        session_state.cleanup_all_tasks()

        log_voice_event("call_ended", {
            "session_id": session_state.stream_sid,
            "call_sid": session_state.call_sid,
            "duration_s": call_duration_s,
            "barge_in_count": session_state.barge_in_count,
        })


