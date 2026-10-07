# NEXUS — Product Requirements Document (PRD)

## Autonomous AI-Powered CRM for the Indian Real Estate Market

---

| Field | Details |
|---|---|
| **Document ID** | NEXUS-PRD-001 |
| **Version** | 1.0 |
| **Status** | Draft — Derived from Vision Document v2.0 (Rev 2) |
| **Source Document** | NEXUS Vision Document v2.0 (Rev 2), Document ID NEXUS-VIS-002 |
| **Project** | NEXUS — Autonomous AI-Powered Real Estate CRM |
| **Group No.** | 14 |
| **Institute** | A. P. Shah Institute of Technology |
| **Department** | Computer Science & Engineering (AI & ML) |
| **Academic Year** | 2026–27 |
| **Guide** | Prof. VijayaBharathi Jagan |
| **Team** | Umesh Phulare · Ved Sawant · Pranay Bhere · Vinay Patil |

> **Purpose of this document:** The Vision Document defines *what NEXUS is* and *why it exists*. This PRD defines *exactly what gets built, in what order, and how we know each piece is done*. Per the Project Rulebook (D-01), this is the scope agreement the team builds against.

---

## Table of Contents

1. [Product Summary](#1-product-summary)
2. [Prioritized Feature List](#2-prioritized-feature-list)
3. [User Stories](#3-user-stories)
4. [Acceptance Criteria](#4-acceptance-criteria)
5. [MVP Scope Definition](#5-mvp-scope-definition)
6. [Out of Scope](#6-out-of-scope)
7. [Feature Dependency Map](#7-feature-dependency-map)
8. [Appendix](#8-appendix)

---

## 1. Product Summary

NEXUS is an event-driven, multi-agent CRM that autonomously executes the real estate lead-to-deal lifecycle — lead intake, voice-based qualification, semantic property matching, site visit scheduling, quotation, booking, and post-booking support — with a structural Governance Layer (RERA, DNC, TRAI calling hours/DLT, AI disclosure, DPDP consent) gating every autonomous action. The system is built around 12 functional modules and a phased trust-building rollout (Assisted → Supervised Autonomy → Full Autonomy).

This PRD translates those 12 modules into buildable, prioritized, testable requirements.

---

## 2. Prioritized Feature List

Priority key: **P0** = Must-have for minimum viable core (system doesn't function without it) · **P1** = Should-have (important for a complete MVP demo, but the core system works without it; select P1 items are included in the MVP as stretch goals) · **P2** = Nice-to-have (build if time permits, deferred past MVP).

### 2.1 Module 1 — Campaign & Lead Source Management

| # | Feature | Priority |
|---|---|---|
| 1.1 | Create/manage Parent and Child Campaigns (source type, dates, budget, target) | P0 |
| 1.2 | Auto-tag every Lead and Pre-Lead to a Child Campaign at creation | P0 |
| 1.3 | Inbound webhook ingestion from property portals with auto campaign-tagging | P0 |
| 1.4 | UTM parameter parsing on web forms mapped to campaign hierarchy | P1 |
| 1.5 | Campaign performance dashboard (leads, qualification rate, visits, bookings, cost-per-lead) | P1 |
| 1.6 | AI-generated real-time campaign ROI summary | P2 |

### 2.2 Module 2 — Customer State & Lead Management

| # | Feature | Priority |
|---|---|---|
| 2.1 | Unified Lead record (identity, contact, requirements, co-applicant) | P0 |
| 2.2 | Pre-Lead record linked to Lead, deduplicated per touchpoint | P0 |
| 2.3 | Dynamic Customer State: stage, intent, objections, pending tasks | P0 |
| 2.4 | Memory (interaction history) vs. Knowledge (inventory/pricing/FAQ) separation in storage architecture | P0 |
| 2.5 | Lead Score (0–100) computed and updated per interaction | P1 |
| 2.6 | Win Probability (0–100%) computed from interaction history | P1 |
| 2.7 | Communication preference tracking (channel, best time to contact) | P1 |

### 2.3 Module 3 — Specialized Agent Swarm & Next Best Action (NBA)

| # | Feature | Priority |
|---|---|---|
| 3.1 | Central Agent Runtime (LangGraph) — event listener, state parser, agent dispatcher | P0 |
| 3.2 | Qualification Agent — voice-based discovery, budget alignment, objection handling | P0 |
| 3.3 | Property Matching Agent — vector DB query for best-fit inventory | P0 |
| 3.4 | NBA Engine — evaluates Customer State on every event, selects next action dynamically | P0 |
| 3.5 | Calling-hour hard rule (9 AM–9 PM IST) enforced on every outbound voice action | P0 |
| 3.6 | Site Visit Agent — slot negotiation via Calendar MCP | P1 |
| 3.7 | Follow-Up & Re-engagement Agent — personalized DLT-compliant WhatsApp/email drafting | P1 |
| 3.8 | Quotation Agent — pricing sheet + discount-approval request generation | P2 |
| 3.9 | Payment Support Agent — payment query triage and reminder scheduling | P2 |

### 2.4 Module 4 — Property Inventory & Matching Engine

| # | Feature | Priority |
|---|---|---|
| 4.1 | Property inventory CRUD (project/tower/floor/unit, price, availability, amenities) | P0 |
| 4.2 | Semantic embeddings of buyer preferences and inventory in vector DB | P0 |
| 4.3 | Real-time top-3 matched-unit retrieval during qualification call | P0 |
| 4.4 | Auto-update unit availability on booking | P1 |
| 4.5 | Price versioning with effective-date history | P1 |
| 4.6 | Auto-notify leads holding an old-price quotation on price revision | P1 |
| 4.7 | Proactive outreach to matching buyers when new listing is added | P2 |

### 2.5 Module 5 — Site Visit Management

| # | Feature | Priority |
|---|---|---|
| 5.1 | Auto-book site visit slot on agent calendar when buyer agrees | P0 |
| 5.2 | Calendar invite + WhatsApp confirmation (address, Maps link, agent contact) | P1 |
| 5.3 | Day-of reminder (2 hours before visit) | P1 |
| 5.4 | Post-visit AI feedback call with mandatory AI disclosure | P1 |
| 5.5 | No-show automatic re-scheduling outreach next day | P1 |
| 5.6 | Site office hours constraint enforced on scheduling | P1 |

### 2.6 Module 6 — Quotation Management

| # | Feature | Priority |
|---|---|---|
| 6.1 | Auto-generate standard (no-discount) quotation from CRM data and auto-send | P1 |
| 6.2 | Discount quotation routed to manager for approval before dispatch | P1 |
| 6.3 | Multiple versioned quotations tracked against Deal record | P2 |
| 6.4 | Approved quotation dispatch via email + WhatsApp PDF | P2 |

### 2.7 Module 7 — Booking & Payment Plan Management

| # | Feature | Priority |
|---|---|---|
| 7.1 | Automated payment reminder schedule (T-7, T-3, T-0, T+3 escalation, T+7 manager alert) | P1 |
| 7.2 | Booking Form auto-populated from CRM with missing-field flagging | P2 |
| 7.3 | Booking dispatch gated by Human-in-the-Loop confirmation | P2 |
| 7.4 | RERA legal deadline tracking (agreement, stamp duty, registration) with escalation | P2 |

### 2.8 Module 8 — Channel Partner (CP) Management

| # | Feature | Priority |
|---|---|---|
| 8.1 | CP Registration Portal (profile, RERA number, bank details, unique CP ID) | P1 |
| 8.2 | CP-referred lead submission and status tracking | P1 |
| 8.3 | CP fraud detection (timestamp cross-reference vs. existing lead) | P2 |
| 8.4 | Commission auto-calculation on booking, gated by manager approval | P2 |
| 8.5 | CP commission dashboard | P2 |

### 2.9 Module 9 — Document Intelligence

| # | Feature | Priority |
|---|---|---|
| 9.1 | OCR + LLM field extraction for KYC/booking documents with confidence scoring | P2 |
| 9.2 | Low-confidence extractions flagged for human review | P2 |
| 9.3 | KYC data encryption at rest (AES-256) per DPDP Act | P2 |
| 9.4 | Legal document dispatch gated by Human-in-the-Loop | P2 |

### 2.10 Module 10 — Customer Support Portal

| # | Feature | Priority |
|---|---|---|
| 10.1 | Structured post-booking query intake with AI auto-categorization | P2 |
| 10.2 | SLA tracking per query category with breach escalation | P2 |
| 10.3 | Proactive monthly construction progress updates to buyers | P2 |
| 10.4 | Complaint handling workflow with assignment to appropriate team member | P2 |
| 10.5 | Handover checklist tracking (documentation, keys, inspection) | P2 |
| 10.6 | Supported query types: construction progress, possession timelines, documentation status, payment receipts, complaints | P2 |

### 2.11 Module 11 — Governance & Compliance Engine

| # | Feature | Priority |
|---|---|---|
| 11.1 | AI disclosure hard rule injected at the start of every AI-initiated call/message | P0 |
| 11.2 | DNC registry check before any outbound call | P0 |
| 11.3 | TRAI calling-hour hard rule (9 AM–9 PM IST); outside-hours actions queued, never executed | P0 |
| 11.4 | Consent verification per channel before contact; withdrawal pauses in-progress sequences | P0 |
| 11.5 | Human opt-out — immediate, unrefusable warm transfer on request | P0 |
| 11.6 | Full audit trail logging for every governance decision (allow/block/escalate) | P0 |
| 11.7 | TRAI DLT template validation — unregistered WhatsApp/SMS templates blocked | P0 |
| 11.8 | Call recording, transcription, and automated disclosure/compliance transcript scan | P0 |
| 11.9 | RERA disclosure injection in buyer communications | P0 |
| 11.10 | Weekly 10% random call QA sample workflow for manager review | P1 |
| 11.11 | Budget-authority gate — discount beyond threshold requires manager approval | P1 |
| 11.12 | High-value deal gate (>₹1 Cr in negotiation) requires manager review | P1 |
| 11.13 | Legal document dispatch gate (Human-in-the-Loop) | P2 |
| 11.14 | Safe Mode — automatic halt of all autonomous outreach if Governance Layer is unavailable | P0 |
| 11.15 | DPDP data retention enforcement — personal data auto-anonymized after 3 years post-lead closure | P1 |
| 11.16 | DPDP right to erasure — buyer requests deletion; records anonymized within 30 days | P1 |
| 11.17 | DPDP breach notification — internal team alerted within 24 hours; impacted individuals within 72 hours | P1 |
| 11.18 | Role-based access control — agents see only assigned leads; CPs see only their referred leads | P0 |

### 2.12 Module 12 — Analytics & Intelligence Dashboard

| # | Feature | Priority |
|---|---|---|
| 12.1 | Real-time CRM/pipeline dashboard (leads, stage, deal value) | P0 |
| 12.2 | Outreach analytics — connect rate, AI disclosure compliance rate | P1 |
| 12.3 | Agent performance view (calls, visits, deals, conversion) | P1 |
| 12.4 | Campaign analytics (cost-per-lead, ROI ranking) | P1 |
| 12.5 | Call QA dashboard (pass/fail rate, failure categories, incidents) | P1 |
| 12.6 | CP analytics (referrals, conversion, fraud flags) | P2 |
| 12.7 | Revenue forecast (bookings + payment collection projection) | P2 |

---

## 3. User Stories

Roles referenced: **System/Agent** (the NEXUS Agent Runtime and its specialized agents acting autonomously), **Developer Admin** (real estate developer / platform admin who configures and monitors NEXUS — includes Sales Manager oversight functions), **Customer** (the property buyer), plus **Sales Executive**, **Channel Partner**, and **Compliance Officer** where the Vision Document calls out a distinct need.

### Lead Intake & Campaign Attribution
- As a **System/Agent**, I want to auto-tag every inbound lead to its exact child campaign, so that attribution is never lost or guessed at.
- As a **Developer Admin**, I want a live campaign ROI dashboard, so that I can shift marketing spend toward the channels that actually convert.
- As a **System/Agent**, I want to detect a repeat contact from an existing customer and link it as a new Pre-Lead instead of creating a duplicate Lead, so that the customer's history stays unified.

### Qualification & Voice AI
- As a **Customer**, I want to be told upfront that I'm speaking with an AI assistant, so that I know what I'm interacting with and can ask for a human at any time.
- As a **System/Agent**, I want to place a qualification call within 60 seconds of a new lead arriving (within permissible hours), so that the lead doesn't decay before first contact.
- As a **System/Agent**, I want to extract budget, configuration, location, and timeline from the qualification conversation, so that the Customer State is populated without manual data entry.
- As a **Customer**, I want to say "connect me to a person" at any point in the call and be transferred immediately, so that I'm never stuck with the AI against my will.
- As a **Sales Executive**, I want every AI-qualified lead handed to me with a full call summary and extracted requirements, so that I can focus on closing instead of re-qualifying.

### Property Matching
- As a **System/Agent**, I want to retrieve the top-3 matching available units in real time during a qualification call, so that the buyer gets a relevant shortlist without waiting.
- As a **Customer**, I want the properties suggested to actually match my stated budget and configuration, so that I don't waste time on irrelevant options.
- As a **Developer Admin**, I want NEXUS to automatically flag matching buyers whenever a new unit is listed, so that fresh inventory reaches interested leads proactively.

### Site Visits
- As a **Customer**, I want my site visit booked automatically the moment I agree to one, so that I don't have to coordinate scheduling manually.
- As a **System/Agent**, I want to send a reminder 2 hours before a scheduled visit, so that no-show rates drop.
- As a **Sales Executive**, I want no-shows automatically re-engaged the next day, so that I don't have to manually chase missed visits.

### Quotation & Booking
- As a **Customer**, I want to receive a standard quotation automatically after expressing serious interest, so that I don't have to wait on a sales executive.
- As a **Sales Manager (Developer Admin)**, I want any quotation involving a discount routed to me for approval before it reaches the buyer, so that pricing stays controlled.
- As a **Developer Admin**, I want legal document dispatch to always require explicit human confirmation, so that no binding paperwork goes out without oversight.

### Channel Partner
- As a **Channel Partner**, I want a portal to register myself and submit referred leads, so that I don't have to rely on WhatsApp groups and spreadsheets.
- As a **Channel Partner**, I want visibility into the status of leads I referred and my commission earnings, so that I can trust the payout process.
- As a **Developer Admin**, I want CP-submitted leads cross-checked against existing lead timestamps, so that brokers can't claim commission on leads that were already organically acquired.

### Compliance & Governance
- As a **Compliance Officer**, I want every outbound call or message blocked from proceeding if the number is on the DNC registry, so that the company never violates DNC regulations.
- As a **Compliance Officer**, I want a complete, immutable audit log of every governance decision (allowed, blocked, escalated), so that I can demonstrate regulatory compliance during an audit.
- As a **System/Agent**, I want to refuse to place any outbound call outside 9 AM–9 PM IST, queuing it instead, so that TRAI calling-hour rules are never broken.
- As a **Developer Admin**, I want the entire system to enter Safe Mode and halt all autonomous outreach if the Governance Layer goes down, so that no non-compliant action can slip through during an outage.
- As a **Compliance Officer**, I want 10% of weekly calls automatically flagged for QA review, so that AI behavior drift is caught early.

### Analytics
- As a **Developer Admin**, I want a real-time pipeline dashboard showing deals by stage and stalled opportunities, so that I can intervene before deals go cold.
- As a **Sales Manager (Developer Admin)**, I want to see AI disclosure compliance rate as a tracked metric, so that I have ongoing proof the system is behaving correctly, not just a one-time audit.

### Booking & Payment
- As a **System/Agent**, I want to auto-populate the booking form from CRM data and flag missing fields, so that the sales team doesn't waste time on manual data entry.
- As a **System/Agent**, I want to send automated payment reminders at T-7, T-3, T-0, and escalate overdue payments to the manager at T+7, so that payment collection stays on track without manual follow-up.
- As a **Developer Admin**, I want booking dispatch to always require explicit human confirmation, so that no binding financial commitment goes out without oversight.
- As a **Customer**, I want to receive timely reminders about upcoming payment milestones, so that I never miss a deadline unintentionally.

### Document Intelligence
- As a **Customer**, I want to upload my KYC documents once and have the system extract the required fields automatically, so that I don't have to fill forms repeatedly.
- As a **System/Agent**, I want to flag low-confidence document extractions for human review, so that data quality is maintained without slowing down high-confidence cases.
- As a **Compliance Officer**, I want all KYC data encrypted at rest per the DPDP Act, so that we meet data protection obligations structurally.

### Customer Support
- As a **Customer**, I want to submit post-booking queries through a structured portal and receive an automated acknowledgment with expected resolution time, so that I know my issue is being tracked.
- As a **Customer**, I want to receive proactive monthly construction progress updates, so that I don't have to call the developer's office for status.
- As a **Developer Admin**, I want support queries auto-categorized and assigned to the appropriate team member with SLA tracking, so that no query falls through the cracks.

---

## 4. Acceptance Criteria

### 4.1 Campaign & Lead Source Management

**Feature 1.1 — Campaign CRUD**
- Developer Admin can create a Parent Campaign and nest Child Campaigns under it; each Child Campaign has source type, start/end dates, budget, and target fields — all required, validated on save.
- Campaign hierarchy is retrievable via API and displayed correctly in the dashboard.

**Feature 1.2 — Auto-Tagging**
- Every Lead and Pre-Lead created in the system is automatically tagged to its originating Child Campaign at creation time — verified by checking 100% of test leads have a non-null `campaign_id` field.
- No Lead record exists in the database without campaign attribution — enforced at the data model level (required field).

**Feature 1.3 — Webhook Ingestion**
- Inbound webhooks from property portals (99acres, MagicBricks, Housing.com) are parsed, deduplicated, and converted into Lead/Pre-Lead records with correct campaign tagging within 5 seconds of receipt.
- Malformed webhook payloads are logged with the raw payload and rejection reason — never silently dropped.
- Duplicate detection: a repeat inquiry from the same phone number or email within the same campaign links as a new Pre-Lead to the existing Lead, not a new Lead.

### 4.2 Customer State & Lead Management

**Feature 2.1 — Unified Lead Record**
- Every Lead record contains: identity (name, phone, email), contact details, requirements (budget, configuration, location, timeline), and co-applicant fields.
- Required fields (name, phone) are enforced at the data model level; records missing required fields cannot be saved.

**Feature 2.2 — Pre-Lead Deduplication**
- When a new inquiry arrives from a phone number or email that matches an existing Lead, the system creates a Pre-Lead linked to that Lead — not a duplicate Lead.
- Deduplication is verified by test cases: submitting the same contact via two different campaigns produces one Lead with two Pre-Leads.

**Feature 2.3 — Dynamic Customer State**
- Customer State (stage, intent score, active objections, pending tasks) is updated automatically after every interaction event (call, message, site visit, form submission).
- State transitions are logged with timestamps and triggering events — queryable for audit.

**Feature 2.4 — Memory vs. Knowledge Separation**
- Interaction history (Memory) is stored in the primary database (MongoDB) per customer; inventory, pricing, and FAQ data (Knowledge) is stored separately and queryable via vector search (Qdrant).
- An agent can retrieve a customer's full interaction history without loading inventory data, and vice versa — verified by API tests.

### 4.3 Agent Runtime & Core Orchestration

**Feature 3.1 — Central Agent Runtime**
- Given a new business event (e.g., `LeadCreated`, `CallCompleted`), the Runtime parses Customer State and dispatches the correct specialized agent within a defined latency budget, logged with a timestamp.
- Every dispatch decision is traceable in Langfuse (or equivalent) with input state and selected agent recorded.
- Runtime failure (LLM API unavailable) results in graceful call termination and buyer notification of human callback — never a silent failure.

**Feature 3.4 / 3.5 — NBA Engine & Calling-Hour Enforcement**
- Given a completed call or event, the NBA Engine outputs exactly one next action per customer per evaluation cycle, selected from the defined action set (e.g., dispatch Site Visit Agent, dispatch Follow-up Agent, escalate to manager).
- No fixed "Day-1/Day-3/Day-7" logic is present anywhere in the NBA decision path — action selection is state-driven, verified by code review and test cases with varied Customer States producing different actions.
- 100% of outbound voice actions are timestamp-checked against 9:00 AM–9:00 PM IST before execution; any action generated outside this window is queued, never executed. Verified via automated test suite firing events at boundary and out-of-window timestamps.

### 4.4 Qualification & Property Matching

**Feature 3.2 — Qualification Agent**
- Every AI-initiated qualification call opens with the mandatory AI disclosure line before any other content is spoken — verified on 100% of test call transcripts.
- Budget, configuration, location, and possession timeline are extracted and written to the Lead record within 5 seconds of call completion, with ≥85% field-accuracy against human-reviewed ground truth on a 100-call test sample (per the Vision Document's own validation methodology).
- If the buyer requests a human at any point, the call is transferred within the same session — no call in the test set may end without honoring this request.

**Feature 4.1 — Property Inventory CRUD**
- Developer Admin can create, read, update, and delete property records with full hierarchy: project → tower → floor → unit, each with price, availability status, configuration, and amenities.
- Availability status changes (Available → Reserved → Booked) are reflected in the system within one database write cycle — no stale availability served to agents or dashboard.
- Deleting or deactivating a unit that is referenced by an active Lead's matched-units list triggers a re-match notification — never a dead reference.

**Feature 4.2 / 4.3 — Property Matching**
- For a given buyer profile, the system returns the top-3 matching available units, precision ≥90% top-3 against a 50-profile test set evaluated by a domain expert.
- Matched units returned during a live call within the round-trip latency budget (95th percentile <800ms per the Vision Document's target).
- Units with status "Booked," "Reserved," or "On Hold" are never returned as available matches — verified by test cases covering each status.

### 4.5 Site Visit Management

**Feature 5.1 — Auto-Book Site Visit**
- When the buyer agrees to a site visit during a qualification call, the system books the next available slot on the assigned sales agent's calendar within the same interaction — no manual scheduling step required.
- Booked visits are constrained to site office hours — no visit can be scheduled outside configured operating hours.
- Double-booking prevention: no two visits are scheduled in the same slot for the same sales agent — verified by concurrent-booking test cases.

### 4.6 Governance & Compliance Engine (highest-scrutiny module)

**Feature 11.1 — AI Disclosure Hard Rule**
- 100% of AI-initiated calls and messages in the test/audit sample include the disclosure statement verbatim (or within an approved template variant) before any substantive content. Any miss is logged as a governance incident — zero tolerance, measured via automated transcript scan.
- This rule cannot be disabled through any configuration flag, prompt override, or admin setting — verified by an explicit test attempting to bypass it.

**Feature 11.2 — DNC Check**
- Every outbound number is checked against the National DNC registry before dial; numbers on the registry are permanently blocked from AI-initiated calls, with zero DNC violations across all test calls (100% target per Vision Document §17).
- A DNC-blocked number produces a logged, auditable "blocked" governance decision — not a silent skip.

**Feature 11.3 — TRAI Calling-Hour Enforcement**
- Zero outside-hours calls across all test and production traffic — a hard, deterministic check with no LLM involvement in the decision path.
- Actions generated outside permissible hours are queued with a visible "queued — outside calling hours" state, not silently dropped or delayed indefinitely.

**Feature 11.4 / 11.5 — Consent & Human Opt-Out**
- Consent state is checked per channel (call/WhatsApp/email) before any contact on that channel; absence of consent triggers a consent-request flow instead of direct outreach.
- Consent withdrawal on any channel pauses all in-progress sequences on that channel within one processing cycle, verified by test.
- A buyer's request to speak to a human during a call results in transfer with no possible override, refusal path, or delay logic in the code — confirmed via code review and adversarial test scripts.

**Feature 11.6 — Audit Trail**
- Every governance decision (allow/block/escalate) is written to an immutable audit log with actor, action, rule triggered, timestamp, and outcome.
- Audit log entries are queryable by Lead ID, date range, and decision type for compliance reporting.

**Feature 11.7 — DLT Template Validation**
- Any WhatsApp/SMS send attempt using a template not present in the DLT-registered template list is blocked before dispatch, with a logged rejection reason.

**Feature 11.8 — Call Recording & Transcript Scan**
- 100% of AI-initiated calls are recorded and transcribed.
- Every transcript is automatically scanned for disclosure presence, with scan results feeding the governance audit log; scan coverage is 100% of calls, not a sample (the 10% QA sample in 11.10 is a *human* review layer on top of this automated 100% scan).

**Feature 11.9 — RERA Disclosure**
- Mandatory RERA project disclosures (RERA registration number, project details as per regulatory requirement) are injected into every buyer-facing communication — verified on 100% of test messages and call transcripts.
- RERA disclosure content is configurable per project but cannot be omitted — absence triggers a governance block, logged as an incident.

**Feature 11.14 — Safe Mode**
- If the Governance Layer becomes unavailable (health check failure), all autonomous outbound AI actions halt within one polling interval; no customer-facing AI action executes while the Governance Layer is down — verified by a chaos/failure-injection test that kills the Governance service and confirms zero outbound actions fire afterward.
- Human agents receive a dashboard alert listing affected leads with last-known context when Safe Mode activates.

**Feature 11.18 — Role-Based Access Control**
- Sales agents can view and act on only their assigned leads; CPs can view only their referred leads and commission data — verified by cross-user access test cases attempting to read unauthorized records.
- Admin users have full access; access control is enforced at the API layer, not just the UI — direct API calls with insufficient permissions return 403 Forbidden.

### 4.7 Dashboard

**Feature 12.1 — Real-Time CRM Dashboard**
- Lead stage, count, and deal value update on the dashboard within a defined refresh interval (e.g., ≤10 seconds) of the underlying CRM record changing.
- Dashboard record completeness reflects ≥95% field-completion rate across active Lead records (Vision Document §19 target), measurable via a completeness query against required fields.

---

## 5. MVP Scope Definition

The Vision Document defines two distinct phasing layers, and both matter to this PRD:

- **Engineering/Academic MVP** (Vision Document §13 and §20): the working prototype this project team delivers by the end of Q3, covering the complete lead-to-site-visit pipeline. **This is the MVP this PRD scopes for build.**
- **Business Adoption Phasing** (§13 of the Vision Document): a three-phase trust-building rollout (Assisted Intelligence → Supervised Autonomy → Full Autonomy) describing how a *real developer client* would progressively grant the deployed system more autonomy after go-live. This governs configuration/rollout behavior, not what gets engineered first — it is captured here for context and should inform which P0 features ship with an "autonomy toggle."

### 5.1 What Ships in Phase 1 (MVP — by end of Q3)

| Area | Ships in MVP |
|---|---|
| Lead intake | Campaign/lead tagging, webhook ingestion, deduplication (Module 1 P0, Module 2 P0) |
| Customer record | Unified Lead record, dynamic Customer State, Memory/Knowledge separation (Module 2 P0) |
| Agent Runtime | LangGraph-based event-driven runtime, Qualification Agent, Property Matching Agent, NBA engine (Module 3 P0) |
| Voice AI | AI-disclosed, TRAI-compliant voice qualification calls (Modules 3, 10 §Voice AI) |
| Property matching | Vector semantic search, top-3 real-time retrieval (Module 4 P0) |
| Site visits | Auto-booking on agent calendar (Module 5 P0; confirmations/reminders as P1 stretch) |
| Compliance | Full Governance Engine hard rules: AI disclosure, DNC, TRAI hours, RERA disclosure, consent, human opt-out, audit log, Safe Mode, DLT validation, role-based access control (Module 11 — all P0 items) |
| Outreach | DLT-compliant automated follow-up sequences (Module 3 P1, delivered as part of NBA) |
| CP | Basic CP registration and lead submission portal (Module 8 P1) |
| Dashboard | Real-time CRM/pipeline dashboard (Module 12 P0) |

### 5.2 What Is Deferred Beyond MVP

| Area | Deferred To |
|---|---|
| Quotation generation & approval workflow | Business Phase 2 (Supervised Autonomy) / P1–P2 build |
| Booking form, payment plans, payment reminders | Business Phase 2–3 / P1–P2 build |
| Document Intelligence (OCR/KYC extraction) | P2 build, post-MVP |
| Customer Support Portal (post-booking) | P2 build, post-MVP |
| CP fraud detection & commission automation | P2 build, post-MVP |
| Full analytics suite (campaign ROI, CP analytics, revenue forecast) | P1–P2 build, post-MVP |
| Discount/high-value-deal approval workflows | Tied to Quotation module — deferred with it |

### 5.3 Autonomy Configuration Note

Because the Governance Engine is fully built in MVP (it is the project's core research contribution), the *degree of autonomy* granted to the Qualification and Site Visit Agents in a live deployment should be configurable per the Business Adoption Phasing in Vision Document §13 — e.g., a developer client can run MVP in "Assisted" mode (AI drafts, human dials) before graduating to "Supervised" or "Full Autonomy" mode, without re-engineering the Governance Layer.

---

## 6. Out of Scope

Directly carried from the Vision Document's Scope Boundaries (§18), plus module-level exclusions implied by the MVP definition above:

| Out of Scope | Reason |
|---|---|
| In-person site visits conducted by AI | NEXUS schedules visits only; the physical visit remains human-led |
| Legal document signing | Requires explicit human action; NEXUS only routes documents for approval |
| Financial transactions (actual payment processing) | Payment gateway integration is read-only; payments are processed externally |
| Commercial real estate (CRE) | Initial scope is residential real estate only; CRE is a future phase |
| DigiLocker / Aadhaar API for KYC | Planned as future scope, not this project |
| Multi-language voice beyond Hindi/English | Phase 1 supports Hindi and English (code-mixed); Marathi and other languages route to a human agent transfer |
| Real-time construction CCTV feeds | Progress updates rely on manually entered milestones, not live feeds |
| Automated legal document dispatch | Always Human-in-the-Loop, in every phase, no exceptions |
| Discount/price negotiation without human approval | Always requires manager sign-off, in every phase |
| Deals >₹1 Crore proceeding without manager review | Always requires human review, in every phase |
| Full Document Intelligence, Customer Support Portal, and CP fraud/commission automation | Deferred past MVP per §5.2 above — not part of this build cycle |
| Native Mobile Apps (iOS/Android) | UI will be responsive web-based and utilize WhatsApp for mobile delivery. Native app development is excluded. |
| Legacy Data Migration | The MVP assumes a fresh deployment. Importing and cleaning historical data from Excel/legacy CRMs is excluded. |
| Telephony/VoIP Infrastructure Provisioning | NEXUS will integrate with standard cloud telephony APIs (e.g., Twilio/Exotel). Setting up physical PBX or SIP trunks is excluded. |

---

## 7. Feature Dependency Map

A high-level build-order dependency view, since several P0 features cannot be tested or demoed without their prerequisites in place:

```
Module 2 (Lead/Customer State model)
   └──► Module 1 (Campaign tagging writes into Lead/Pre-Lead)
   └──► Module 11 (Governance needs Consent/Contact fields on Lead)
           └──► Module 3 (Agent Runtime — every agent action is gated by Governance)
                   └──► Module 3.2 Qualification Agent (needs Runtime + Governance live)
                           └──► Module 4 (Property Matching — invoked mid-qualification-call)
                                   └──► Module 5 (Site Visit booking — triggered by NBA post-call)
                                           └──► Module 6/7 (Quotation/Booking — deferred, depends on above)
Module 12 (Dashboard) ◄── reads from Module 2 (Customer State) + Module 11 (audit/compliance metrics)
Module 8 (CP Portal) ── depends on Module 1 (campaign/lead attribution) for fraud-check logic
```

**Build-order implication:** Module 2 (data model) and Module 11 (Governance hard rules) must be functional *before* Module 3's Qualification Agent can be safely tested end-to-end, since every agent action routes through Governance by design.

---

## 8. Appendix

### 8.1 Role Glossary

| Role | Definition |
|---|---|
| **System/Agent** | The NEXUS Agent Runtime and its specialized agents (Qualification, Property Matching, Site Visit, Follow-up, Quotation, Payment Support), acting autonomously within Governance constraints |
| **Developer Admin** | The real estate developer/platform administrator persona, including Sales Manager oversight functions — configures NEXUS, approves escalations, monitors dashboards |
| **Customer** | The property buyer interacting with NEXUS via call, WhatsApp, or web form |
| **Sales Executive** | Human agent who receives AI-qualified leads and closes deals |
| **Channel Partner (CP)** | Broker who refers buyers to the developer via the CP portal |
| **Compliance Officer** | Owns regulatory adherence; consumes the audit log and QA reports |

### 8.2 References

- NEXUS Vision Document v2.0 (Rev 2) — NEXUS-VIS-002 (source document for this PRD)
- NEXUS Project Rulebook v1.0 — defines PRD deliverable requirements (D-01) and document dependency order

### 8.3 Traceability Note

Every priority and acceptance criterion in this PRD is derived directly from the Vision Document's stated modules (§8), governance rules (§8.11, §14), phased rollout (§13), and validation targets (§17, §19). Where the Vision Document presented two framings of "Phase 1" (business trust rollout vs. academic build scope), this PRD explicitly resolves the ambiguity in §5 — engineering builds against the academic MVP (Vision Document §13 and §20), while the business rollout phasing (§13) is treated as a post-deployment configuration concern.

---

*NEXUS Product Requirements Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2026–27*
