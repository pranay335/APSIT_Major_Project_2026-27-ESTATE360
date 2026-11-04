# NEXUS Agent Sandbox — LangGraph Supervisor + Subagents

Standalone development and testing environment for the NEXUS AI voice/text
agent, built **only** with LangChain / LangGraph primitives. It mirrors the
production multi-agent design (`docs/Agent_Architecture_V1.md`,
`docs/MULTI_AGENT_PLAN.md`, `backend/app/services/agent_runtime/`) without
needing MongoDB, the FastAPI app, or the frontend.

## Architecture (what was fixed)

The old sandbox was "something else": the voice server called the LLM
directly (`llm.invoke`), bypassing the graph — so disclosure, the
human-transfer gate, memory, and the subagents only existed on paper. Now:

```
                    ┌─────────────┐
                    │ EVENT_ENTRY │  caller transcript / CLI input
                    └──────┬──────┘
                           ▼
               ┌───────────────────┐
               │ LOAD_CUSTOMER_    │  deterministic stage → default subagent
               │     STATE         │
               └──────┬────────────┘
                      ▼
               ┌─────────────────┐
               │  NBA_DECISION   │  LLM closed-set choice + deterministic
               └──────┬──────────┘  pre/post-filter (§3.3)
                      ▼
               ┌─────────────────┐
               │  CHECK_STATE    │  deterministic human-transfer / opt-out
               └──────┬──────────┘  gates (FR-GOV-006 — work even if LLM is down)
                      ▼ (PURE router — no LLM calls in any conditional edge)
      ┌───────────┬───┴───┬───────────┬────────────┬───────────┐
      ▼           ▼       ▼           ▼            ▼           ▼
 QUALIFY    PROPERTY  SITE_VISIT  QUOTATION   FOLLOW_UP   ESCALATION
 (subagent) (subagent)(subagent)  (subagent)  (subagent)  (immediate, ungated)
      │           │       │           │            │
      └───────────┴───────┴───────────┴────────────┘
                      ▼
            ┌───────────────────┐
            │ GOVERNANCE_CHECK   │──── Halted ──► graceful_conclude
            └─────────┬──────────┘
               Allowed│
                      ▼
            ┌───────────────────┐
            │  EXECUTE_TOOL      │  parked tool requests (post-gate only)
            └─────────┬──────────┘
                      ▼
            ┌───────────────────┐
            │ UPDATE_MEMORY_&_   │  extract_preferences → summarize_call
            │  EMIT_EVENT        │  (§6 running memory summary)
            └───────────────────┘
```

Subagent → production counterpart mapping:

| Sandbox subagent (`subagents.py`) | Production counterpart |
|---|---|
| `qualification` | `agent_runtime/agents/qualification.py` + `conversation/` brain |
| `property` | `agent_runtime/agents/property_search.py` + `property_recommendation.py` |
| `site_visit` | `agent_runtime/agents/site_visit.py` + `visit_agent/` |
| `quotation` | `quotation_agent/` (code-computed money, human-confirmed PDF) |
| `followup` | `followup/` (code timing/channel/guardrails, LLM phrases) |
| `escalation` | `agent_runtime/agents/human_escalation.py` (FR-GOV-006) |

Stage routing (`STAGE_TO_AGENT` in `prompts.py`, per `MULTI_AGENT_PLAN.md`):
New / Contact Attempted / Contacted / Nurturing → qualification ·
Qualified → site_visit · Site Visit Completed → quotation.

## File Structure

```
agent_sandbox/
├── __init__.py    — package marker
├── config.py      — reads backend/.env (Groq, Deepgram, Twilio, tunables)
├── llm.py         — LangChain ChatGroq factory (dialogue / classifier / extraction)
├── prompts.py     — versioned layered blocks per subagent + supervisor router prompt
├── tools.py       — LangChain @tool registry (§4): RAG, inventory, slots,
│                     quotation policy, follow-up draft, escalation intent.
│                     Deterministic gates (transfer / opt-out regex) live here too.
├── subagents.py   — the six subagent turn functions + allowed handoffs (§2/§3.2)
├── graph.py       — supervisor graph (§3.1): disclosure → load → NBA → route →
│                     subagent → governance → tool → extract → summarize.
│                     Exports step_turn() (one cycle per caller message).
├── cli_tester.py  — terminal chat against the supervisor (one step_turn per reply)
├── voice_server.py— Twilio/Deepgram transport; every transcript goes through
│                     step_turn() (voice_style=True, short spoken replies)
└── make_call.py   — trigger an outbound call via Twilio REST API
```

Rules the code enforces (not just documents):

- Disclosure is hard-coded and opens every call — never LLM output (§5.2).
- Conditional-edge functions are **pure**: no LLM calls inside any router
  (the old `route_after_check` ran LLM classifiers mid-route — removed).
- Human-transfer / opt-out gates are **deterministic regex first**
  (mirror `orchestrator.detect_turn_goal` + conversation-brain `_STOP_PHRASES`);
  the LLM classifier is fallback only — the gate works with the model down.
- Subagents never invent inventory or prices: property text is grounded in
  `lookup_property_matches` output; quotation turns never state figures.
- Dialogue turns are **ReAct**: the qualification/property LLMs reason and call
  RAG/inventory tools themselves (max 3 iterations/turn, single-shot fallback),
  while classifiers/extraction stay at temperature 0 and gates stay in code.
- `extract_preferences` is fill-only and no longer clobbers a terminal outcome
  (`graceful_exit` / `opted_out` survive extraction); JSON fence parsing fixed.

## Prerequisites

1. API keys in `backend/.env`:
   ```env
   ESTATE360_GROQ_API_KEY=gsk_...
   ESTATE360_GROQ_MODEL=qwen/qwen3.8-27b
   ESTATE360_DEEPGRAM_API_KEY=...
   ESTATE360_TELEPHONY_ACCOUNT_SID=AC...
   ESTATE360_TELEPHONY_AUTH_TOKEN=...
   ESTATE360_TWILIO_FROM_NUMBER=+1...
   ESTATE360_TEST_TARGET_NUMBER=+91...
   ```
2. Dependencies (from `backend/`):
   ```powershell
   & ".venv\Scripts\python.exe" -m pip install langchain-groq langgraph langchain-core python-dotenv twilio deepgram-sdk websockets fastapi uvicorn httpx
   ```

## Running the Text Agent (CLI Tester)

```powershell
& ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py --name "Rahul Sharma"
& ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py --name "Priya" --stage Qualified
```

Commands: `/quit` `/state` `/agent` `/help`. Try "I want to talk to a human"
(escalation), "stop calling me" (opt-out), or a Qualified stage (site-visit agent).

## Running the Voice Agent

Three terminals in `backend/`:

```powershell
# 1. Voice server (supervisor-backed)
& ".venv\Scripts\python.exe" agent_sandbox/voice_server.py
# 2. Public URL for Twilio
.\ngrok.exe http 8000
# 3. Trigger the call (stage rides along: ?lead_stage=Qualified&lead_name=Priya)
& ".venv\Scripts\python.exe" agent_sandbox/make_call.py --ngrok "https://xxxx.ngrok-free.dev"
```

Note: `make_call.py` uses the base `/twiml`; append
`?lead_stage=Qualified&lead_name=Priya` to the TwiML URL when creating the
call if you want the site-visit persona from the first second.
