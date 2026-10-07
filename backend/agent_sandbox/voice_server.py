"""NEXUS Real-Time Interactive Voice Server — v5 (Smooth Audio)
================================================================
Root cause of choppy audio in v4:
  asyncio.sleep(0.020) is imprecise on Windows (~15.6ms resolution).
  Chunks arrived in irregular bursts causing jitter.

Fix: Send audio to Twilio as fast as possible in larger packets.
Twilio has its OWN internal jitter buffer that paces playback smoothly.
We use Twilio's 'mark' event to know when playback finishes.
"""

import asyncio
import base64
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

import httpx
from websockets.asyncio.client import connect as ws_connect
from fastapi import FastAPI, WebSocket, Request, Response
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agent_sandbox.llm import get_llm
from agent_sandbox.prompts import DISCLOSURE_STATEMENT, build_system_prompt

# ─── Config ───────────────────────────────────────────────────────────────────
DEEPGRAM_API_KEY = os.getenv("ESTATE360_DEEPGRAM_API_KEY", "")

# Twilio allows up to 8000 bytes per media message payload (1 second of audio).
# We use ~4000 bytes (~500ms) per message for a good balance.
SEND_CHUNK_SIZE = 4000
SILENCE_1SEC    = b"\x7f" * 8000  # 1 second of mulaw silence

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

app = FastAPI(title="NEXUS Voice Agent v5")


@app.get("/")
async def root():
    return {"status": "online", "service": "NEXUS Voice Agent v5"}


@app.api_route("/twiml", methods=["GET", "POST"])
async def get_twiml(request: Request):
    host = request.headers.get("host")
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{host}/media-stream" />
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
                duration_ms = len(resp.content) // 8  # 8 bytes per ms at 8kHz mulaw
                print(f"[TTS] {len(resp.content)} bytes ({duration_ms}ms) for: {text[:50]}...")
                return resp.content
            print(f"[TTS Error {resp.status_code}] {resp.text[:200]}")
    except Exception as e:
        print(f"[TTS Exception] {e}")
    return b""


async def play_audio(ws: WebSocket, audio_bytes: bytes, stream_sid: str, mark_name: str):
    """Sends audio to Twilio as fast as possible in ~500ms packets.
    
    Twilio buffers and paces playback internally — we do NOT add sleeps.
    After all audio is sent, we send a 'mark' event. Twilio will fire
    a 'mark' event back when playback is complete.
    """
    for i in range(0, len(audio_bytes), SEND_CHUNK_SIZE):
        chunk = audio_bytes[i:i + SEND_CHUNK_SIZE]
        await ws.send_text(json.dumps({
            "event": "media",
            "streamSid": stream_sid,
            "media": {
                "payload": base64.b64encode(chunk).decode("ascii")
            }
        }))

    # Send a mark so Twilio tells us when playback finishes
    await ws.send_text(json.dumps({
        "event": "mark",
        "streamSid": stream_sid,
        "mark": {"name": mark_name}
    }))

    duration_ms = len(audio_bytes) // 8
    print(f"[Audio] Queued {len(audio_bytes)} bytes ({duration_ms}ms) with mark '{mark_name}'")


@app.websocket("/media-stream")
async def media_stream(ws: WebSocket):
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

    # Event set when Twilio confirms playback finished (via mark event)
    playback_done = asyncio.Event()
    playback_done.set()  # initially not playing anything

    dg_ws_holder = [None]  # mutable reference for sharing across tasks

    # ── Task 1: Receive from Twilio, forward audio to Deepgram ────────────────
    async def receiver():
        nonlocal stream_sid, is_speaking
        try:
            async for raw in ws.iter_text():
                msg = json.loads(raw)
                event = msg.get("event")

                if event == "start":
                    stream_sid = msg["start"]["streamSid"]
                    print(f"[Twilio] ✓ Stream SID: {stream_sid}")

                    # Play mandatory disclosure immediately
                    is_speaking = True
                    playback_done.clear()
                    print("[Disclosure] Generating TTS...")
                    audio = await tts(DISCLOSURE_STATEMENT)
                    if audio:
                        await play_audio(ws, audio, stream_sid, "disclosure")
                    else:
                        print("[Disclosure] WARNING: TTS returned empty!")
                        playback_done.set()
                    messages.append(AIMessage(content=DISCLOSURE_STATEMENT))

                elif event == "media":
                    # Only forward caller audio to STT when agent is NOT speaking
                    if not is_speaking and dg_ws_holder[0]:
                        chunk = base64.b64decode(msg["media"]["payload"])
                        try:
                            await dg_ws_holder[0].send(chunk)
                        except Exception as e:
                            print(f"[DG send err] {e}")

                elif event == "mark":
                    # Twilio confirms audio playback finished
                    mark_name = msg.get("mark", {}).get("name", "")
                    print(f"[Twilio] ✓ Playback complete: '{mark_name}'")
                    is_speaking = False
                    playback_done.set()

                elif event == "stop":
                    print("[Twilio] Stream stopped.")
                    stop_event.set()
                    break

        except Exception as e:
            print(f"[Receiver error] {e}")
            stop_event.set()

    # ── Task 2: Deepgram KeepAlive ────────────────────────────────────────────
    async def keepalive():
        """Send KeepAlive to Deepgram every 5s to prevent idle timeout."""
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

    # ── Task 3: Receive transcripts → LLM → TTS → Twilio ────────────────────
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

                # Ignore transcripts while agent is still speaking (echo safety)
                if is_speaking:
                    print(f"[Ignored echo] {transcript}")
                    continue

                print(f"\n[Caller] {transcript}")
                messages.append(HumanMessage(content=transcript))

                try:
                    # LLM call in thread pool
                    prompt = [SystemMessage(content=system_prompt)] + messages[-8:]
                    t0 = time.time()
                    ai_resp = await asyncio.to_thread(llm.invoke, prompt)
                    reply = ai_resp.content.strip()
                    elapsed = time.time() - t0

                    # Strip <think>...</think> blocks (Qwen model)
                    if "<think>" in reply and "</think>" in reply:
                        reply = reply.split("</think>", 1)[-1].strip()

                    print(f"[NEXUS] ({elapsed:.1f}s) {reply}")
                    messages.append(AIMessage(content=reply))

                    # TTS and play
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

    # ── Connect to Deepgram and run all tasks ────────────────────────────────
    print("[Deepgram] Connecting to STT...")
    try:
        async with ws_connect(
            DG_STT_URL,
            additional_headers={"Authorization": f"Token {DEEPGRAM_API_KEY}"},
        ) as dg_ws:
            print("[Deepgram] ✓ STT Connected")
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
                print("[Session] Ended.")

    except Exception as e:
        print(f"[Deepgram connection error] {e}")


if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 55)
    print("  NEXUS Voice Server v5 — Starting on port 8000")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
