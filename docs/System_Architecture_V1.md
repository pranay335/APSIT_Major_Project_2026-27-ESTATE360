# NEXUS — System Architecture Document (HLD)

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-04
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), PRD V1.0, SRS V1.0
**Project:** NEXUS — Autonomous AI-Powered Real Estate CRM
**Group No.** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Academic Year:** 2025–2026
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

1. [Purpose & Scope](#1-purpose--scope)
2. [Architecture Overview](#2-architecture-overview)
3. [Service Decomposition](#3-service-decomposition)
4. [Data Flow Diagrams](#4-data-flow-diagrams)
5. [Event Architecture](#5-event-architecture)
6. [Technology Stack Decisions](#6-technology-stack-decisions)
7. [External Integration Points](#7-external-integration-points)
8. [Deployment Architecture](#8-deployment-architecture)
9. [Scalability Design](#9-scalability-design)
10. [Failure Modes & Resilience](#10-failure-modes--resilience)

---

## 1. Purpose & Scope

This document is the technical blueprint for NEXUS. It answers what services exist, how they communicate, what data flows where, and which technologies are used and why. Per the Project Rulebook (D-15, §4.7), this is where the technology stack — presented as *candidate* technology in Vision Document V2 Section 12 — is locked for implementation.

This document does not define database schemas (D-05), API contracts (D-06), or agent reasoning internals (D-07) — it defines the boundaries those documents operate within.

---

## 2. Architecture Overview

NEXUS is an **event-driven, multi-agent system** layered around one architectural invariant carried over unchanged from the Vision Document: **no proposed action reaches a customer or an external system without passing through the Governance Layer.**

```
┌───────────────────────────────────────────────────────────────────────┐
│                            L1 — INPUT LAYER                           │
│   Portal Webhooks | Web Forms | Inbound Calls | WhatsApp | CP Portal  │
└───────────────────────────────┬───────────────────────────────────────┘
                                 │ normalize → Lead/Pre-Lead
                                 ▼
┌───────────────────────────────────────────────────────────────────────┐
│                          L0 — EVENT BUS (Redis Streams)                │
│     LeadCreated · CallCompleted · SiteVisitNoShow · PaymentDue · ...   │
└───────────────────────────────┬───────────────────────────────────────┘
                                 ▼
┌───────────────────────────────────────────────────────────────────────┐
│                    L2 — AGENT RUNTIME (LangGraph, FastAPI)             │
│   Central Brain: Event → Customer State → NBA decision → Agent select │
│   Specialized Agents: Qualification | Property Match | Site Visit |   │
│                        Follow-Up | Quotation | Payment Support        │
└──────────────┬───────────────────────────────────┬────────────────────┘
               │ read/write                        │ retrieve
               ▼                                   ▼
┌──────────────────────────────┐     ┌──────────────────────────────────┐
│   L3 — MEMORY (MongoDB)       │     │   L4 — KNOWLEDGE (Qdrant + RAG)   │
│   Customer State, interaction │     │   Inventory embeddings, pricing,  │
│   history, Deal, audit trail  │     │   FAQs, objection scripts, RERA   │
└──────────────┬────────────────┘     └───────────────┬────────────────┘
               └───────────────────┬───────────────────┘
                                    ▼
                ┌────────────────────────────────────────┐
                │   L5 — GOVERNANCE LAYER ◄── INVARIANT   │
                │   DNC · TRAI Hours · AI Disclosure ·    │
                │   RERA · Consent · Budget Authority     │
                │   Allow / Block / Escalate              │
                └───────────────────┬──────────────────────┘
                                    ▼ (only if Allowed)
                ┌────────────────────────────────────────┐
                │   L6 — CONTROLLED TOOL EXECUTION (MCP)  │
                │   Telephony | WhatsApp | Email |        │
                │   Calendar | CRM Write | Doc Store      │
                └───────────────────┬──────────────────────┘
                                    ▼
                ┌────────────────────────────────────────┐
                │   L7 — RESPONSE & DASHBOARD              │
                │   Voice/Text to customer · Live WS push  │
                │   to React dashboard · Memory update     │
                └────────────────────────────────────────┘
```

**Design rule carried from the Vision Document:** L5 sits between "decision" (L2–L4) and "effect" (L6) as a mandatory checkpoint, not a parallel advisory service. An agent cannot call L6 directly; it can only submit a proposed action to L5, which either forwards it to L6, blocks it, or routes it to a human approval queue.

---

## 3. Service Decomposition

| Service | Owns | Communicates Via |
|---|---|---|
| **API Gateway** | Authentication, request routing, rate limiting | REST (external clients) → internal services |
| **Lead Service** | Lead/Pre-Lead CRUD, de-duplication, campaign attribution | REST internally; emits `LeadCreated`, `LeadUpdated` |
| **Agent Runtime** | Event consumption, Customer State evaluation, NBA decisioning, specialized agent dispatch | Consumes event bus; calls Governance Layer; calls Tool Execution Layer |
| **Voice Service** | Pipecat pipeline orchestration, STT/TTS/LLM turn-taking during a live call | Invoked by Agent Runtime (Qualification/Site Visit/Payment Support agents); emits `CallCompleted` |
| **Governance Service** | Hard-rule evaluation (deterministic), LLM-assisted ambiguous-action evaluation, audit logging | Synchronous call from Agent Runtime before any L6 action; writes to Audit Log store |
| **Knowledge Service** | Vector embedding generation, semantic retrieval, RAG document ingestion | Called by Property Matching Agent and Qualification Agent (objection scripts) |
| **Tool Execution Service (MCP Registry)** | Adapter layer to external systems (telephony, WhatsApp, calendar, email) | Invoked only by the Governance Service after an "Allow" decision |
| **CRM Service** | Deal, Site Visit, Quotation, Booking, Payment record CRUD | REST internally; emits domain events |
| **CP Service** | Channel Partner registration, referral tagging, commission calculation | REST; separate auth context for CP portal users |
| **Analytics Service** | Aggregation queries for dashboard views | Reads from CRM Service and Audit Log store; pushes via WebSocket |
| **Notification/Scheduler Service** | Celery-based scheduling for reminders, retries, stall detection | Triggered by time-based rules and Agent Runtime requests |
| **Frontend (React SPA)** | CRM Dashboard, CP Portal, (future) Support Portal | REST + WebSocket to API Gateway |

**Ownership mapping to team domains (Project Rulebook §2):**
- Agent Runtime, Governance Service, event bus, deployment → *Agent Runtime & System Architecture* domain
- Voice Service, Tool Execution/MCP adapters → *Voice Pipeline & External Integrations* domain
- Frontend, API Gateway contract → *Frontend & API Design* domain
- Knowledge Service, CRM/Lead data model, Analytics aggregation → *Data & Intelligence* domain

---

## 4. Data Flow Diagrams

### 4.1 Lead Ingestion Flow

```
Portal/Web Form/WhatsApp/Inbound Call
        │
        ▼
[API Gateway] → [Lead Service]
        │  de-dup check (phone/email fuzzy match)
        │  campaign attribution lookup
        ▼
  Lead exists? ──Yes──► create Pre-Lead only
        │No
        ▼
  create Lead + Pre-Lead
        │
        ▼
  emit `LeadCreated` → Event Bus
```

### 4.2 Voice Qualification Call Flow

```
Event Bus: LeadCreated
        │
        ▼
[Agent Runtime] loads Customer State → selects Qualification Agent
        │
        ▼
[Governance Service] checks: DNC, TRAI hours, consent
        │  Blocked? → log + queue/skip
        │  Allowed
        ▼
[Tool Execution / Telephony MCP] places outbound call
        │
        ▼
[Voice Service] Pipecat pipeline: Deepgram STT → LangGraph reasoning
  (opens with mandatory AI disclosure) → ElevenLabs TTS
        │  mid-call: calls Knowledge Service for top-3 property match
        │  mid-call: buyer says "human" → immediate warm transfer (bypasses NBA)
        ▼
  Call ends → transcript + structured summary generated
        │
        ▼
  emit `CallCompleted` → [Agent Runtime] updates Customer State
        │
        ▼
  NBA re-evaluated → next agent dispatched (Site Visit / Follow-up / none)
```

### 4.3 Site Visit Booking Flow

```
CallCompleted (buyer agreed to visit)
        │
        ▼
[Agent Runtime] dispatches Site Visit Agent
        │
        ▼
[Governance Service] checks site office hours, consent for WhatsApp
        ▼
[Tool Execution / Calendar MCP] books slot on agent calendar
        │
        ▼
[Tool Execution / WhatsApp MCP] sends confirmation (DLT template)
        │
        ▼
[Notification/Scheduler Service] schedules T-2hr reminder job
```

### 4.4 Booking & Payment Flow (P1/P2 depth)

```
Deal reaches "Booked"
        │
        ▼
[CRM Service] creates Booking record, sets unit availability = Booked
        │
        ▼
Payment plan selected → [CRM Service] generates installment schedule
        │
        ▼
[Notification/Scheduler Service] schedules T-7/T-3/T-0/T+3/T+7 reminder jobs
        │  each job → Governance check (DLT template validation) → Tool Execution
```

---

## 5. Event Architecture

Events are the coordination mechanism between L1 (input), L2 (Agent Runtime), and L3 (Memory). This directly implements Vision Document V2's Section 21 mandate to formalize an Event-Driven Architecture rather than the batch/cron-style automation in V1.

| Event | Published By | Subscribed By | Payload (key fields) |
|---|---|---|---|
| `lead.created` | Lead Service | Agent Runtime, Analytics Service | leadId, campaignId, source, rawInquiry |
| `prelead.created` | Lead Service | Analytics Service | preLeadId, leadId, channel |
| `call.completed` | Voice Service | Agent Runtime, CRM Service, Analytics Service | callId, leadId, transcript, extractedFields, sentiment |
| `call.failed` | Voice Service | Agent Runtime (triggers fallback), Notification Service | callId, leadId, failureReason |
| `sitevisit.scheduled` | CRM Service | Notification Service, Analytics Service | visitId, leadId, scheduledAt |
| `sitevisit.noshow` | CRM Service / scheduled job | Agent Runtime | visitId, leadId |
| `sitevisit.completed` | CRM Service | Agent Runtime, Analytics Service | visitId, feedback, interestLevel |
| `deal.stage_changed` | CRM Service | Agent Runtime, Analytics Service, Governance Service (high-value gate) | dealId, fromStage, toStage, dealValue |
| `quotation.discount_requested` | Quotation Agent | Governance Service (routes to manager) | quotationId, discountPct |
| `payment.due` | Scheduler Service | Agent Runtime | bookingId, installmentId, dueDate |
| `payment.overdue` | Scheduler Service | Agent Runtime, Analytics Service | bookingId, installmentId, daysOverdue |
| `governance.decision_logged` | Governance Service | Analytics Service (compliance dashboards) | actionType, decision, ruleTrace |
| `consent.withdrawn` | Lead/CRM Service | Agent Runtime (pauses sequences), Governance Service | leadId, channel |

**Transport:** Redis Streams for the MVP (already in the stack for caching/Celery), with consumer groups per subscribing service. This avoids introducing a new infrastructure dependency (e.g., Kafka) for a project-scale event volume (target: 500 events/minute per SRS NFR-SCALE-002), while still giving at-least-once delivery and replay.

---

## 6. Technology Stack Decisions

Per user direction, the candidate stack from Vision Document V2 Section 12 is adopted as the locked stack for implementation. Justification is stated concisely per layer rather than as a full comparative evaluation.

| Layer | Technology | Justification |
|---|---|---|
| Frontend | React.js + Tailwind CSS | Team familiarity; component-driven UI fits a dashboard with many repeating card/table patterns |
| Frontend | React Flow | Purpose-built for the drag-and-drop pipeline Kanban view (FR-DASH-001) |
| Frontend | Recharts / Chart.js | Lightweight, sufficient for the analytics chart types required (bar, line, funnel) — no need for a heavier viz library |
| Frontend | Socket.IO (client) | Simple abstraction over WebSocket with automatic reconnection, needed for FR-DASH-001/002 live updates |
| Backend | FastAPI (Python 3.11) | Async-native, which matters because the Agent Runtime and voice pipeline are I/O-bound (LLM calls, telephony); auto-generates OpenAPI schema feeding directly into D-06 |
| Backend | Celery + Redis | Mature scheduling story for time-based jobs (payment reminders, stall detection, retry calls) — required by FR-PAY-002–006, FR-AGT-005 |
| Agent Runtime | LangGraph | Explicit state-machine modeling of agent reasoning graphs, which matches the Agent Architecture requirement (D-07) for auditable, inspectable decision paths — important for a Governance Layer that must intercept every step |
| Agent Runtime | LangChain | Tool-wrapper and prompt-template utilities layered under LangGraph; avoids reimplementing standard LLM plumbing |
| LLM | Claude Sonnet / GPT-4o | Two-provider strategy for cost/latency experimentation and as a resilience fallback (VD §16.1: "LLM API unavailable" is a named failure mode) |
| Voice AI | Pipecat | Purpose-built real-time voice agent orchestration framework; handles the STT/LLM/TTS turn-taking loop directly, avoiding a bespoke implementation |
| Voice AI | Deepgram | Streaming STT with sub-300ms latency, required to hit the <800ms round-trip target (FR-VOICE-001) |
| Voice AI | ElevenLabs | Natural-sounding TTS with configurable persona/voice, supports the transparency requirement that the AI still sound clearly synthetic-but-professional per disclosure norms |
| Memory DB | MongoDB Atlas | Document model fits the heterogeneous, evolving Customer State object (VD §8.2) better than a rigid relational schema; managed hosting reduces DevOps burden for a student team |
| Vector DB | Qdrant | Open-source, self-hostable, purpose-built for the semantic property-matching and RAG retrieval use cases (D-07); avoids vendor lock-in for a project with no production budget |
| Cache | Redis | Reused for session cache, rate limiting, Celery broker, and event bus transport — one piece of infrastructure serving four purposes, appropriate for team/infra scale |
| Tool Integration | MCP (Model Context Protocol) | Standardizes how agents request external actions (L6), which is the architectural seam that makes the Governance Layer enforceable — no agent can bypass MCP to call an external API directly |
| Observability | Langfuse | LLM-specific tracing (prompt/response/cost per step) that generic APM tools don't provide; needed to debug and evaluate agent reasoning quality (Testing Strategy, D-11) |
| Deployment | Docker + Docker Compose | Sufficient orchestration for a single-environment academic deployment; avoids the operational overhead of Kubernetes for a 4-person team |
| CI/CD | GitHub Actions | Matches the existing GitHub-based Git workflow in the Project Rulebook; no separate CI account needed |

**Telephony provider:** Not locked in this version — remains PRD Open Question Q-1. Twilio, Exotel, and Plivo are the three candidates named in Vision Document V2 Section 12; final selection depends on sandbox account availability and Indian PSTN/DLT integration support, to be resolved before D-12 (Integration Specification) is finalized.

---

## 7. External Integration Points

| Integration | Purpose | Direction | Governed By L5? |
|---|---|---|---|
| Property Portals (99acres, MagicBricks, Housing.com) | Inbound lead webhook | Inbound | N/A (ingestion, not outreach) |
| WhatsApp Business API (Meta Cloud API) | Confirmations, reminders, follow-ups | Outbound | Yes — DLT template + consent check |
| Telephony (Twilio/Exotel/Plivo — TBD) | Outbound qualification/feedback/escalation calls | Outbound | Yes — DNC + TRAI hours + disclosure |
| Google Calendar / Outlook | Site visit slot booking | Outbound (write) | Yes — office hours check |
| Email (SMTP/SendGrid) | Follow-up sequences, quotations | Outbound | Yes — consent check |
| Google Maps API | Embed location in buyer communication | Outbound (data enrichment) | No (non-customer-facing action trigger) |
| Payment Gateway | Read-only payment status | Inbound (read) | N/A — no write access per Scope Boundaries |

All outbound integrations are accessed exclusively through the MCP Tool Execution layer (L6), never directly from agent code — this is the mechanism that makes NFR-MAINT-002 (SRS) enforceable.

---

## 8. Deployment Architecture

**Environments:** `dev` (local Docker Compose, per-developer), `staging` (shared, used for demo rehearsal and QA sampling), no separate `production` environment is required for an academic prototype — `staging` serves as the demo environment.

```
docker-compose.yml services:
  - api-gateway
  - lead-service
  - agent-runtime
  - voice-service
  - governance-service
  - knowledge-service
  - crm-service
  - cp-service
  - analytics-service
  - scheduler (celery worker + beat)
  - mongodb
  - qdrant
  - redis
  - frontend
```

Each service is an independently deployable container; in the academic-scale deployment several logically-separate services (e.g., Lead Service, CRM Service, CP Service) may be packaged as a single FastAPI process with internal module boundaries to reduce operational overhead, provided the boundaries defined in Section 3 are respected in code structure — a decision to be finalized by the owning team member during implementation, since this is not a production system requiring hard process isolation.

**CI/CD pipeline (GitHub Actions):** lint → unit tests → build Docker images → (on merge to `main`) deploy to staging.

---

## 9. Scalability Design

The prototype's scale target is explicitly stated in the SRS (NFR-SCALE-001/002): 500 events/minute, 50 concurrent voice sessions. This does not require a distributed-systems-grade design; the following choices provide headroom without overengineering:

- **Agent Runtime and Voice Service** are stateless per-request (state lives in MongoDB/Redis), so horizontal scaling is a matter of adding container replicas behind the API Gateway.
- **Redis Streams consumer groups** allow multiple Agent Runtime replicas to consume events in parallel without duplicate processing.
- **Qdrant** supports read replicas if match-query volume becomes a bottleneck; not needed at prototype scale.
- **MongoDB Atlas** auto-scaling tiers absorb write-volume growth without schema changes.

No load-balancing or auto-scaling automation is being built for the academic deliverable; this section documents the design's *capacity* to scale, which is a discussion point for the Research Paper (D-16), not an implementation requirement this year.

---

## 10. Failure Modes & Resilience

Reiterating and formalizing Vision Document V2 Section 16 as architectural requirements:

| Failure | Architectural Response |
|---|---|
| Governance Service unavailable | Agent Runtime treats this as a hard dependency failure — all L6 dispatch calls fail closed (blocked, not allowed-by-default). System enters Safe Mode. |
| LLM API unavailable | Voice Service catches the failure, plays a pre-recorded fallback message, ends the call gracefully, and emits `call.failed` for human callback scheduling. |
| Memory Layer (MongoDB) unavailable | Voice Service can still complete a call using a stateless script (no personalization), but new Lead ingestion is paused since Lead Service cannot persist records. |
| Redis (event bus) unavailable | No new events propagate; in-flight calls complete, but NBA dispatch halts until Redis recovers. This is an accepted single point of failure at prototype scale — documented as a Risk Register item (D-14), not solved with a redundant broker this year. |
| Voice pipeline mid-call failure | Pipecat pipeline catches the exception, plays the fallback message defined in VD §10, and triggers manager alert. |

This section defines the *architectural hook* for each response; the exact operational runbook belongs in the Infrastructure & DevOps Document (D-09).

---

*NEXUS System Architecture Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
