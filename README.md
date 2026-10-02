# Estate360

**A governance-first, AI-assisted real estate CRM.**
Final Year Major Project, 2026–27 — A. P. Shah Institute of Technology, Group 14.

Estate360 runs the real-estate sales pipeline — **Campaign → Lead → Qualification → Deal → Site Visit → Quotation → Booking** — with a deterministic compliance engine (DNC, TRAI calling hours, consent, discount/high-value approval) enforced on every sensitive action, not bolted on after the fact.

---

## Table of contents

- [What's actually implemented](#whats-actually-implemented)
- [Lead lifecycle](#lead-lifecycle)
- [Campaign management](#campaign-management)
- [Lead intake](#lead-intake)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Running the tests](#running-the-tests)
- [API overview](#api-overview)
- [Governance engine](#governance-engine)
- [Design system](#design-system)
- [Known limitations & roadmap](#known-limitations--roadmap)
- [Documentation](#documentation)

---

## What's actually implemented

This repo is deliberately honest about scope — nothing below is aspirational; it's what runs today, backed by a backend test suite of **323 tests across 42 files**.

| Module | Status |
|---|---|
| Campaigns (Parent/Child hierarchy, approval workflow, UTM/offline/referral attribution, performance & funnel analytics) | ✅ Full |
| Campaign approval rules (a child waits for its parent's approval; rejecting a parent archives its children) | ✅ Full |
| Campaign spend tracking with validation (never above the allocated budget) | ✅ Full |
| **Campaign Optimization Agent** — which campaigns work, why, and where an underperformer's budget should go | ✅ Full — deterministic and explainable, no LLM |
| Leads (intake, deduplication, per-channel consent, deterministic Lead Score & Win Probability, Pre-Lead touchpoint history) | ✅ Full |
| **Lead lifecycle** (10-stage pipeline + Nurturing/Lost, automatic progression, stage history, legacy-data migration) | ✅ Full |
| Lead intake from a Google Form (stands in for Meta/Instagram lead forms) | ✅ Full — via an Apps Script bridge, see [Lead intake](#lead-intake) |
| Governance Engine (6 deterministic hard rules, audit log, summary dashboard) | ✅ Full |
| Deals (auto-created on Qualified, stage transitions mirrored to the lead, stall detection) | ✅ Full |
| Property Inventory (Projects/Units, price history, availability) | ✅ Full |
| Property Matching (structured attribute scoring against real inventory) | ✅ Full |
| Site Visits (booking, attendance, feedback) | ✅ Full |
| Quotations (versioning, discount-approval gate, dispatch, **buyer approval**) | ✅ Full |
| Bookings (payment schedule, installments, human dispatch-confirmation gate) | ✅ Full |
| Qualification Agent | ⚠️ Mocked call outcome — the Governance check that gates it is real |
| Automatic voice call within 5 minutes, call transcripts, preference extraction, communication timeline | ❌ Planned — see [roadmap](#known-limitations--roadmap) |
| Explainable Lead Score / Win Probability (hidden until first contact) | ❌ Planned — scoring today is stage-based and shown from creation |
| Property vector/semantic search | ❌ Not built — no embedding provider configured; matching is deterministic structured filtering instead |
| CP Portal, CRM automations, Analytics service, Scheduler, MCP | ❌ Scaffolded only (`app/services/*/`, empty modules) — not wired to any route |
| Auth | ⚠️ Single hardcoded admin session gate (`admin` / `123456`), no JWT/RBAC despite settings existing for it |

## Lead lifecycle

Every lead sits in exactly one stage. The rules live in one place on each side — `backend/app/services/lead/lifecycle.py` and `frontend/src/config/leadStages.js` — and the Deal pipeline is derived from them, so the two can't drift apart.

```
New → Contact Attempted → Contacted → Qualified → Site Visit Scheduled
   → Site Visit Completed → Quotation Sent → Quotation Approved → Booked → Won

   Nurturing (not ready now — follow up)  ·  Lost      ← side exits from any open stage
```

| Stage | Meaning |
|---|---|
| **New** | Generated, not yet contacted |
| **Contact Attempted** | We tried; no real conversation yet |
| **Contacted** | A real conversation happened |
| **Qualified** | Needs/budget understood — a **Deal** is created automatically |
| **Site Visit Scheduled** / **Completed** | A visit is booked / the buyer attended |
| **Quotation Sent** | A priced quotation has gone out to the buyer |
| **Quotation Approved** | The **buyer** approved it — this unlocks booking |
| **Booked** | Booking made, unit marked unavailable |
| **Won** | Sale completed |
| **Nurturing** | Gone quiet / not ready — parked for follow-up |
| **Lost** | Closed without a sale |

### What moves a lead automatically

| Event | Stage change |
|---|---|
| Qualification call completes | Contact Attempted → Contacted → Qualified (a Deal is created) |
| Site visit booked | Site Visit Scheduled |
| Visit marked attended | Site Visit Completed |
| Quotation sent (no approval needed, or after a manager approves the discount) | Quotation Sent |
| Buyer approves the quotation ("Mark approved by buyer") | Quotation Approved |
| Booking created | Booked |
| Marked as won | Won |

A draft quotation still waiting for a manager's discount approval has **not been sent**, so it doesn't move the stage. A revised quotation going out withdraws an earlier buyer approval. A deal over ₹1 Cr is held at Site Visit Completed for manager review before its quotation can advance the stage (FR-GOV-008).

**Manual moves** (the *Actions* row on the Lead page): Move to nurturing, Resume follow-up, Mark as won, Mark as lost. Everything else happens through its real flow. A lead with an open deal moves *through the deal*, so the two always agree.

**Stage history:** every stage change — automatic or manual — is recorded with who/what caused it and why (`lead_stage_events`, readable at `GET /leads/{id}/stage-history`).

**Older data:** records written under earlier stage names (`AttemptedContact`, `Connected`, `SiteVisitDone`, `Registered`, `PropertyMatched`, `Negotiation`, `Quotation`) are migrated automatically when the backend starts. A deal that was at Negotiation/Quotation is placed by its real quotations — accepted → Quotation Approved, sent → Quotation Sent, otherwise back to Site Visit Completed. The migration is idempotent and safe to run on every start.

## Campaign management

**Hierarchy.** A *Parent* campaign is an overall initiative; *Child* campaigns are the individual channels (Instagram Ads, 99acres, Events, Customer Referral…) that generate leads. Every lead is attributed to a real child campaign.

**Approval workflow.** Child campaigns move `Draft → Pending Approval → Approved → Scheduled → Active → Paused/Completed → Archived` (or `Rejected → Draft`). Two rules tie children to their parent:

1. **A child can't enter approval until its parent has been approved.** Submitting early is refused (`parent_not_approved`), whichever route is used.
2. **Rejecting a parent archives all of its children automatically**, whatever each child's status. Archived is final, and each archived child gets an audit-log entry.

**Actual spend.** On a child campaign's *Performance* tab, **Edit spend** records what was really spent. Spend can't be negative, can't exist without a budget, and **can't exceed the allocated budget** — lowering a budget below what's already been spent is rejected too. Cost metrics and ROI are calculated from actual spend only, never the planned budget.

### Campaign Optimization Agent

*Campaigns → Optimization.* It analyses every child campaign using only real data — no LLM, so the same data always gives the same answer and every conclusion traces back to the metrics behind it. The full method is shown in the UI under "How is this calculated?".

- **Metrics:** qualification rate, site-visit rate, booking rate, cost per qualified lead, ROI.
- **Scoring:** each metric is compared with the portfolio median (equal to the median scores 50). The efficiency score is the weighted average of the metrics that have data (weights re-scaled over what's available).
- **Verdict:** **≥ 60 performing well**, **≤ 40 underperforming**, otherwise average. Too few leads (< 5), or fewer than two comparable campaigns, is shown as *insufficient data* rather than guessed.
- **Reallocation:** 25–50% of an underperformer's *unspent* budget (more the worse its score) is proposed to move to performing-well campaigns, split in proportion to how far above average each scores. Recommendations are advisory — a person decides.

## Lead intake

- **Manually** — *Leads → New lead*.
- **Google Form (stands in for Meta / Instagram lead forms)** — a form with a *Source Campaign* dropdown (the child campaigns) feeds the same `POST /leads` endpoint through a small **Google Apps Script** that fires on each submission, resolves the chosen campaign name to its id, and creates the lead with channel `instant_form`. No backend changes are needed for it. Google's servers must be able to reach your backend, so for local development expose it with a tunnel (`npx localtunnel --port 8000`) and put that URL in the script. A real Meta Lead Ads integration needs a Meta app and webhook approval and was deliberately not built.
- Duplicate people (same phone/email) are detected and logged as a new touchpoint on the existing lead, never a second lead.
- Creating a lead also triggers one (mocked) Qualification Agent run. It is governance-gated, so without the lead's **call consent** it is blocked and logged.

## Architecture

Per `System_Architecture_V1.md` §8, logically-separate services are packaged as **one FastAPI process** with internal module boundaries under `app/services/`, rather than fully isolated microservices — appropriate at academic scale while keeping the service seams visible in code.

```
┌─────────────────┐        REST (JSON)        ┌──────────────────────────┐
│  React frontend  │ ───────────────────────▶  │   FastAPI backend         │
│  (Vite, port      │                            │   (uvicorn, port 8000)    │
│   5173)            │ ◀───────────────────────  │                            │
└─────────────────┘                            │  app/api/v1/*  (routes)   │
                                                 │  app/services/*  (logic) │
                                                 │  app/db/mongo.py (Motor) │
                                                 └────────────┬─────────────┘
                                                              │
                                                       ┌──────▼──────┐
                                                       │  MongoDB     │
                                                       └─────────────┘
```

- Every mutating action that touches a customer (a call, a WhatsApp send, a discount, a high-value deal) is first evaluated by `app/services/governance/rules.py` — pure, deterministic functions, **no LLM in the decision path**.
- Every governance decision is written to an immutable audit log (`governance_audit_log` collection) with its full rule trace.
- The frontend never fabricates data: a missing metric renders `—`, never a guessed `0`.
- The backend stores datetimes in UTC but serializes them without a timezone marker; the frontend's API client marks them as UTC on arrival so "5 minutes ago" is correct in any timezone.

## Tech stack

**Backend**
- Python 3.11+, FastAPI, Pydantic v2 / pydantic-settings
- Motor (async MongoDB driver), MongoDB 7
- pytest + pytest-asyncio + mongomock (unit/service tests run without a live DB)
- uv / pip via `pyproject.toml`

**Frontend**
- React 18, Vite 5, React Router 6
- Tailwind CSS 3 (custom design-token system, light/dark mode)
- Framer Motion (animation), Lucide React (icons)
- Three.js (lazy-loaded, landing page hero only)
- Axios

**Infra (optional, `docker-compose.yml`)**
- MongoDB, Redis, Qdrant containers are defined for the target architecture; only **MongoDB** is required by any code path that currently runs.

## Project structure

```
APSIT_Major_Project_2026-27/
├── backend/
│   ├── app/
│   │   ├── api/v1/            # FastAPI routers — one file per resource
│   │   ├── core/config.py     # ESTATE360_* env settings
│   │   ├── db/mongo.py        # Motor client / get_db dependency
│   │   ├── services/
│   │   │   ├── campaign/      # service.py + optimization.py (Optimization Agent)
│   │   │   ├── lead/          # service, scoring, lifecycle.py (stage map + migration), stage_actions.py
│   │   │   ├── deal/  governance/  site_visit/  quotation/  booking/
│   │   │   ├── agent_runtime/  knowledge/   # qualification agent, matching, inventory
│   │   │   └── cp/ crm/ analytics/ scheduler/ voice/   # scaffolded, unrouted
│   │   └── main.py            # app + healthz + startup stage migration
│   └── tests/                 # 42 files, 323 tests
├── frontend/
│   └── src/
│       ├── api/                # one axios wrapper per backend resource
│       ├── config/             # leadStages.js (lifecycle), campaignAttribution.js
│       ├── components/
│       │   ├── ui/  dashboard/  governance/  landing/  layout/  brand/  animations/  campaign/
│       │   └── *.jsx            # StatusBadge, DecisionBadge, campaign cards, etc.
│       ├── pages/                # one file per route
│       ├── theme.js              # light/dark toggle
│       └── auth.js               # session gate
├── docs/                       # SRS, Vision Document, API Spec, UI/UX spec, etc.
├── docker-compose.yml
└── .env.example
```

## Getting started

### Prerequisites

- **Python 3.11+**
- **Node.js 18+** and npm
- **MongoDB** reachable at `mongodb://localhost:27017` (a local install, or `docker compose up mongo`)

### 1 — Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

pip install -e .
uvicorn app.main:app --reload --port 8000
```

The API is now live at `http://localhost:8000`, docs at `http://localhost:8000/docs`. On startup it also migrates any leads/deals stored under older stage names (see [Lead lifecycle](#lead-lifecycle)).

### 2 — Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 3 — Sign in

There is no real backend auth yet — the login page is a client-side session gate.

```
Username: admin
Password: 123456
```

### 4 — (Optional) Receive leads from a Google Form

```bash
npx localtunnel --port 8000      # prints a public https URL for your local backend
```

Paste that URL into the Apps Script's `BACKEND_BASE_URL`. The URL changes every time the tunnel restarts. Keep the backend and the tunnel running while you test.

### Alternative: Docker Compose

```bash
cp .env.example .env    # fill in what you need; Mongo URI already defaults correctly
docker compose up
```

Spins up backend (`:8000`), frontend (`:5173`), MongoDB, Redis, and Qdrant together.

## Configuration

All settings are environment variables prefixed `ESTATE360_`, loaded from `backend/.env` (see `.env.example` at the repo root for the full list, or `backend/app/core/config.py` for defaults). **Only `ESTATE360_MONGO_URI` / `ESTATE360_MONGO_DB_NAME` are required** for the app to run as-is — Redis, Qdrant, JWT, LLM, voice, telephony, WhatsApp and email variables are all defined for the target architecture but not read by any currently-active code path.

| Variable | Default | Required? |
|---|---|---|
| `ESTATE360_MONGO_URI` | `mongodb://localhost:27017` | Yes |
| `ESTATE360_MONGO_DB_NAME` | `estate360` | Yes |
| `ESTATE360_APP_PORT` | `8000` | No |
| `ESTATE360_GOVERNANCE_CALLING_HOUR_START` / `_END` | `9` / `21` | No — TRAI window bounds, not an override |
| Everything else (`REDIS_*`, `QDRANT_*`, `JWT_*`, `ANTHROPIC_*`, `OPENAI_*`, `DEEPGRAM_*`, `ELEVENLABS_*`, `TELEPHONY_*`, `WHATSAPP_*`, `SENDGRID_*`) | — | No — reserved for unbuilt modules |

## Running the tests

```bash
cd backend
.venv\Scripts\activate
pytest
```

323 tests across campaigns (lifecycle, approval rules, spend validation, optimization), leads (lifecycle, scoring, consent, dedup), governance, deals, site visits, quotations, bookings, property inventory/matching, and the qualification agent. Tests run against `mongomock`, so no live MongoDB is required.

## API overview

Base URL: `http://localhost:8000/api/v1`. Full interactive docs at `/docs` (Swagger) once the backend is running.

| Resource | Prefix |
|---|---|
| Campaigns | `/campaigns` — incl. `/campaigns/optimization` |
| Leads | `/leads` — incl. `/leads/{id}/stage`, `/leads/{id}/stage-history` |
| Governance | `/governance` (`/audit-log`, `/summary`) |
| Agent Runtime | `/agent-runtime` (qualification agent, property matches) |
| Deals | `/deals` |
| Site Visits | `/site-visits` |
| Quotations | `/quotations` — incl. `/quotations/{id}/accept` (buyer approval) |
| Bookings | `/bookings` |
| Property Projects/Units | `/property-projects`, `/property-units` |

Notable behaviours:

| Request | Behaviour |
|---|---|
| `GET /campaigns/optimization` | Per-campaign scores, verdicts with reasons, and budget-reallocation recommendations |
| `PATCH /campaigns/{id}` with `actual_spend` | `400 spend_exceeds_budget` if negative, without a budget, or above it |
| `POST /campaigns/{id}/submit-for-approval` | `400 parent_not_approved` for a child whose parent isn't approved |
| `POST /leads/{id}/stage` | Manual move (e.g. Nurturing, Lost); `400 invalid_transition` if not allowed; routed through the deal when one is open |
| `POST /quotations/{id}/accept` | Buyer approval; `400 not_sent` for a quotation that was never sent |
| `PATCH /leads/{id}/preferences` | Also attaches newly matching inventory to the lead's open deal |

See `docs/API_Specification_V1.md` for the original request/response contract.

## Governance engine

Six deterministic hard rules (`backend/app/services/governance/rules.py`), each with at least one passing and one failing test:

| Rule | Enforces |
|---|---|
| **DNC Protection** | No call to a number on the Do-Not-Call registry — no override path |
| **Calling Hours** | TRAI window, 09:00–21:00 **real IST** (not server-local time) |
| **Consent Validation** | Granular per channel — a lead may consent to WhatsApp but not calls |
| **DLT Template Check** | Only DLT-registered WhatsApp/SMS templates may dispatch |
| **Discount Threshold** | Discounts above the auto-approval threshold escalate to a manager |
| **High-Value Deal Gate** | Deals over ₹1 Crore need manager review before their quotation advances the stage |

Every evaluation — pass or fail — is written to `governance_audit_log` with its full rule trace, visible in-app under **Governance → Audit Log**.

## Design system

The frontend (`frontend/src`) is a single design system: shared tokens (`src/index.css`), primitives (`src/components/ui/`), and dashboard/governance-specific components reused across every page — light and dark mode, one animation vocabulary (`src/components/animations/`), Lucide icons throughout (no emoji). See `frontend/src/index.css` for the full token set.

## Known limitations & roadmap

- **Auth** is a client-side session flag, not real authentication — do not deploy this as-is.
- **AI is mocked** for the qualification call outcome; the governance check that gates it is real, but no LLM/voice provider is wired up. There is no call transcript yet.
- **Planned next:** an automatic first call within minutes of a new lead (with a swappable voice provider), preference extraction from the conversation, a communication timeline on the Lead page, and an explainable Lead Score / Win Probability that only appears after the first meaningful contact. Today the score is a stage-based table shown from the moment a lead exists.
- **No automatic Nurturing yet** — a lead only enters it by a manual move. A visit no-show leaves the lead at Site Visit Scheduled.
- **"Qualified" counts are stage-based**, so a lead that was qualified and later moved to Nurturing drops out of campaign qualified counts.
- **Property matching is structured-attribute scoring**, not semantic/vector search (`Qdrant` is provisioned but unused).
- **cp / crm / analytics / scheduler / voice / mcp** service directories are empty scaffolding for a future sprint, not dead code to be confused with unfinished features.
- **Campaign performance** (the per-campaign *Performance* tab) still reports site visits and revenue as unavailable; the Optimization Agent gathers those itself from the real site-visit, booking and deal records.

## Documentation

Full specification set (Vision Document, SRS, API Spec, Database Design, Agent Architecture, UI/UX Spec, Testing Strategy, and more) lives in [`docs/`](docs/). Start with [`docs/NEXUS_Vision_Document_V2.md`](docs/NEXUS_Vision_Document_V2.md) for the product vision, or [`USER_MANUAL.md`](USER_MANUAL.md) for a walkthrough of using the app itself.
