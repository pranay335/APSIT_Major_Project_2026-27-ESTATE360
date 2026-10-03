# NEXUS Agent Sandbox

Standalone development environment for the NEXUS AI Qualification Agent.
Built and tested here before integration into the main FastAPI backend.

## File Structure

```
agent_sandbox/
├── __init__.py        — Package marker
├── config.py          — Reads backend/.env (Groq API key)
├── llm.py             — Lazy ChatGroq factory (@lru_cache)
├── prompts.py         — Versioned, layered prompt blocks (Architecture Doc §5.1)
├── graph.py           — Full LangGraph state machine (Architecture Doc §3.2)
└── cli_tester.py      — Interactive terminal chat tester
```

## Prerequisites

1. Your Groq API key must be set in `backend/.env`:
   ```
   ESTATE360_GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
   ```
   Get a free key at https://console.groq.com

2. Dependencies must be installed in the `.venv`:
   ```powershell
   & ".venv\Scripts\python.exe" -m pip install langchain-groq langgraph langchain-core python-dotenv
   ```

## Running the Agent

From the `backend/` directory:

```powershell
# Basic test (uses "Test Lead" as the name)
& ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py

# With a custom name
& ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py --name "Rahul Sharma"

# Simulate a returning lead (with prior memory summary)
& ".venv\Scripts\python.exe" agent_sandbox/cli_tester.py --name "Priya Mehta" --stage "Connected" --prior-summary "Buyer interested in 2BHK, budget around 80L. Raised concerns about possession timeline."
```

## CLI Commands During Conversation

| Command | What it does |
|---------|-------------|
| `/quit` | End the session immediately |
| `/state` | Print the full LangGraph state snapshot |
| `/help` | Show available commands |

## Things to Test

1. **Normal qualification** — Answer all questions → agent should extract preferences and close
2. **Human transfer** — Say "I want to talk to a real person" → should trigger FR-GOV-006 immediately
3. **Max turns** — Give vague/evasive answers for 10 turns → graceful_conclude should fire
4. **Objections** — Raise a price concern ("seems too expensive") → agent should address before continuing
5. **Prior memory** — Run with `--prior-summary` → agent should acknowledge what's already known

## Graph Architecture

```
START
  → deliver_disclosure   (hard-coded disclosure, NOT LLM — Architecture Doc §5.2)
  → qualify_turn         (LLM generates next question)
  → check_state          (classifies human-transfer request)
      ├─► handle_human_transfer   [priority 1, FR-GOV-006]
      ├─► graceful_conclude       [priority 2, max 10 turns]
      ├─► extract_preferences     [priority 3, all fields answered]
      └─► qualify_turn            [loop back]
  → extract_preferences  (structured JSON, fill-only rule)
  → summarize_call       (memory summary for next interaction)
  → END
```

## After Validation → Integration Plan

Once the agent behaves correctly here, these files will be moved to:

| Sandbox File | Production Destination |
|---|---|
| `llm.py` | `app/core/llm.py` |
| `prompts.py` | `app/services/agent_runtime/prompts.py` |
| `graph.py` | `app/services/agent_runtime/qualification_graph.py` |

And `service.py` will be updated to invoke the graph instead of the mock.
