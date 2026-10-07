# Estate360 Live Call Pilot — Operations & Verification Guide

This document establishes the end-to-end operational procedure, 23-step verification checklist, and objective acceptance criteria for executing controlled telephone calls against the Estate360 Voice AI backend.

---

## Controlled Pilot Architecture

```text
Telephone (Caller)
       ↓  (PSTN / Mobile Carrier)
Twilio Voice Gateway
       ↓  (POST /api/v1/voice/twiml - Signed & HTTPS)
Reverse Proxy (NGINX / Caddy / Cloudflare)
       ↓  (HTTP / WSS Upgrade)
FastAPI Voice Gateway (Port 8000)
       ↓
┌────────────────────────────────────────────────────────┐
│ Full-Duplex Pipeline (Full Pilot Protection)           │
│ - Strict Number Allowlist                              │
│ - Max Concurrent Pilot Calls Cap (e.g., 2)             │
│ - Max Call Duration Circuit Breaker (e.g., 300s)       │
│ - Full Barge-in Interruption                           │
│ - Deepgram Mulaw 8kHz STT & Aura TTS                   │
│ - AgentRuntime + Multi-Agent Orchestrator              │
└────────────────────────────────────────────────────────┘
       ↓                           ↓
MongoDB (Atlas / Replica)     Redis (Locks & Celery Broker)
                                   ↓
                              Celery Background Workers
```

---

## 23-Step Real Call Execution Checklist

### STEP 1: Start MongoDB
Ensure MongoDB replica set or standalone instance is healthy:
```bash
docker compose -f docker-compose.production.yml up -d mongo
# Or verify Atlas connectivity
mongosh "$ESTATE360_MONGO_URI" --eval "db.adminCommand('ping')"
```

### STEP 2: Start Redis
Ensure Redis cache and distributed locking instance is running:
```bash
docker compose -f docker-compose.production.yml up -d redis
redis-cli -u "$ESTATE360_REDIS_URL" ping
```

### STEP 3: Start Celery Worker
Launch the production background worker:
```bash
# In container or production host:
celery -A app.services.jobs.celery_app worker -l info -c 4 --without-gossip --without-mingle
```
Verify stdout shows registered tasks:
- `app.services.jobs.celery_app.create_calendar_event_task`
- `app.services.jobs.celery_app.cancel_calendar_event_task`
- `app.services.jobs.celery_app.sync_calendar_event_task`
- `app.services.jobs.celery_app.memory_summary_task`
- `app.services.jobs.celery_app.transfer_followup_task`

### STEP 4: Start FastAPI
Launch the production web process behind reverse proxy:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers
```

### STEP 5: Verify `/health/live`
```bash
curl -f -s http://127.0.0.1:8000/health/live
```
**Expected Response:**
```json
{"status":"alive","env":"prod","timestamp":"..."}
```

### STEP 6: Verify `/health/ready`
```bash
curl -f -s http://127.0.0.1:8000/health/ready
```
**Expected Response (HTTP 200):**
```json
{
  "status": "ready",
  "dependencies": {
    "mongodb": "ok",
    "redis": "ok",
    "jobs": "ok",
    "calendar": "...",
    "telephony": "...",
    "voice_core": "ok",
    "voice_enabled": "True",
    "pilot_mode": "True"
  }
}
```

### STEP 7: Verify Twilio Webhook URL
Ensure public HTTPS URL is configured in Twilio Console under **Phone Numbers > Manage > Active Numbers > Voice Configuration**:
- **A CALL COMES IN**: `Webhook`
- **URL**: `https://api.estate360.example.com/api/v1/voice/twiml`
- **HTTP**: `POST`

### STEP 8: Verify WSS Media Stream URL
Confirm reverse proxy supports WebSocket upgrades:
- `Upgrade: websocket`
- `Connection: Upgrade`
- Passes `X-Forwarded-Proto: https` and `X-Forwarded-Host: api.estate360.example.com`

### STEP 9: Enable `LIVE_CALL_PILOT`
In production environment (`.env.production`):
```env
ESTATE360_LIVE_CALL_PILOT=true
ESTATE360_VOICE_ENABLED=true
ESTATE360_MAX_CONCURRENT_PILOT_CALLS=2
ESTATE360_MAX_PILOT_CALL_DURATION_SECONDS=300
```

### STEP 10: Add Pilot Phone Number to Allowlist
Add the testing phone number in E.164 format:
```env
ESTATE360_PILOT_ALLOWED_NUMBERS=+919876543210
```
Reload or restart application. Non-allowlisted numbers receive an instant polite rejection TwiML and cannot consume pipeline capacity.

### STEP 11: Call the Estate360 Number
Place a voice call from the allowlisted handset to the Twilio inbound number.

### STEP 12: Verify Mandatory Disclosure
Upon connection, verify that the voice assistant immediately delivers the mandatory regulatory disclosure:
> *"Hello, thank you for calling Estate360. I am an automated AI assistant. This call may be recorded for quality and training purposes."*

### STEP 13: Test Qualification
Answer qualification questions naturally:
- Configuration: *"I am looking for a 3 BHK apartment."*
- Location: *"Preferably in Thane West or Majiwada."*
- Budget: *"My budget is around 2.5 Crore."*
- Timeline: *"Looking to move within 3 months."*
Verify slot tracking extracts and applies these values accurately.

