# NEXUS Agent Sandbox (Archived)

> **Note:** The real-time voice pipeline built in this sandbox has been successfully integrated into the main FastAPI application (under `backend/app/api/v1/voice.py` and `backend/app/services/voice/`). 
> This folder is preserved as a standalone development and testing environment for the NEXUS AI Voice Agent.

This sandbox contains the full real-time bidirectional AI voice pipeline using **Twilio Media Streams**, **Deepgram Live STT**, **Groq (Qwen) LLM**, and **Deepgram Aura TTS**.

## File Structure

```
agent_sandbox/
├── __init__.py        — Package marker
├── config.py          — Reads backend/.env
├── llm.py             — Lazy ChatGroq factory (@lru_cache)
├── prompts.py         — Versioned, layered prompt blocks
├── graph.py           — Text-based LangGraph state machine 
├── cli_tester.py      — Interactive terminal chat tester
├── voice_server.py    — Standalone FastAPI real-time voice server (Twilio WebSockets)
└── make_call.py       — Script to trigger outbound calls via Twilio REST API
```

## Prerequisites

1. Add your API keys and Twilio credentials in `backend/.env`:
   ```env
   ESTATE360_GROQ_API_KEY=gsk_...
   ESTATE360_DEEPGRAM_API_KEY=...
   ESTATE360_TELEPHONY_ACCOUNT_SID=AC...
   ESTATE360_TELEPHONY_AUTH_TOKEN=...
   ESTATE360_TWILIO_FROM_NUMBER=+1...
   ESTATE360_TEST_TARGET_NUMBER=+91...
   ```

2. Dependencies must be installed in your `.venv`:
   ```powershell
   & ".venv\Scripts\python.exe" -m pip install langchain-groq langgraph langchain-core python-dotenv twilio deepgram-sdk websockets fastapi uvicorn httpx
   ```

## Running the Voice Agent (Standalone)

You will need three terminal windows running in the `backend/` directory:

**Terminal 1: Start the Voice Server**
```powershell
& ".venv\Scripts\python.exe" agent_sandbox/voice_server.py
```

**Terminal 2: Start ngrok**
Twilio needs a public URL to reach your local server.
```powershell
.\ngrok.exe http 8000
```
*(Copy the `https://xxxx.ngrok-free.dev` URL it generates)*

**Terminal 3: Trigger the Call**
Run the call script with your ngrok URL.
```powershell
& ".venv\Scripts\python.exe" agent_sandbox/make_call.py --ngrok "https://xxxx.ngrok-free.dev"
```

Your phone will ring, and you can speak directly to NEXUS!

## Key Voice Pipeline Features (v5)

1. **Jitter Buffer Support:** We send audio packets at full speed to Twilio and let Twilio's internal jitter buffer smoothly pace the playback.
2. **Echo Prevention:** Uses Twilio `mark` events and an `is_speaking` flag to automatically mute the STT while the agent is generating speech. This prevents the agent from transcribing its own voice.
3. **Deepgram KeepAlive:** A dedicated background task sends `{"type": "KeepAlive"}` to Deepgram every 5 seconds to prevent the WebSocket from timing out while waiting for user input or LLM generation.
4. **Twilio Silence KeepAlive:** Twilio drops calls if no media is sent for a while. We send empty silence packets (`\x7f`) when nobody is speaking to keep the line active.

## Running the Text Agent (CLI Tester)

If you just want to test the LangGraph qualification logic without voice:

```powershell
& ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py --name "Rahul Sharma"
```
