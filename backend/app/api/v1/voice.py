"""Voice and Telephony endpoints.
Handles incoming Twilio webhooks for TwiML and WebSocket media streams.
"""
import asyncio
import base64
import json
import time

import httpx
from fastapi import APIRouter, WebSocket, Request, Response
from websockets.asyncio.client import connect as ws_connect
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.config import settings
from app.services.voice.llm import get_llm
from app.services.voice.prompts import DISCLOSURE_STATEMENT, build_system_prompt

router = APIRouter()

# ─── Config ───────────────────────────────────────────────────────────────────
DEEPGRAM_API_KEY = settings.estate360_deepgram_api_key
SEND_CHUNK_SIZE = 4000
SILENCE_1SEC = b"\x7f" * 8000

DG_STT_URL = (
    "wss://api.deepgram.com/v1/listen"
    "?encoding=mulaw"
    "&sample_rate=8000"
    "&channels=1"
    "&endpointing=400"
    "&interim_results=false"
    "&smart_format=true"
)

DG_TTS_URL = (
    "https://api.deepgram.com/v1/speak"
    "?model=aura-asteria-en"
    "&encoding=mulaw"
    "&sample_rate=8000"
    "&container=none"
)


@router.api_route("/twiml", methods=["GET", "POST"])
async def get_twiml(request: Request):
    """Twilio Webhook: Instructs Twilio to open a WebSocket media stream."""
    host = request.headers.get("host")
    # API router uses /api/v1/voice prefix, so the stream URL is wss://host/api/v1/voice/media-stream
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{host}/api/v1/voice/media-stream" />
    </Connect>
    <Pause length="120"/>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


async def tts(text: str) -> bytes:
    """Convert text to mulaw 8kHz audio via Deepgram Aura TTS."""
    try:
        headers = {
            "Authorization": f"Token {DEEPGRAM_API_KEY}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(DG_TTS_URL, headers=headers, json={"text": text})
            if resp.status_code == 200:
                return resp.content
            print(f"[TTS Error {resp.status_code}] {resp.text[:200]}")
    except Exception as e:
        print(f"[TTS Exception] {e}")
    return b""


async def play_audio(ws: WebSocket, audio_bytes: bytes, stream_sid: str, mark_name: str):
    """Sends audio to Twilio as fast as possible in packets, then sends a mark."""
    for i in range(0, len(audio_bytes), SEND_CHUNK_SIZE):
        chunk = audio_bytes[i:i + SEND_CHUNK_SIZE]
        await ws.send_text(json.dumps({
            "event": "media",
            "streamSid": stream_sid,
            "media": {
                "payload": base64.b64encode(chunk).decode("ascii")
            }
        }))
    await ws.send_text(json.dumps({
        "event": "mark",
        "streamSid": stream_sid,
        "mark": {"name": mark_name}
    }))


@router.websocket("/media-stream")
async def media_stream(ws: WebSocket):
    """Main Twilio Media Stream WebSocket handler."""
    await ws.accept()
    print("\n[Twilio] ✓ WebSocket connected")

    stream_sid: str | None = None
    messages: list = []
    llm = get_llm(temperature=0.3)
    system_prompt = build_system_prompt(
        lead_name="Caller",
        stage="New",
        memory_summary=None,
        existing_preferences={},
        max_turns=10,
    )
    stop_event = asyncio.Event()
    is_speaking = False
    playback_done = asyncio.Event()
    playback_done.set()
    dg_ws_holder = [None]

    async def receiver():
        nonlocal stream_sid, is_speaking
        try:
            async for raw in ws.iter_text():
                msg = json.loads(raw)
                event = msg.get("event")

                if event == "start":
                    stream_sid = msg["start"]["streamSid"]
                    is_speaking = True
                    playback_done.clear()
                    audio = await tts(DISCLOSURE_STATEMENT)
                    if audio:
                        await play_audio(ws, audio, stream_sid, "disclosure")
                    else:
                        playback_done.set()
                    messages.append(AIMessage(content=DISCLOSURE_STATEMENT))

                elif event == "media":
                    if not is_speaking and dg_ws_holder[0]:
                        chunk = base64.b64decode(msg["media"]["payload"])
                        try:
                            await dg_ws_holder[0].send(chunk)
                        except Exception:
                            pass

                elif event == "mark":
                    is_speaking = False
                    playback_done.set()

                elif event == "stop":
                    stop_event.set()
                    break

        except Exception:
            stop_event.set()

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

    async def transcriber():
        nonlocal is_speaking
        dg_ws = dg_ws_holder[0]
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
                is_final = result.get("is_final", False)

                if not transcript or not is_final:
                    continue

                if is_speaking:
                    continue

                messages.append(HumanMessage(content=transcript))
                print(f"[Caller] {transcript}")

                try:
                    prompt = [SystemMessage(content=system_prompt)] + messages[-8:]
                    ai_resp = await asyncio.to_thread(llm.invoke, prompt)
                    reply = ai_resp.content.strip()

                    if "<think>" in reply and "</think>" in reply:
                        reply = reply.split("</think>", 1)[-1].strip()

                    messages.append(AIMessage(content=reply))
                    print(f"[NEXUS] {reply}")

                    is_speaking = True
                    playback_done.clear()
                    audio = await tts(reply)
                    if audio and stream_sid:
                        await play_audio(ws, audio, stream_sid, f"reply_{len(messages)}")
                    else:
                        is_speaking = False
                        playback_done.set()

                except Exception as e:
                    is_speaking = False
                    playback_done.set()
                    print(f"[LLM/TTS error] {e}")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[Transcriber error] {e}")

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
    except Exception as e:
        print(f"[Deepgram connection error] {e}")
