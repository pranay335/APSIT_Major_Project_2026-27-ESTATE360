# NEXUS — Agent Architecture Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-07
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), SRS V1.0, System Architecture V1.0
**Project:** NEXUS — Autonomous AI-Powered Real Estate CRM
**Group No.** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Academic Year:** 2025–2026
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

1. [Purpose](#1-purpose)
2. [Agent Taxonomy](#2-agent-taxonomy)
3. [State Machine Design (LangGraph)](#3-state-machine-design-langgraph)
4. [Tool Registry](#4-tool-registry)
5. [Prompt Architecture](#5-prompt-architecture)
6. [Memory Architecture](#6-memory-architecture)
7. [RAG Pipeline Design](#7-rag-pipeline-design)
8. [Governance Integration Points](#8-governance-integration-points)
9. [Fallback & Error Handling](#9-fallback--error-handling)
10. [Evaluation Framework](#10-evaluation-framework)

---

## 1. Purpose

This is the most unique document in the project, per the Project Rulebook (D-07 rationale): NEXUS's value is the autonomous agent, not the CRUD layer around it. This document defines exactly how the agent decides what to do, what it is allowed to touch, what it remembers, and where the Governance Layer can veto it — at a level of detail from which the Agent Runtime can actually be implemented.

---

## 2. Agent Taxonomy

Per Vision Document V2 Section 8.3, NEXUS is a **swarm of specialized agents** under one central runtime — not one monolithic prompt.

| Agent | Responsibility | Invoked By |
|---|---|---|
| **Central Agent Runtime** | Not itself a "worker" agent — it is the orchestrator. Consumes events, loads Customer State, runs the NBA decision, dispatches exactly one specialized agent per cycle. | Event Bus |
| **Qualification Agent** | Conducts the voice qualification dialogue: intro, disclosure, budget/config/location/timeline discovery, objection handling. | Runtime, on `lead.created` or scheduled retry |
| **Property Matching Agent** | Queries the Knowledge Layer for top-3 available units matching stated/inferred preferences. | Called synchronously *within* a Qualification Agent turn, and independently on new-inventory proactive-match events |
| **Site Visit Agent** | Negotiates a visit time, books the Calendar MCP slot, sends confirmations, handles no-show re-scheduling. | Runtime, on buyer agreement (mid-call handoff) or `sitevisit.noshow` |
| **Follow-Up & Re-engagement Agent** | Drafts and sends DLT-compliant WhatsApp/email follow-ups based on Customer State, not a fixed day-offset. | Runtime, on NBA decision "follow up" or stall detection |
| **Quotation Agent** | Generates pricing sheets from Deal/unit data; raises discount-approval requests. | Runtime, on buyer request or NBA decision "send quotation" |
| **Payment Support Agent** | Triages payment queries, schedules reminders, escalates overdue accounts. | Scheduler (`payment.due`/`payment.overdue`) |

Each specialized agent is a **LangGraph subgraph** invoked by the Runtime's top-level graph — not a separate microservice with its own event loop. This keeps state handoff (Customer State, call context) in-process and avoids re-serializing large context across a network boundary mid-call, which would jeopardize the <800ms voice latency target (NFR-PERF-001).

---

## 3. State Machine Design (LangGraph)

### 3.1 Top-Level Runtime Graph

```
                    ┌─────────────┐
        ┌──────────►│ EVENT_ENTRY │
        │           └──────┬──────┘
        │                  ▼
        │           ┌─────────────────┐
        │           │ LOAD_CUSTOMER_  │
        │           │     STATE       │
        │           └──────┬──────────┘
        │                  ▼
        │           ┌─────────────────┐
        │           │  NBA_DECISION   │──────► (LLM + rule-based hybrid, see 3.3)
        │           └──────┬──────────┘
        │                  │
        │      ┌───────────┼───────────┬────────────┬─────────────┐
        │      ▼           ▼           ▼            ▼             ▼
        │  QUALIFY     SITE_VISIT   FOLLOW_UP    QUOTATION   PAYMENT_SUPPORT
        │  (subgraph)  (subgraph)   (subgraph)   (subgraph)  (subgraph)
        │      │           │           │            │             │
        │      └───────────┴───────────┴────────────┴─────────────┘
        │                              ▼
        │                    ┌───────────────────┐
        │                    │ GOVERNANCE_CHECK   │──── Blocked ───► LOG_AND_HALT
        │                    └─────────┬──────────┘
        │                       Allowed│
        │                              ▼
        │                    ┌───────────────────┐
        │                    │  EXECUTE_TOOL      │ (via MCP, L6)
        │                    └─────────┬──────────┘
        │                              ▼
        │                    ┌───────────────────┐
        │                    │ UPDATE_MEMORY_&_   │
        │                    │  EMIT_EVENT        │
        │                    └─────────┬──────────┘
        └──────────────────────────────┘  (loop: new event may re-enter)
```

**Key property:** `GOVERNANCE_CHECK` is a single mandatory node that every specialized-agent subgraph routes through before `EXECUTE_TOOL` — it is not duplicated per-subgraph and cannot be skipped by a subgraph's internal routing. This is the LangGraph-level implementation of the Vision Document's non-negotiable invariant.

### 3.2 Qualification Agent Subgraph (representative detail)

```
ENTRY → DISCLOSURE_STATEMENT (hard-coded, not LLM-generated — see 5.2)
      → CONFIRM_INQUIRY
      → QUALIFY_LOOP:
            ASK_BUDGET → ASK_CONFIG → ASK_LOCATION → ASK_TIMELINE → ASK_FINANCING
            (each node: LLM turn, conditional edge on "answered" vs "needs clarification"
             vs "off-topic/objection detected")
      → [conditional] OBJECTION_DETECTED → RAG_OBJECTION_RESPONSE → return to QUALIFY_LOOP
      → [conditional] HUMAN_REQUESTED (checked on every turn, highest priority edge) → WARM_TRANSFER (exits graph immediately, bypasses remaining nodes)
      → PROPERTY_MATCH_CALL (invokes Property Matching Agent subgraph)
      → PRESENT_SHORTLIST
      → OFFER_SITE_VISIT → [conditional] ACCEPTED → handoff to Site Visit Agent
      → CALL_SUMMARY → EXIT (emits call.completed)
```

**The `HUMAN_REQUESTED` edge is checked at every node, not only at designated decision points** — this is the direct implementation of FR-GOV-006 ("not deferrable by any agent logic"). In LangGraph terms, this is modeled as a graph-level interrupt condition evaluated before each node transition, not as one branch among the qualification flow's normal conditional edges.

### 3.3 NBA Decision Logic

The NBA node is a **hybrid**, not a pure LLM call:

1. **Deterministic pre-filter:** hard state checks that don't need LLM reasoning (e.g., "is it within calling hours," "has this Lead's consent for voice been withdrawn," "is a human approval already pending for this Deal") — these can short-circuit the decision without invoking an LLM at all.
2. **LLM reasoning step:** given the Customer State (stage, objections, last interaction, sentiment trend) and a structured decision prompt, the LLM selects the next action from a **closed set** of valid NBA outputs (not free text) — `{qualify, retry_call, send_followup_whatsapp, send_followup_email, book_site_visit, reengage, escalate_to_manager, no_action}`.
3. **Post-filter:** the selected action is checked against the Governance Layer's applicability (e.g., an LLM cannot select `qualify` if DNC-blocked; that combination is rejected before reaching `GOVERNANCE_CHECK` and re-decided).

This mirrors the Vision Document V2 Section 8.3 examples (missed visit + high engagement → reschedule WhatsApp; price objection → wait 24h then ROI email) as *learned patterns the LLM reasons over*, not as hardcoded if/else rules — the hardcoding is reserved for compliance, not business logic.

---

## 4. Tool Registry

Every tool is invoked exclusively through the MCP layer (L6, per HLD Section 3), never called directly by agent code. This table is the contract between agent code and the Tool Execution Service.

| Tool | Input Schema | Output Schema | Permission Level |
|---|---|---|---|
| `telephony.place_call` | `{leadId, phoneNumber, agentPersona}` | `{callId, status}` | Governance-gated (DNC + hours + consent) |
| `telephony.warm_transfer` | `{callId, targetAgentId}` | `{transferStatus}` | Ungated — always allowed once triggered (human opt-out is never blocked) |
| `whatsapp.send_template` | `{leadId, templateId, params}` | `{messageId, status}` | Governance-gated (DLT registration + consent) |
| `email.send` | `{leadId, templateId, params}` | `{messageId, status}` | Governance-gated (consent) |
| `calendar.book_slot` | `{agentId, startTime, durationMin, leadId}` | `{eventId, confirmed}` | Governance-gated (office hours) |
| `calendar.cancel_slot` | `{eventId}` | `{cancelled}` | Ungated (cleanup action, not customer-facing) |
| `crm.update_lead_stage` | `{leadId, newStage}` | `{updated}` | Governance-gated only if transition triggers high-value gate (F-11.8) |
| `crm.create_quotation` | `{dealId, unitId, discountPct}` | `{quotationId, status}` | Governance-gated if `discountPct > threshold` |
| `knowledge.retrieve_matches` | `{leadId or preferences}` | `{units: [...]}` | Ungated (read-only retrieval, not a customer-facing action) |
| `knowledge.retrieve_rag` | `{query, collection}` | `{chunks: [...]}` | Ungated (read-only) |
| `governance.check` | `{proposedAction, context}` | `{decision, rulesChecked, reason}` | N/A — this *is* the gate, not a gated tool |
| `audit.log` | `{actionType, decision, ...}` | `{logId}` | Ungated (writing the record is never itself a governed action) |

**Permission level rule:** read-only retrieval tools and the governance/audit tools themselves are ungated by definition (gating the gate would be circular); every tool with a customer-facing or state-mutating *external* effect is gated.

---

## 5. Prompt Architecture

### 5.1 System Prompt Layering

Each specialized agent's system prompt is composed of layered, versioned blocks, assembled at runtime rather than hand-written per call:

```
[BASE IDENTITY BLOCK]      — who the agent is, tone, persona (versioned, rarely changes)
[COMPLIANCE BLOCK]         — non-negotiable disclosure/consent language (Section 5.2 — never LLM-paraphrased)
[TASK BLOCK]               — this agent's specific job (qualification, site visit, etc.)
[DYNAMIC CONTEXT BLOCK]    — injected per-call: Customer State, prior interaction summary, matched properties
[TOOL AVAILABILITY BLOCK]  — which of the Section 4 tools this agent may request this turn
[OUTPUT FORMAT BLOCK]      — structured output schema (for the closed-set NBA-relevant decisions)
```

### 5.2 The Disclosure Statement Is Not LLM-Generated

The mandatory AI disclosure statement (Vision Document V2 §14.5) is **hard-coded and injected verbatim** as the first utterance of every outbound call — it is not produced by the LLM from an instruction like "tell the buyer you are an AI." This is a deliberate architectural choice: an LLM instruction can drift, be paraphrased, or be skipped under prompt pressure; a hard-coded first turn cannot. The `disclosureConfirmed` field on CallRecord (Database Design §4.12) is set to `true` automatically for this reason — it's set by the system delivering the string, not inferred by a post-hoc transcript scan for the mandatory-call case. The transcript scan (FR-GOV-003 audit) exists to catch drift in *other* calls (e.g., mid-call re-engagement scripts) where dynamic phrasing is used.

### 5.3 Prompt Versioning & Testing

- Every system prompt block is stored with a version tag (`qualification_v3`, `objection_handling_v2`) in the prompt registry, not inline in code.
- A prompt change requires: (a) a diff review by the domain owner, (b) a run against the Evaluation Framework's regression test set (Section 10) before deployment.
- Langfuse (per HLD Section 6) traces which prompt version produced which call outcome, enabling correlation between a prompt change and a shift in qualification accuracy or disclosure compliance.

---

## 6. Memory Architecture

Directly implements the Memory vs. Knowledge separation mandated in Vision Document V2 Sections 8.2 and 21.

| Type | Scope | Storage | Lifetime |
|---|---|---|---|
| **Session Memory** | Current call/interaction only — turn history, in-progress qualification answers | In-process (LangGraph state) during the call, flushed to Long-Term Memory at call end | Duration of the call |
| **Long-Term Memory** | Everything that happened with this specific customer: interaction arc, sentiment trend, objections, prior quotations | MongoDB — `Lead.customerState`, `CallRecord`, `Pre-Lead` history | Per Section 9 of the Database Design (3 years post-closure, then anonymized) |
| **Knowledge** | Shared reference data used by all customers' interactions: inventory, pricing, FAQs, objection scripts, RERA text | Qdrant + MongoDB (`PropertyUnit`, `PropertyProject`) | Persists independent of any Lead's lifecycle |

**Memory summarization:** rather than replaying a full transcript history into every prompt (which would blow the context window and cost budget after a handful of interactions), the `customerState.memorySummary` field is an LLM-generated running summary, re-generated after every `call.completed` event by folding the new call's outcome into the prior summary — this keeps the injected `DYNAMIC CONTEXT BLOCK` (Section 5.1) bounded in size regardless of how many times a Lead has been contacted.

**Why this separation matters architecturally, not just conceptually:** Knowledge (property inventory, pricing) is queried by *every* Lead's Qualification Agent simultaneously and must be consistent and centrally updatable (e.g., a price change should be visible to the next call within seconds); Memory is per-Lead and must never leak across Leads. Keeping them in physically distinct collections/stores (rather than, say, embedding a copy of relevant inventory data into each Lead document) prevents staleness and cross-contamination.

---

## 7. RAG Pipeline Design

| Step | Detail |
|---|---|
| **Ingestion** | Source documents: objection-handling scripts, RERA-compliant clause templates, FAQs, project brochures. Ingested via a document loader into chunks. |
| **Chunking** | Semantic chunking (not fixed-length) for scripts and FAQs — each chunk is one complete objection/response pair or one FAQ entry, since retrieving a half-answer is worse than retrieving one full, slightly-longer chunk. |
| **Embedding** | Same embedding model used for property/preference embeddings (Database Design §6), for consistency of the vector space tooling, though these are logically separate Qdrant collections. |
| **Retrieval** | Top-k (k=3) similarity search filtered by `objectionCategory` or `projectId` payload field, mirroring the availability-status pre-filter pattern used for property matching (Database Design §6). |
| **Ranking** | Similarity score alone for MVP; a reranking model is out of scope for this academic year (documented as future work, not a gap in this version). |
| **Use in conversation** | Retrieved chunks are injected into the `DYNAMIC CONTEXT BLOCK` as reference material the LLM may draw from — the LLM is instructed to ground its objection response in the retrieved script, not to fabricate compliance-sensitive claims (e.g., possession dates, legal terms) beyond what the retrieved/structured data supports. |

---

## 8. Governance Integration Points

This section is the direct bridge between this document and the Governance & Compliance Engine (Vision Document V2 §8.11) and the HLD's L5 layer.

| Point in Agent Flow | Governance Check Performed | Reference |
|---|---|---|
| Before `telephony.place_call` | DNC, TRAI hours, consent (call channel) | FR-GOV-001/002/005 |
| First utterance of any outbound call | Disclosure statement delivery (hard-coded, Section 5.2) | FR-GOV-003 |
| Every conversational turn | RERA disclosure content present when discussing the project | FR-GOV-004 |
| Every conversational turn | Human-transfer-request detection (highest-priority interrupt) | FR-GOV-006 |
| Before `whatsapp.send_template` / `email.send` | Consent (channel-specific), DLT template validity | FR-GOV-005, FR-GOV-012 |
| Before any discount is included in a Quotation | Budget authority threshold | FR-GOV-007 |
| On `deal.stage_changed` → Negotiation with `dealValue > ₹1 Cr` | High-value deal gate | FR-GOV-008 |
| Every proposed action, regardless of outcome | Audit log write | FR-GOV-009/010 |
| Weekly, on a random 10% sample of `CallRecord` | Call QA automated + human review | FR-GOV-011 |

**Ambiguous action handling:** per Vision Document V2 §8.11, hard rules (DNC, hours, disclosure, consent) are deterministic — no LLM is in that decision path at all. Only genuinely ambiguous cases (e.g., "is this buyer request off-script enough to warrant a human transfer offer") are evaluated by an LLM against a structured policy prompt, and *that* LLM's output only ever selects from `{allow, escalate}` — it cannot itself select "block a hard rule," because hard rules never reach the LLM step to begin with.

---

## 9. Fallback & Error Handling

Consolidates the fallback logic from Vision Document V2 Section 10 into agent-graph-level handling, extending the failure-mode table from the HLD (Section 10) with agent-specific detail.

| Failure | Agent Graph Behavior |
|---|---|
| STT repeated misunderstanding (2 consecutive) | Qualification subgraph's clarification-retry counter exceeds threshold → routes to `OFFER_HUMAN_TRANSFER` node instead of a third retry |
| LLM timeout mid-call | Node-level timeout wrapper catches the failure → routes to `GRACEFUL_CONCLUDE` node (plays fallback message, ends call, emits `call.failed`) rather than retrying indefinitely |
| No answer | Runtime catches `telephony.place_call` non-connect status → dispatches Follow-Up Agent with a "brochure + retry" NBA action, does not treat this as a qualification failure requiring escalation |
| Off-script/out-of-domain request | Qualification Agent's LLM turn is instructed to recognize its own scope boundary and route to `OFFER_HUMAN_TRANSFER` rather than attempting an ungrounded answer |
| Governance blocks an action mid-flow | `GOVERNANCE_CHECK` failure routes to `LOG_AND_HALT`, which does not retry the same action automatically — a blocked action requires either a state change (e.g., consent granted) or human override (approval flow) before being re-attempted, preventing a retry loop against a hard rule |
| Tool execution failure (e.g., Calendar MCP down) | `EXECUTE_TOOL` failure routes to a degraded-path node that creates a human task rather than silently failing (per HLD §10's calendar-booking-failure example) |

---

## 10. Evaluation Framework

Defines how agent quality is measured, feeding directly into the Testing Strategy Document (D-11) and the Accuracy Validation Methodology already stated in Vision Document V2 Section 17.

| Dimension | Method | Target (from VD §17) |
|---|---|---|
| Qualification accuracy | 100 random calls, human expert compares AI-extracted fields vs. ground truth | >85% |
| Property match precision | 50 synthetic buyer profiles against seeded inventory, domain expert evaluation of top-3 relevance | >90% top-3 |
| Disclosure compliance | Automated transcript scan on every call (not sampled) | 100% |
| Governance hard-rule compliance | Automated audit log analysis across all test calls | 100% (zero DNC violations, zero outside-hours calls) |
| NBA decision quality | Manual review of a sample of NBA decisions against the intended behavior described in VD §8.3's worked examples | Qualitative pass/fail per reviewed case; no numeric target set yet — to be defined further in D-11 |
| Regression safety on prompt changes | Every prompt version change is run against a fixed regression test-call set before deployment (Section 5.3) | No regression in qualification accuracy or disclosure compliance vs. prior version |

**What this framework deliberately does not attempt:** a full adversarial red-team suite for jailbreak resistance is out of scope for this academic year's evaluation — the Testing Strategy Document (D-11) will state whether any lightweight version of this is feasible given team size and timeline, rather than this document overclaiming a security guarantee it cannot back with actual testing capacity.

---

*NEXUS Agent Architecture Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
