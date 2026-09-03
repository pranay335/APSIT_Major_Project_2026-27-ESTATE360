# NEXUS — Software Requirements Specification (SRS)

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-02
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), PRD V1.0
**Project:** NEXUS — Autonomous AI-Powered Real Estate CRM
**Group No.** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Academic Year:** 2025–2026
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Overall Description](#2-overall-description)
3. [Functional Requirements](#3-functional-requirements)
4. [Non-Functional Requirements](#4-non-functional-requirements)
5. [Constraints](#5-constraints)
6. [Assumptions and Dependencies](#6-assumptions-and-dependencies)
7. [Traceability Matrix (PRD → SRS)](#7-traceability-matrix-prd--srs)

---

## 1. Introduction

### 1.1 Purpose

This SRS translates the PRD's user-facing feature list into numbered, testable engineering statements. Every functional requirement (FR) is written so that a test case can be derived directly from it. This document is the contract the Testing Strategy Document (D-11) is written against.

### 1.2 Scope

Covers the MVP and P1 feature set defined in PRD V1.0 Section 4 — the governed, event-driven lead-to-site-visit pipeline, plus reduced-depth Quotation, CP portal, and payment reminder capabilities. P2 features are noted but not specified to full FR depth in this version; they will be added in a future SRS revision if promoted to P0/P1.

### 1.3 Definitions, Acronyms, Abbreviations

| Term | Meaning |
|---|---|
| Lead | Unique customer master record |
| Pre-Lead | Record of a single contact touchpoint, linked to a Lead |
| Deal | Active sales opportunity, created when a Lead reaches "Qualified" |
| Customer State | The dynamic, current snapshot of a Lead's stage, intent, objections, and preferences |
| NBA | Next Best Action — the runtime's decision of what to do next for a given Customer State |
| DNC | Do Not Call (regulatory registry) |
| TRAI | Telecom Regulatory Authority of India |
| DLT | Distributed Ledger Technology platform used by TRAI to register commercial message templates |
| RERA | Real Estate (Regulation and Development) Act |
| DPDP | Digital Personal Data Protection Act, 2023 |
| CP | Channel Partner (broker) |
| HITL | Human-in-the-Loop |
| MCP | Model Context Protocol |

### 1.4 References

- Vision Document V2.0 (Rev 2) — `Vision_Document_V2.md`
- Product Requirements Document V1.0 — `PRD_V1.md`
- Project Rulebook V1.0 — `Project_Rulebook.md`

---

## 2. Overall Description

### 2.1 Product Perspective

NEXUS is a new, standalone system (not an extension of an existing CRM). It is composed of a backend API, an event-driven agent runtime, a voice pipeline, a vector knowledge store, a document store (MongoDB), and a React-based frontend dashboard, as described in Vision Document V2 Section 11.

### 2.2 Product Functions (Summary)

Lead ingestion and de-duplication; governed autonomous voice qualification; semantic property matching; automated site visit scheduling; Next-Best-Action-driven follow-up; quotation generation; CP referral tracking; real-time analytics dashboard; and a governance/compliance engine mediating every customer-facing action.

### 2.3 User Classes

Buyer, Sales Agent, Sales Manager, Channel Partner, Compliance Officer, System Administrator (implicit — manages users, roles, campaigns, inventory).

### 2.4 Operating Environment

Cloud-hosted (containerized via Docker Compose per VD §12), accessed via web browser for all human users. Voice interactions occur over standard PSTN/SIP telephony, not requiring any app installation by the buyer.

### 2.5 Design and Implementation Constraints

Technology stack is locked as specified in Vision Document V2 Section 12 (subject to final confirmation in the HLD, D-04): FastAPI, LangGraph, MongoDB Atlas, Qdrant, Redis, Pipecat, Deepgram, ElevenLabs, Claude Sonnet/GPT-4o, MCP tool registry.

---

## 3. Functional Requirements

Requirements are grouped by module and numbered `FR-<module>-<seq>`. Each includes a priority (inherited from the PRD feature it implements) and, where applicable, the source feature ID.

### 3.1 Campaign & Lead Source Management

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-CAM-001 | The system shall allow creation of a Parent Campaign with name, source type, start date, end date, budget, and expected leads target. | P0 | F-1.1 |
| FR-CAM-002 | The system shall allow creation of a Child Campaign nested under exactly one Parent Campaign. | P0 | F-1.1 |
| FR-CAM-003 | The system shall require every Lead and Pre-Lead record to reference exactly one Child Campaign ID at creation time; creation shall fail validation if this reference is absent. | P0 | F-1.2 |
| FR-CAM-004 | The system shall accept inbound webhook payloads from property portals and map the payload's source field to the corresponding Child Campaign using a configurable mapping table. | P1 | F-1.3 |
| FR-CAM-005 | The system shall parse UTM parameters (`utm_source`, `utm_medium`, `utm_campaign`) from web form submissions and resolve them to a Child Campaign. | P1 | F-1.4 |
| FR-CAM-006 | The system shall compute, per Child Campaign: total leads generated, qualification rate, site visits booked, bookings, and cost-per-lead, refreshed at least every 15 minutes. | P1 | F-1.5 |

### 3.2 Customer State & Lead Management

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-LEAD-001 | The system shall create exactly one Lead record per unique customer, keyed by a de-duplication check on normalized phone number and, secondarily, email. | P0 | F-2.1, F-2.3 |
| FR-LEAD-002 | When an inbound contact matches an existing Lead (fuzzy match on name + phone, similarity threshold ≥ 0.85), the system shall create a new Pre-Lead linked to the existing Lead rather than a new Lead. | P0 | F-2.3 |
| FR-LEAD-003 | The system shall create one Pre-Lead record per distinct contact event, storing source channel, Child Campaign reference, timestamp, and raw inquiry content. | P0 | F-2.2 |
| FR-LEAD-004 | The system shall extract budget range, configuration preference, preferred location, and possession timeline from free-text inquiry content using an LLM extraction step, and store the extracted fields on the Lead record with a confidence score. | P0 | F-2.4 |
| FR-LEAD-005 | The system shall maintain a Customer State object on every Lead containing: current CRM stage, stated intent, historical objections, pending tasks, and communication channel preference. | P0 | F-2.1, F-2.7 |
| FR-LEAD-006 | The system shall recompute the Lead Score (0–100) after every logged interaction. | P1 | F-2.5 |
| FR-LEAD-007 | The system shall recompute Win Probability (0–100%) after every stage transition or site visit outcome. | P1 | F-2.6 |
| FR-LEAD-008 | The system shall store Memory (interaction history specific to a Lead) and Knowledge (shared reference data — inventory, pricing, FAQs) in logically separate stores, such that deleting a Lead's Memory does not affect Knowledge data. | P0 | F-2.7 |

### 3.3 Agent Runtime & Next Best Action

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-AGT-001 | The system shall emit a structured event (e.g., `LeadCreated`, `CallCompleted`, `SiteVisitNoShow`, `PaymentDue`) for every state-changing action in the system. | P0 | F-3.1 |
| FR-AGT-002 | The Agent Runtime shall subscribe to the event bus and, upon receiving an event, load the associated Customer State before selecting an action. | P0 | F-3.1 |
| FR-AGT-003 | The Agent Runtime shall dispatch exactly one specialized agent (Qualification, Property Matching, Site Visit, Follow-Up, Quotation, or Payment Support) per NBA decision cycle, selected based on Customer State and event type. | P0 | F-3.2–F-3.7, F-3.8 |
| FR-AGT-004 | The NBA engine shall not use a fixed day-offset schedule (e.g., "Day 3", "Day 7") as its sole decision input; the next action shall be a function of current Customer State. | P0 | F-3.8 |
| FR-AGT-005 | The system shall flag a Deal as "stalled" if no Customer State update has occurred for more than 7 consecutive days, and shall dispatch a re-engagement action automatically. | P1 | F-3.9 |
| FR-AGT-006 | If a Deal remains stalled after one automated re-engagement attempt, the system shall alert the assigned Sales Manager. | P1 | F-3.9 |
| FR-AGT-007 | The Agent Runtime shall reject (not queue, not delay-and-retry silently) any proposed outbound voice action with a target execution time outside 09:00–21:00 IST, and shall instead enqueue it for the next permissible window. | P0 | F-3.10 |

### 3.4 Property Inventory & Matching

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-INV-001 | The system shall support CRUD operations on property units with fields: project, tower, floor, unit number, carpet area, facing, configuration, base price, availability status, possession date, amenities. | P0 | F-4.1 |
| FR-INV-002 | The system shall restrict availability status to one of: Available, Booked, Reserved, On Hold, and shall reject any other value. | P0 | F-4.2 |
| FR-INV-003 | The system shall set a unit's availability status to Booked automatically when its associated Deal reaches the "Booked" stage. | P0 | F-4.2 |
| FR-INV-004 | The system shall version price changes on a unit, retaining all prior prices with their effective date ranges. | P1 | F-4.3 |
| FR-INV-005 | The system shall generate a vector embedding for every property unit's structured attributes and for every Lead's stated preferences, and store both in the vector database. | P0 | F-4.5 |
| FR-INV-006 | Given a Lead's preference embedding, the system shall return the top 3 matching units with status = Available, ranked by similarity score, within 2 seconds. | P0 | F-4.6 |
| FR-INV-007 | When a new unit is added to inventory, the system shall identify all Leads whose preference embedding matches within a configurable similarity threshold and shall queue a proactive outreach action for each. | P1 | F-4.7 |

### 3.5 Site Visit Management

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-VIS-001 | When a buyer agrees to a site visit during a qualification call, the system shall create a Site Visit record and book an available slot on the assigned agent's calendar via the Calendar MCP tool within the same call session. | P0 | F-5.1 |
| FR-VIS-002 | Upon booking, the system shall send a calendar invite and a WhatsApp confirmation containing property address, map link, and agent contact within 5 minutes. | P0 | F-5.2 |
| FR-VIS-003 | The system shall send a reminder message 2 hours before the scheduled visit time. | P1 | F-5.3 |
| FR-VIS-004 | The system shall place a feedback call (with AI disclosure) within 24 hours after a visit is marked attended. | P1 | F-5.4 |
| FR-VIS-005 | If a Site Visit is marked "not attended" by end of the scheduled day, the system shall trigger a re-scheduling outreach action the following day. | P1 | F-5.5 |
| FR-VIS-006 | The system shall permit multiple Site Visit records per Lead, each independently tracked. | P0 | F-5.6 |
| FR-VIS-007 | The system shall not offer a calendar slot outside the configured site office operating hours. | P1 | F-5.7 |

### 3.6 Quotation Management

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-QUO-001 | The system shall auto-generate a quotation from CRM data (buyer, unit, configuration, floor, facing) including base price, GST, registration charges, and payment plan options. | P1 | F-6.1 |
| FR-QUO-002 | The system shall version every quotation against its parent Deal record, preserving all prior versions. | P1 | F-6.2 |
| FR-QUO-003 | A quotation containing any discount shall be routed to a manager approval queue and shall not be dispatched to the buyer until approved. | P1 | F-6.3 |
| FR-QUO-004 | A quotation with zero discount shall be dispatched automatically without requiring manager approval. | P1 | F-6.1 |

### 3.7 Booking & Payment Reminders

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-PAY-001 | Upon selection of a payment plan, the system shall generate a full installment schedule with due dates, amounts, and trigger events. | P2 | F-7.2 |
| FR-PAY-002 | The system shall send a WhatsApp reminder 7 days before each installment due date, using a DLT-registered template. | P1 | F-7.3 |
| FR-PAY-003 | The system shall send an email reminder 3 days before each installment due date. | P1 | F-7.3 |
| FR-PAY-004 | The system shall send a WhatsApp + SMS reminder on the due date. | P1 | F-7.3 |
| FR-PAY-005 | The system shall trigger a Voice AI escalation call (with AI disclosure) 3 days after a missed due date. | P1 | F-7.3 |
| FR-PAY-006 | The system shall alert the assigned Sales Manager and generate a formal overdue notice 7 days after a missed due date. | P1 | F-7.3 |
| FR-PAY-007 | Booking Form dispatch shall require explicit human confirmation and shall not be sent to the buyer autonomously. | P2 | F-7.4 |

### 3.8 Channel Partner Management

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-CP-001 | The system shall allow a broker to self-register with name, company, RERA registration number, contact details, bank details, and PAN, and shall assign a unique CP ID on approval. | P1 | F-8.1 |
| FR-CP-002 | The system shall tag any Lead submitted through the CP portal with the submitting CP's ID, preserved through the full Lead lifecycle. | P1 | F-8.2 |
| FR-CP-003 | If a submitted CP referral's phone number matches an existing Lead created before the CP submission timestamp, the system shall flag the referral for manager review rather than auto-crediting the CP. | P2 | F-8.3 |
| FR-CP-004 | The system shall auto-calculate commission when a CP-tagged Deal reaches "Booked" stage, based on the CP's configured commission rate. | P2 | F-8.4 |
| FR-CP-005 | Commission release shall require explicit manager approval before being marked disbursed. | P2 | F-8.4 |
| FR-CP-006 | The CP portal shall display, for the authenticated CP only, their referred leads' current stage, scheduled visits, and commission status. | P1 | F-8.5 |

### 3.9 Governance & Compliance Engine

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-GOV-001 | Before placing any outbound call, the system shall verify the target phone number against the DNC registry and shall block the call if listed, with no override path. | P0 | F-11.1 |
| FR-GOV-002 | The system shall reject any outbound voice action scheduled outside 09:00–21:00 IST with no configuration override capable of disabling this check. | P0 | F-11.2 |
| FR-GOV-003 | Every AI-initiated outbound call shall open with the disclosure statement defined in Vision Document V2 Section 14.5 before any other content is spoken. | P0 | F-11.3 |
| FR-GOV-004 | Every buyer-facing communication (call or message) shall include the RERA-mandated disclosure content applicable to the referenced project. | P0 | F-11.4 |
| FR-GOV-005 | The system shall verify per-channel consent (call, WhatsApp, email tracked separately) before initiating contact on that channel; absent consent shall block the action and trigger a consent-request message on a permitted channel instead. | P0 | F-11.5 |
| FR-GOV-006 | If a buyer requests to speak with a human at any point in a call, the system shall initiate a warm transfer immediately; this request shall not be deferrable, delayable, or ignorable by any agent logic. | P0 | F-11.6 |
| FR-GOV-007 | Any proposed discount exceeding the configured threshold shall be blocked pending manager approval. | P1 | F-11.7 |
| FR-GOV-008 | Any Deal exceeding ₹1 Crore entering Negotiation stage shall require manager review before any concession-related action is executed. | P1 | F-11.8 |
| FR-GOV-009 | Every proposed action evaluated by the Governance Engine shall generate an audit log entry recording: action type, proposer, rules checked, outcome (Allowed/Blocked/Escalated), and timestamp — regardless of the outcome. | P0 | F-11.9 |
| FR-GOV-010 | Audit log entries shall be immutable at the application layer (no update or delete operation exposed). | P0 | F-11.9 |
| FR-GOV-011 | The system shall randomly select 10% of the prior week's completed calls every week for QA review and shall run automated checks for disclosure presence, RERA disclosure presence, and pricing accuracy on each. | P1 | F-11.10 |
| FR-GOV-012 | The system shall block dispatch of any WhatsApp/SMS template not present in the DLT-registered template list. | P1 | F-11.11 |
| FR-GOV-013 | Consent withdrawal on a channel shall immediately pause all in-progress and queued sequences on that channel for the affected Lead. | P0 | F-11.5 |

### 3.10 Analytics & Dashboard

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-DASH-001 | The dashboard shall display deals grouped by stage with count and aggregate value, updated in real time via a live connection (no manual refresh required). | P0 | F-12.1 |
| FR-DASH-002 | The dashboard shall display the live status of any in-progress AI call (ringing, connected, in qualification, wrapping up) within 2 seconds of the underlying state change. | P0 | F-12.2 |
| FR-DASH-003 | The dashboard shall display, per campaign, leads generated, cost-per-lead, and conversion rate. | P1 | F-12.3 |
| FR-DASH-004 | The dashboard shall display AI disclosure compliance rate computed from the audit log, target 100%. | P1 | F-12.4 |
| FR-DASH-005 | The Call QA dashboard shall display weekly pass/fail rate and the most common failure category. | P1 | F-12.6 |

### 3.11 Voice AI Agent Behavior

| ID | Requirement | Priority | Source |
|---|---|---|---|
| FR-VOICE-001 | The voice pipeline shall achieve a full round-trip (speech input to spoken response) latency under 800ms at the 95th percentile, measured across test calls. | P0 | VD §17 |
| FR-VOICE-002 | If the buyer's speech is not understood after 2 consecutive clarification attempts, the system shall offer a transfer to a human agent. | P0 | VD §10 |
| FR-VOICE-003 | If the LLM reasoning step times out or fails during an active call, the system shall gracefully conclude the call, inform the buyer of a human callback, and alert the assigned manager immediately. | P0 | VD §10, §16.1 |
| FR-VOICE-004 | If a call goes unanswered, the system shall send a WhatsApp message containing a brochure link and shall schedule a retry call for the next permissible time window. | P1 | VD §10 |
| FR-VOICE-005 | If the system detects the buyer's language as Marathi (or another unsupported language), it shall offer a warm transfer to a human agent rather than attempting qualification in that language. | P1 | VD §10, §18 |

---

## 4. Non-Functional Requirements

### 4.1 Performance

| ID | Requirement |
|---|---|
| NFR-PERF-001 | Voice round-trip latency shall not exceed 800ms at the 95th percentile (per FR-VOICE-001). |
| NFR-PERF-002 | Property match retrieval (FR-INV-006) shall complete within 2 seconds. |
| NFR-PERF-003 | Dashboard live updates shall propagate to connected clients within 2 seconds of the source event. |
| NFR-PERF-004 | The system shall support at least 50 concurrent voice qualification sessions in the prototype environment without latency degradation beyond NFR-PERF-001. |

### 4.2 Scalability

| ID | Requirement |
|---|---|
| NFR-SCALE-001 | The Agent Runtime and voice pipeline shall be horizontally scalable via containerized replicas behind a load balancer. |
| NFR-SCALE-002 | The event bus shall support at least 500 events/minute without message loss, matching the peak inquiry volume cited in the Vision Document (§2.4). |

### 4.3 Availability

| ID | Requirement |
|---|---|
| NFR-AVAIL-001 | Core CRM read/write functions (dashboard, lead view) shall target 99% uptime during the demo/evaluation period. |
| NFR-AVAIL-002 | On failure of the Governance Engine, all autonomous outreach shall halt (Safe Mode, per VD §16.2) rather than proceed ungoverned. |

### 4.4 Security

| ID | Requirement |
|---|---|
| NFR-SEC-001 | All PII shall be encrypted at rest using AES-256. |
| NFR-SEC-002 | All data in transit shall use TLS 1.2 or higher. |
| NFR-SEC-003 | Access control shall be role-based: agents see only assigned leads; CPs see only their referred leads. |
| NFR-SEC-004 | Call recordings shall be retained for 90 days and archived thereafter for compliance purposes. |

### 4.5 Usability

| ID | Requirement |
|---|---|
| NFR-USE-001 | The dashboard shall be usable on standard desktop browser viewports (1280px width and above) without horizontal scrolling of primary content. |
| NFR-USE-002 | Every governance-blocked action surfaced to a human user shall include a human-readable reason, not just a status code. |

### 4.6 Maintainability

| ID | Requirement |
|---|---|
| NFR-MAINT-001 | Governance rules shall be defined in a configuration/policy layer separable from agent reasoning code, so hard rules can be audited independent of LLM prompt changes. |
| NFR-MAINT-002 | Every external integration (telephony, WhatsApp, calendar, email) shall be accessed through the MCP tool registry, not called directly from agent code. |

### 4.7 Compliance

| ID | Requirement |
|---|---|
| NFR-COMP-001 | The system shall achieve 100% governance compliance on hard rules (zero DNC violations, zero outside-hours calls) across all test calls, per Vision Document V2 Section 17. |
| NFR-COMP-002 | AI disclosure compliance shall be 100%, verified by automated transcript scan on every call. |
| NFR-COMP-003 | Personal data shall be retained no longer than 3 years post-lead-closure, per DPDP Act requirements (VD §14.4). |
| NFR-COMP-004 | A data erasure request shall be fulfilled (records anonymized) within 30 days. |
| NFR-COMP-005 | A data breach shall be reported to the internal team within 24 hours and to impacted individuals within 72 hours. |

---

## 5. Constraints

| Category | Constraint |
|---|---|
| Regulatory | Must comply with RERA, TRAI (DNC, calling hours, DLT), and DPDP Act, 2023 at all times — these are treated as hard constraints, not configurable preferences. |
| Business | Academic-year timeline (10 months, per Project Rulebook) limits full-lifecycle scope; MVP is lead-to-site-visit only. |
| Technical | Must use the technology stack candidates listed in Vision Document V2 Section 12, to be finalized in the HLD (D-04). |
| Technical | Voice AI must support Hindi and English only in Phase 1; other Indian languages are out of scope. |
| Resource | Four-person student team; no dedicated QA, DevOps, or compliance staff — these responsibilities are distributed per Project Rulebook Section 2. |
| Data | No production DNC registry or TRAI DLT account is available to a student project; a mock/synthetic equivalent will be used for demonstration (see PRD Open Question Q-2). |

---

## 6. Assumptions and Dependencies

| # | Assumption / Dependency |
|---|---|
| A-1 | A telephony provider sandbox account (Twilio/Exotel/Plivo) will be available for development and demo calling. |
| A-2 | A WhatsApp Business API sandbox (Meta Cloud API) will be available, or a simulated channel will substitute for demo purposes. |
| A-3 | LLM API access (Claude Sonnet and/or GPT-4o) will remain available and within budget for the project duration. |
| A-4 | Seed/synthetic property inventory and lead data will be created for development and testing, since no live developer inventory feed exists for this academic project. |
| A-5 | The Governance Engine's hard rules are treated as non-negotiable throughout development — no team member introduces a bypass flag "for testing" that could ship to a demo build. |
| A-6 | Vision Document V2.0 (Rev 2) is the authoritative source of truth; where V1.0 and V2.0 conflict, V2.0 governs (per its own "Supersedes" declaration). |

---

## 7. Traceability Matrix (PRD → SRS)

| PRD Feature Range | SRS Section |
|---|---|
| F-1.x (Campaign Management) | §3.1 |
| F-2.x (Lead Management) | §3.2 |
| F-3.x (Agent Swarm & NBA) | §3.3 |
| F-4.x (Property Matching) | §3.4 |
| F-5.x (Site Visit) | §3.5 |
| F-6.x (Quotation) | §3.6 |
| F-7.x (Booking & Payment) | §3.7 |
| F-8.x (Channel Partner) | §3.8 |
| F-9.x (Document Intelligence) | Deferred — P2, not detailed to FR level in this version |
| F-10.x (Support Portal) | Deferred — P2, not detailed to FR level in this version |
| F-11.x (Governance) | §3.9 |
| F-12.x (Analytics) | §3.10 |
| VD §10 (Voice AI) | §3.11 |

Full FR coverage for F-9.x and F-10.x will be added in SRS v2.0 if/when Document Intelligence and Customer Support Portal are promoted from P2 in a future PRD revision.

---

*NEXUS SRS v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
