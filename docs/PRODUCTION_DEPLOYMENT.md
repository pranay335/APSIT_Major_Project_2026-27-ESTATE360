# Estate360 Voice AI — Production Deployment Guide

## 1. Overview & System Architecture
Estate360 Voice AI is a low-latency, full-duplex conversational telephony pipeline designed for real estate sales qualification, property discovery, automated site visit scheduling, and human escalation.

```
                  ┌───────────────────────────────────────────────┐
                  │                 Twilio Voice                  │
                  └───────────────┬───────────────────────────────┘
                                  │ HTTPS Webhook / WSS Audio
                                  ▼
                  ┌───────────────────────────────────────────────┐
                  │              FastAPI Gateway                  │
                  │   - Twilio Signature Auth & Rate Limiter      │
                  │   - /health/live & /health/ready Probes       │
                  │   - WSS /api/v1/voice/media-stream            │
                  └───────────────┬───────────────────────────────┘
                                  │
         ┌────────────────────────┼────────────────────────┐
         ▼                        ▼                        ▼
┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐
│   Deepgram STT   │    │  Agent Runtime   │    │ ElevenLabs / TTS │
│ (Nova-2 Streaming)│   │ (Deterministic)  │    │ (PCM/Mu-law Chunk)
└──────────────────┘    └────────┬─────────┘    └──────────────────┘
                                 │
           ┌─────────────────────┼─────────────────────┐
           ▼                     ▼                     ▼
┌────────────────────┐ ┌───────────────────┐ ┌─────────────────────┐
│  MongoDB Database  │ │    Redis Bus      │ │    Celery Worker    │
│ (Primary Store of  │ │ (Locking, Cache,  │ │ (Async Calendar Sync│
│      Truth)        │ │  Broker, Safety)  │ │  & Memory Jobs)     │
└────────────────────┘ └───────────────────┘ └─────────────────────┘
```

---

## 2. Environment Modes
Set `ESTATE360_APP_ENV` to one of:
- `development`: Allows local mocks, default secret keys, and permissive security for developer velocity.
- `test`: Enables mock providers for regression test execution.
- `production`: Strictly enforces:
  - Strong, non-default `ESTATE360_JWT_SECRET` (minimum 16 characters).
  - Prohibits `MockCalendarProvider` and `MockTelephonyTransferProvider`.
  - Rejects missing Twilio, Deepgram, Groq/OpenAI/Anthropic, and ElevenLabs API keys.
  - Requires public HTTPS URLs and validates Twilio HMAC signatures.

---

## 3. Required Environment Variables

```bash
# Application Environment
ESTATE360_APP_ENV=production
ESTATE360_APP_PORT=8000
ESTATE360_EXTERNAL_TIMEOUT_SECONDS=5.0
ESTATE360_VOICE_DRY_RUN=false

# Core Databases
ESTATE360_MONGO_URI=mongodb://estate360_admin:<PASSWORD>@mongo:27017/estate360?authSource=admin
ESTATE360_MONGO_DB_NAME=estate360
ESTATE360_REDIS_URL=redis://redis:6379/0

# Security & JWT
ESTATE360_JWT_SECRET=<STRONG_RANDOM_SECRET_MIN_32_CHARS>
ESTATE360_JWT_ALGORITHM=HS256
ESTATE360_JWT_EXPIRY_MINUTES=60

# Telephony (Twilio)
ESTATE360_TELEPHONY_PROVIDER=twilio
ESTATE360_TELEPHONY_ACCOUNT_SID=ACXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
ESTATE360_TELEPHONY_AUTH_TOKEN=<TWILIO_AUTH_TOKEN>
ESTATE360_OPERATOR_DESTINATION_NUMBER=+919876543210
ESTATE360_TELEPHONY_TRANSFER_PROVIDER=twilio

# Speech & Intelligence Providers
ESTATE360_DEEPGRAM_API_KEY=<DEEPGRAM_API_KEY>
ESTATE360_GROQ_API_KEY=<GROQ_API_KEY>
ESTATE360_ELEVENLABS_API_KEY=<ELEVENLABS_API_KEY>

# Calendar Provider (google OR outlook)
ESTATE360_CALENDAR_PROVIDER=google
ESTATE360_GOOGLE_CALENDAR_CREDENTIALS_JSON='{"type": "service_account", ...}'
ESTATE360_GOOGLE_CALENDAR_ID=primary
```