### STEP 14: Test Property Search
Observe assistant routing to `PropertySearchAgent`:
- Query: *"What options do you have available?"*
- Inventory query retrieves matching properties from MongoDB.

### STEP 15: Test Recommendation
Verify `PropertyRecommendationAgent` ranks and presents top grounded recommendations with project names, configurations, and pricing without hallucinating non-existent properties.

### STEP 16: Test Requirement Modification
Test conversational robustness and invalidation of stale state:
- Utterance: *"Actually, change that. I only want a 2 BHK with a maximum budget of 1.2 Crore."*
- Verify system invalidates prior 3 BHK recommendations and re-queries inventory for 2 BHK units under 1.2 Cr.

### STEP 17: Test Site Visit
Request a physical site visit:
- Utterance: *"Can I schedule a site visit for Saturday at 4 PM?"*
- Verify `SiteVisitAgent` validates slot, registers booking, and marks calendar status truthfully (`PENDING` or `CONFIRMED`).

### STEP 18: Test Human Escalation
Test human transfer escalation:
- Utterance: *"I want to speak with a human agent right now."*
- Verify `HumanEscalationAgent` triggers transfer safely. If transfer cannot connect, verifies truthful feedback is provided rather than falsely stating a human answered.

### STEP 19: End the Call
Hang up the handset.

### STEP 20: Verify Mongo Persistence
Inspect the database record created for the call:
```javascript
db.calls.find({}).sort({created_at: -1}).limit(1)
```
Verify:
- `call_id` / `stream_sid` recorded
- `transcript` array populated with turn-by-turn dialogue
- `conversation_state` captures qualified slots
- `call_duration_s` and `latency_metrics` populated

### STEP 21: Verify Memory Update
Check customer memory record:
```javascript
db.memories.find({phone: "+919876543210"}).sort({updated_at: -1}).limit(1)
```
Verify updated summary reflects customer requirements and scheduled visit.

### STEP 22: Verify Calendar State
Inspect site visit bookings:
```javascript
db.site_visits.find({phone: "+919876543210"}).sort({created_at: -1}).limit(1)
```
Verify calendar status is truthful (`CONFIRMED`, `PENDING`, or `FAILED`).

### STEP 23: Verify Logs Contain No Secrets / PII Leakage
Run log audit:
```bash
# Check application logs for leaked tokens, auth headers, or raw phone numbers
docker compose -f docker-compose.production.yml logs --tail 200 | grep -iE "(token|secret|authorization|password)"
```
Verify all sensitive headers, credentials, and PII are redacted.

---

## Real Call Objective Acceptance Criteria

A real pilot telephone call passes **ONLY** if all of the following 16 criteria are satisfied:

| ID | Criterion | Verification Method | Pass Condition |
|---|---|---|---|
| **AC-01** | Call Connection | Twilio Call Log | Inbound call completes handshake and media stream opens. |
| **AC-02** | Mandatory Disclosure | Audio Check | Assistant plays statutory AI disclosure before user speaks. |
| **AC-03** | Speech Recognition | Log / Metrics | Caller utterance transcribed by Deepgram STT with `is_final` flag. |
| **AC-04** | Agent Response | Audio Check | Assistant responds with contextually relevant synthesized audio. |
| **AC-05** | Barge-in Interruption | Live Utterance | Speaking while assistant talks triggers `clear` event and cancels audio. |
| **AC-06** | State Persistence | Mongo `calls` collection | Slots, turns, and stages persist across turns without reset. |
| **AC-07** | Lead Qualification | Slot Ledger | Configuration, budget, location, and timeline captured. |
| **AC-08** | Inventory Search | Mongo Query Log | Query matches real properties from MongoDB inventory. |
| **AC-09** | Recommendation Grounding | Transcript Check | Recommendations contain only existing properties; zero hallucinations. |
| **AC-10** | Stale State Invalidation | Turn Check | Modifying criteria drops previous recommendations and re-searches. |
| **AC-11** | Explicit Site Visit | Database Record | Site visit created only upon explicit user confirmation of date/time. |
| **AC-12** | Truthful Calendar Status | Calendar Provider | Calendar event marked `CONFIRMED` only if provider confirmed it. |
| **AC-13** | Truthful Human Escalation | Telephony Provider | Caller never told human answered unless transfer API confirms it. |
| **AC-14** | Durable Finalization | Mongo Record | Call record finalized with `CallOutcome` and complete transcript. |
| **AC-15** | Memory Summarization | Memory Collection | Durable summary reflects caller preferences for subsequent calls. |
| **AC-16** | Zero Secret / PII Leakage | Log Grep | Logs contain no plaintext credentials, JWTs, or unmasked caller data. |

---

## Emergency Operational Controls

### Emergency Voice Kill Switch
If unexpected voice behavior, toll fraud, or runaway billing is detected:
```bash
# Set in environment:
ESTATE360_VOICE_ENABLED=false
```
**Effect:** Inbound Twilio calls immediately receive an automated offline maintenance announcement and hang up with zero LLM/STT/TTS API cost.

### Disable Pilot Calls
To stop live calls while keeping testing pipelines available:
```bash
ESTATE360_LIVE_CALL_PILOT=false
```
