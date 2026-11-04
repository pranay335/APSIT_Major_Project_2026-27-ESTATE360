"""NEXUS Real-Time Interactive Voice Server — supervisor-backed (v6).
====================================================================
Transport (unchanged): Twilio Media Streams ⇄ Deepgram Live STT ⇄ Deepgram
Aura TTS, Twilio mark events, Deepgram + Twilio keepalives, echo guard.

What changed: the brain. v5 called the LLM directly (raw llm.invoke), which
meant the voice channel bypassed the agent graph entirely — no disclosure
guarantee, no human-transfer gate, no subagents, no memory. v6 drives every
caller turn through the LangGraph SUPERVISOR (agent_sandbox/graph.py):

  caller transcript → step_turn() → supervisor routes to exactly one
  subagent (qualification / property / site_visit / quotation / followup /
  escalation) → governance_check → spoken reply → TTS → Twilio.

The active subagent follows the lead stage (MULTI_AGENT_PLAN.md):
  New/Contacted → qualification · Qualified → site_visit →
  Site Visit Completed → quotation. Pass ?lead_stage= / ?lead_name= on /twiml.
"""
import asyncio
import base64
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

import httpx
from websockets.asyncio.client import connect as ws_connect
from fastapi import FastAPI, WebSocket, Request, Response
from agent_sandbox.graph import build_initial_state, deliver_disclosure, step_turn, summarize_call
from agent_sandbox.prompts import DISCLOSURE_STATEMENT

# ─── Config ───────────────────────────────────────────────────────────────────
DEEPGRAM_API_KEY = os.getenv("ESTATE360_DEEPGRAM_API_KEY", "")

# Twilio allows up to 8000 bytes per media message payload (1 second of audio).
# We use ~4000 bytes (~500ms) per message for a good balance.
SEND_CHUNK_SIZE = 4000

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

app = FastAPI(title="NEXUS Voice Agent (supervisor-backed)")


@app.get("/")
async def root():
    return {"status": "online", "service": "NEXUS Voice Agent (supervisor v1)"}


@app.api_route("/twiml", methods=["GET", "POST"])
async def get_twiml(request: Request):
    host = request.headers.get("host")
    # Carry lead context through to the media stream (MULTI_AGENT_PLAN router).
    passthrough = {}
    for key in ("lead_id", "lead_name", "lead_stage"):
        value = request.query_params.get(key)
        if value:
            passthrough[key] = value
    stream_url = f"wss://{host}/media-stream"
    if passthrough:
        stream_url += "?" + urlencode(passthrough)
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{stream_url}" />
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

    # Lead context rides the stream URL query string (see /twiml above).
    query = dict(ws.query_params) if hasattr(ws, "query_params") else {}
    lead_name = query.get("lead_name", "Caller")
    lead_stage = query.get("lead_stage", "New")
    print(f"[Supervisor] lead={lead_name!r} stage={lead_stage!r}")

    # One long-lived supervisor state per call (§6 session memory).
    call_state = build_initial_state(lead_name=lead_name, lead_stage=lead_stage)
    call_state["voice_style"] = True
    # Mandatory disclosure first — hard-coded, never LLM (FR-GOV-003).
    call_state.update(deliver_disclosure(call_state))
    turn_counter = 0

    stream_sid: str | None = None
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
                    stream_sid_holder["sid"] = stream_sid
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

    # ── Task 3: transcripts → SUPERVISOR → TTS → Twilio ──────────────────────
    async def transcriber():
        nonlocal is_speaking, turn_counter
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

                try:
                    # ── SUPERVISOR TURN (LangGraph, runs in a thread) ──
                    t0 = time.time()
                    reply, call_ended = await asyncio.to_thread(
                        step_turn, call_state, transcript
                    )
                    elapsed = time.time() - t0
                    turn_counter += 1

                    print(
                        f"[NEXUS/{call_state.get('active_agent')}"
                        f"/{call_state.get('nba_action')}] ({elapsed:.1f}s) {reply}"
                    )

                    # TTS and play
                    is_speaking = True
                    playback_done.clear()
                    audio = await tts(reply)
                    if audio and stream_sid:
                        await play_audio(ws, audio, stream_sid, f"reply_{turn_counter}")
                    else:
                        is_speaking = False
                        playback_done.set()

                    if call_ended or call_state.get("outcome") in (
                        "human_transferred", "opted_out",
                    ):
                        # Fold the call into running memory (§6) for the next contact.
                        try:
                            summary = await asyncio.to_thread(summarize_call, dict(call_state))
                            if summary.get("memory_summary"):
                                print(f"[Memory] {summary['memory_summary'][:120]}...")
                        except Exception as e:
                            print(f"[Memory error] {e}")
                        print(f"[Supervisor] Call ended: {call_state.get('outcome')}")

                except Exception as e:
                    is_speaking = False
                    playback_done.set()
                    print(f"[Supervisor error] {e}")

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
            silence_task = asyncio.create_task(_silence_keepalive(ws, stream_sid_holder := {}, stop_event))
            try:
                await asyncio.gather(
                    receiver(),
                    transcriber(),
                )
            finally:
                stop_event.set()
                ka_task.cancel()
                silence_task.cancel()
                print("[Session] Ended.")

    except Exception as e:
        print(f"[Deepgram connection error] {e}")


async def _silence_keepalive(ws: WebSocket, holder: dict, stop_event: asyncio.Event):
    """Twilio drops calls with no media for a while — send mulaw silence (\x7f)
    every 3s while nobody is speaking to keep the line active."""
    try:
        while not stop_event.is_set():
            await asyncio.sleep(3)
            sid = holder.get("sid")
            if sid and not stop_event.is_set():
                try:
                    await ws.send_text(json.dumps({
                        "event": "media",
                        "streamSid": sid,
                        "media": {"payload": base64.b64encode(b"\x7f" * 800).decode("ascii")},
                    }))
                except Exception:
                    break
    except asyncio.CancelledError:
        pass


if __name__ == "__main__":
    import uvicorn
    print("\n" + "=" * 55)
    print("  NEXUS Voice Server (supervisor-backed) — port 8000")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