---

## 4. Startup & Execution Commands

### Web Gateway (FastAPI)
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4 --proxy-headers --forwarded-allow-ips='*'
```

### Celery Async Workers
```bash
celery -A app.services.jobs.celery_app worker -l info -c 4 -Q calendar_sync,memory_jobs,celery
```

### Docker Compose
```bash
docker-compose up -d --build
```

---

## 5. Health Probes & Monitoring

| Endpoint | Purpose | Target Response | HTTP Code |
|---|---|---|---|
| `GET /health/live` | Process liveness | `{"status": "alive", "timestamp": "..."}` | 200 OK |
| `GET /health/ready` | Readiness verification | `{"status": "ready", "dependencies": {...}}` | 200 OK or 503 Unhealthy |

Kubernetes / Container Probe Configuration:
```yaml
livenessProbe:
  httpGet:
    path: /health/live
    port: 8000
  initialDelaySeconds: 5
  periodSeconds: 10
readinessProbe:
  httpGet:
    path: /health/ready
    port: 8000
  initialDelaySeconds: 10
  periodSeconds: 15
  timeoutSeconds: 3
```

---

## 6. Twilio Configuration

### Inbound Voice Webhook
- URL: `https://api.yourdomain.com/api/v1/voice/inbound`
- HTTP Method: `POST`
- TwiML Response:
  ```xml
  <Response>
    <Connect>
      <Stream url="wss://api.yourdomain.com/api/v1/voice/media-stream" />
    </Connect>
  </Response>
  ```

### Media Stream WebSocket
- Endpoint: `wss://api.yourdomain.com/api/v1/voice/media-stream`
- Protocol: Full-duplex Twilio Media Streams (8kHz, Mu-law, Base64).
- Handshake validates valid `CallSid` and session allocation.

---

## 7. Dry-Run Mode Safety (`ESTATE360_VOICE_DRY_RUN=true`)
When troubleshooting or performing staging validation:
- Inbound voice calls, STT, LLM, TTS, and state tracking run normally.
- Dangerous external side effects are safely bypassed:
  - Twilio call transfers are simulated without live PSTN dialing.
  - External Google / Outlook calendar creation is simulated without creating live calendar invites.
- Every dry-run action is explicitly logged in structured logs with `dry_run: true`.

---

## 8. Failure Matrix & Degradation Strategy

| Component | Failure Condition | Graceful Degradation Strategy |
|---|---|---|
| **MongoDB** | Outage / Connection timeout | Health check returns 503; active calls fail safely without corrupted state; no phantom persistence. |
| **Redis** | Redis cluster unavailable | DistributedCallSafetyCoordinator falls back to local in-process async locks; jobs process in-memory. |
| **Deepgram** | STT API disconnect / rate limit | WebSocket detects disconnect, logs voice error, and plays courteous failure message before disconnecting. |
| **Groq / LLM** | Response timeout (> 5.0s) | Emits courteous network delay fallback ("I apologize, I am experiencing a brief network delay. Could you please repeat that?"). |
| **ElevenLabs** | TTS API timeout | Falls back to cached standard phrasing or informs caller gracefully. |
| **Google/Outlook** | Calendar sync fails | Reservation recorded in DB with `calendar_status="calendar_failed"`; never fabricates success; flags for manual follow-up. |
| **Twilio Transfer**| Specialist line busy/fail | Records escalation request in database, notifies caller honestly, and flags lead for immediate CRM callback. |

---

## 9. Rollback Guidance
1. **Container Rollback**: If health checks fail on deployment, Kubernetes or Docker Compose immediately rolls back to the previous known-good tag.
2. **Database Migrations**: MongoDB schemas are backward-compatible and additive.
3. **Queue Draining**: In the event of a worker rollout, issue `SIGTERM` to Celery to allow currently executing jobs to finish gracefully within 30 seconds before stopping containers.
