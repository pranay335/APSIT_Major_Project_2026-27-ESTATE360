# NEXUS — Product Requirements Document (PRD)

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-01
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2)
**Project:** NEXUS — Autonomous AI-Powered Real Estate CRM
**Group No.** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Academic Year:** 2025–2026
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

1. [Purpose of This Document](#1-purpose-of-this-document)
2. [Product Summary](#2-product-summary)
3. [Priority Definitions](#3-priority-definitions)
4. [MVP Scope Statement](#4-mvp-scope-statement)
5. [Feature List by Module](#5-feature-list-by-module)
6. [User Stories & Acceptance Criteria](#6-user-stories--acceptance-criteria)
7. [Feature Dependency Map](#7-feature-dependency-map)
8. [Out of Scope](#8-out-of-scope)
9. [Open Questions](#9-open-questions)

---

## 1. Purpose of This Document

The Vision Document (D-00, v2.0) defines **what problem NEXUS solves and what the product looks like**. It does not say which features are built first, which are essential versus optional, or what exact set of capabilities constitutes a working academic-year prototype.

This PRD closes that gap. It is the agreement the team works from when scoping a sprint, reviewing a pull request, or deciding whether a feature request belongs in this year's build. Every feature below traces back to a module defined in Vision Document V2 Section 8.

This document does not define engineering-level behavior (that is the SRS, D-02) or technical design (that is the HLD, D-04, and Agent Architecture, D-07).

---

## 2. Product Summary

NEXUS is an event-driven, multi-agent CRM platform for residential real estate developers. A central Agent Runtime reacts to business events (lead arrival, call completion, payment due) and dispatches specialized agents (Qualification, Property Matching, Site Visit, Follow-Up, Quotation, Payment Support) to execute the next best action — always subject to a Governance Layer that enforces DNC, TRAI calling hours, RERA disclosure, AI disclosure, and consent rules before any customer-facing action is taken.

The academic-year deliverable (per Vision Document V2 Section 20) is a working prototype covering the **complete lead-to-site-visit pipeline**, not the full lifecycle through registration and post-booking support. Modules beyond site visit (Quotation, Booking, CP Portal, Support Portal) are included in this PRD for completeness and are prioritized accordingly — several are explicitly P1/P2 for this academic cycle.

---

## 3. Priority Definitions

| Priority | Meaning | Rule of Thumb |
|---|---|---|
| **P0** | Must have for MVP | Without this, the demo does not work and the core research contribution cannot be evaluated |
| **P1** | Should have | Meaningfully strengthens the system and its evaluation, but the demo functions without it |
| **P2** | Nice to have | Included only if time permits after P0 and P1 are complete and stable |

---

## 4. MVP Scope Statement

The MVP is the **governed, event-driven lead-to-site-visit pipeline**, matching the academic deliverable stated in Vision Document V2 Section 20:

> "Voice AI qualification agent with AI disclosure and TRAI-compliant calling, property matching using vector semantic search, governed outreach (DNC, consent, calling-hour enforcement), real-time CRM dashboard, automated follow-up sequences (DLT-compliant), basic CP portal."

**In scope for MVP (P0):**
- Lead + Pre-Lead ingestion and de-duplication, tagged to campaign
- Governance Engine hard-rule enforcement (DNC, TRAI hours, AI disclosure, consent)
- Voice AI qualification call with mandatory AI disclosure
- Property Matching Agent (semantic search, top-3 shortlist)
- Site Visit Agent (calendar booking, confirmation, reminder)
- Next Best Action engine driving the qualification → site-visit flow
- Real-time CRM dashboard (pipeline view, lead detail, live call status)
- DLT-compliant WhatsApp/email follow-up sequence
- Governance audit log

**In scope, reduced depth (P1):**
- Quotation generation (standard, no-discount path only)
- Basic CP portal (registration + referral submission + status view)
- Payment reminder scheduling (no live payment gateway)
- Call QA sampling and transcript audit

**Deferred beyond this academic year (P2 or explicitly out of scope):**
- Full booking + KYC document intelligence pipeline
- Commission disbursement workflow
- Customer Support Portal (post-booking)
- Multi-language voice beyond Hindi/English
- Legal deadline tracking automation

This mirrors the Phased Rollout Plan in Vision Document V2 Section 13 (Phase 1–2 of that plan is this project's build target; Phase 3 "Full Autonomy" is future work).

---

## 5. Feature List by Module

Each feature is tagged with priority and mapped to its Vision Document V2 module (§8.x).

### 5.1 Module 1 — Campaign & Lead Source Management (VD §8.1)

| # | Feature | Priority |
|---|---|---|
| F-1.1 | Create/manage Parent and Child Campaigns | P0 |
| F-1.2 | Tag every Lead/Pre-Lead to a Child Campaign at creation | P0 |
| F-1.3 | Inbound webhook auto-tagging from property portals | P1 |
| F-1.4 | UTM parameter parsing on web forms | P1 |
| F-1.5 | Campaign performance dashboard (leads, qualification rate, CPL) | P1 |
| F-1.6 | AI-generated campaign ROI summary | P2 |

### 5.2 Module 2 — Customer State & Lead Management (VD §8.2)

| # | Feature | Priority |
|---|---|---|
| F-2.1 | Lead record with identity, requirements, and dynamic Customer State | P0 |
| F-2.2 | Pre-Lead record per contact touchpoint | P0 |
| F-2.3 | Fuzzy de-duplication (name + phone) on new contact | P0 |
| F-2.4 | AI extraction of budget/config/location/timeline from free text | P0 |
| F-2.5 | Real-time Lead Score (0–100) | P1 |
| F-2.6 | Win Probability score (AI-computed) | P1 |
| F-2.7 | Memory vs. Knowledge separation in data model | P0 |
| F-2.8 | Co-applicant record linkage | P2 |

### 5.3 Module 3 — Specialized Agent Swarm & Next Best Action (VD §8.3)

| # | Feature | Priority |
|---|---|---|
| F-3.1 | Central Agent Runtime (event listener + dispatcher) | P0 |
| F-3.2 | Qualification Agent | P0 |
| F-3.3 | Property Matching Agent | P0 |
| F-3.4 | Site Visit Agent | P0 |
| F-3.5 | Follow-Up & Re-engagement Agent | P0 |
| F-3.6 | Quotation Agent | P1 |
| F-3.7 | Payment Support Agent | P2 |
| F-3.8 | Next Best Action decision logic (replaces fixed drip sequence) | P0 |
| F-3.9 | Stall detection (inactive >7 days) and re-engagement trigger | P1 |
| F-3.10 | Hard rule: all outbound voice restricted to 9 AM–9 PM IST | P0 |

### 5.4 Module 4 — Property Inventory & Matching Engine (VD §8.4)

| # | Feature | Priority |
|---|---|---|
| F-4.1 | Property/unit inventory CRUD (project, tower, floor, unit) | P0 |
| F-4.2 | Availability status tracking (Available/Booked/Reserved/On Hold) | P0 |
| F-4.3 | Versioned pricing with effective dates | P1 |
| F-4.4 | Auto-notify leads on price revision (if quoted at old price) | P2 |
| F-4.5 | Vector embedding of buyer preferences and listings | P0 |
| F-4.6 | Top-3 semantic match retrieval during a live call | P0 |
| F-4.7 | Proactive match alert when new listing matches existing buyers | P1 |

### 5.5 Module 5 — Site Visit Management (VD §8.5)

| # | Feature | Priority |
|---|---|---|
| F-5.1 | Auto-book calendar slot on agent calendar | P0 |
| F-5.2 | Calendar invite + WhatsApp confirmation to buyer | P0 |
| F-5.3 | Day-of reminder (T-2 hours) | P1 |
| F-5.4 | Post-visit AI feedback call with AI disclosure | P1 |
| F-5.5 | No-show auto re-scheduling outreach (next day) | P1 |
| F-5.6 | Multiple Site Visit records per Lead | P0 |
| F-5.7 | Site office hours enforcement in scheduling | P1 |

### 5.6 Module 6 — Quotation Management (VD §8.6)

| # | Feature | Priority |
|---|---|---|
| F-6.1 | Auto-generate standard quotation (no discount) from CRM data | P1 |
| F-6.2 | Quotation versioning against Deal record | P1 |
| F-6.3 | Discount quotation routed to manager approval | P1 |
| F-6.4 | Send approved quotation via email + WhatsApp PDF | P2 |

### 5.7 Module 7 — Booking & Payment Plan Management (VD §8.7)

| # | Feature | Priority |
|---|---|---|
| F-7.1 | Booking Form auto-populated from CRM data | P2 |
| F-7.2 | Payment schedule generation from selected plan | P2 |
| F-7.3 | Automated payment reminders (T-7/T-3/T-0/T+3/T+7) | P1 |
| F-7.4 | Human-in-the-loop confirmation before booking dispatch | P2 |
| F-7.5 | RERA legal deadline tracking | P2 |

### 5.8 Module 8 — Channel Partner (CP) Management (VD §8.8)

| # | Feature | Priority |
|---|---|---|
| F-8.1 | CP self-registration portal | P1 |
| F-8.2 | CP-referred lead tagging and attribution | P1 |
| F-8.3 | CP fraud detection (timestamp cross-reference) | P2 |
| F-8.4 | Commission auto-calculation on Booked stage | P2 |
| F-8.5 | CP dashboard (referrals, visits, commission status) | P1 |

### 5.9 Module 9 — Document Intelligence (VD §8.9)

| # | Feature | Priority |
|---|---|---|
| F-9.1 | OCR + field extraction on enquiry forms | P2 |
| F-9.2 | OCR + field extraction on KYC documents | P2 |
| F-9.3 | Confidence scoring with human-review flag on low confidence | P2 |
| F-9.4 | Human-in-the-loop gate before legal document dispatch | P2 |

### 5.10 Module 10 — Customer Support Portal (VD §8.10)

| # | Feature | Priority |
|---|---|---|
| F-10.1 | Buyer support ticket submission (web/WhatsApp) | P2 |
| F-10.2 | AI auto-categorization of queries | P2 |
| F-10.3 | SLA tracking per category with escalation on breach | P2 |
| F-10.4 | Proactive monthly construction update push | P2 |

### 5.11 Module 11 — Governance & Compliance Engine (VD §8.11)

| # | Feature | Priority |
|---|---|---|
| F-11.1 | DNC registry check before any call | P0 |
| F-11.2 | TRAI calling-hour hard rule (9 AM–9 PM IST) | P0 |
| F-11.3 | Mandatory AI disclosure opening statement | P0 |
| F-11.4 | RERA disclosure inclusion check | P0 |
| F-11.5 | Consent verification (per-channel, granular) | P0 |
| F-11.6 | Human opt-out — immediate warm transfer on request | P0 |
| F-11.7 | Budget authority / discount threshold gate | P1 |
| F-11.8 | High-value deal gate (>₹1 Cr negotiation) | P1 |
| F-11.9 | Governance audit log (every decision recorded) | P0 |
| F-11.10 | Call QA — 10% weekly transcript sampling | P1 |
| F-11.11 | DLT template registration validation for WhatsApp/SMS | P1 |

### 5.12 Module 12 — Analytics & Intelligence Dashboard (VD §8.12)

| # | Feature | Priority |
|---|---|---|
| F-12.1 | Pipeline health view (deals by stage, forecast) | P0 |
| F-12.2 | Live call status widget | P0 |
| F-12.3 | Campaign & lead source analytics | P1 |
| F-12.4 | Outreach analytics (connect rate, disclosure compliance %) | P1 |
| F-12.5 | Agent performance view | P2 |
| F-12.6 | Call QA dashboard | P1 |
| F-12.7 | CP analytics | P2 |
| F-12.8 | Revenue forecast | P2 |

---

## 6. User Stories & Acceptance Criteria

Representative user stories for each P0 capability. The complete set (all personas, all flows) is defined in the Use Case & User Story Document (D-03).

### 6.1 Buyer

**US-01 — Instant qualification callback**
*As a buyer, I want to receive a qualification call within 60 seconds of submitting an inquiry, so that I don't lose interest waiting for a response.*
- **Acceptance Criteria:**
  - Given a new Lead is created during permissible calling hours, the Qualification Agent places an outbound call within 60 seconds of Lead creation.
  - If outside 9 AM–9 PM IST, the call is queued and placed at the next permissible time, and the buyer receives an immediate WhatsApp acknowledgment instead.

**US-02 — Know I'm talking to an AI**
*As a buyer, I want to be told upfront that I am speaking to an AI, so that I can decide whether to continue or ask for a human.*
- **Acceptance Criteria:**
  - Every AI-initiated call opens with the mandatory disclosure statement (VD §14.5) before any qualification question is asked.
  - Saying "connect me to a person" (or equivalent) at any point triggers an immediate warm transfer attempt.
  - 100% of call transcripts contain the disclosure statement (verified automatically).

**US-03 — Get matched to relevant properties**
*As a buyer, I want the agent to show me properties that fit my budget and preferences, so that I don't have to browse listings myself.*
- **Acceptance Criteria:**
  - During the qualification call, the top-3 matching **available** units are retrieved and presented with a tailored pitch.
  - Matches respect configuration, budget range, location, and possession timeline stated by the buyer.

**US-04 — Book a site visit without back-and-forth**
*As a buyer, I want to schedule a site visit during the call itself, so that I don't need a separate coordination step.*
- **Acceptance Criteria:**
  - If the buyer agrees to a visit, a calendar slot is booked on an available agent's calendar within the same interaction.
  - Buyer receives a calendar invite and WhatsApp confirmation with address, map link, and agent contact within 5 minutes of call end.

### 6.2 Sales Agent

**US-05 — Receive pre-qualified leads with context**
*As a sales agent, I want to see the full qualification summary and Customer State before I ever speak to the buyer, so that I don't repeat questions already asked.*
- **Acceptance Criteria:**
  - Every completed qualification call produces a structured summary (budget, config, timeline, objections, sentiment) visible on the lead detail view within 5 seconds of call completion.

**US-06 — See live pipeline status**
*As a sales agent, I want a real-time dashboard of my assigned leads by stage, so that I know what needs my attention today.*
- **Acceptance Criteria:**
  - Dashboard reflects stage changes within 2 seconds of the underlying event (via WebSocket/live update), no manual refresh required.

### 6.3 Sales Manager

**US-07 — Approve high-value negotiations**
*As a sales manager, I want to be notified when a deal above ₹1 Crore enters negotiation, so that I can review before any concession is offered.*
- **Acceptance Criteria:**
  - Any deal-value update crossing the ₹1 Cr threshold while in Negotiation stage creates a pending approval task on the manager dashboard.
  - No discount action is executed by any agent until the manager approves or rejects.

**US-08 — Review AI call quality**
*As a sales manager, I want to review a sample of AI-conducted calls weekly, so that I can catch disclosure or compliance failures early.*
- **Acceptance Criteria:**
  - 10% of the week's completed calls are randomly flagged for review every Monday.
  - Each flagged call shows automated checks (disclosure present, RERA disclosure present, pricing accuracy) alongside the transcript.

### 6.4 Channel Partner

**US-09 — Submit and track a referral**
*As a Channel Partner, I want to submit a customer referral and track its status, so that I don't have to follow up over WhatsApp.*
- **Acceptance Criteria:**
  - CP can submit a referral through the portal; a Lead is created tagged with the CP's ID.
  - CP portal reflects the current CRM stage of their referred lead within 1 minute of any stage change.

### 6.5 Compliance Officer

**US-10 — Audit every governance decision**
*As a compliance officer, I want a complete, immutable log of every action the AI proposed and whether it was allowed, blocked, or escalated, so that I can respond to a regulatory inquiry.*
- **Acceptance Criteria:**
  - Every proposed customer-facing action generates an audit log entry with action type, rule(s) checked, outcome, and timestamp — regardless of whether the action was ultimately taken.
  - Log entries are append-only (no update/delete path in the application layer).

---

## 7. Feature Dependency Map

```
Governance Engine hard rules (F-11.1, F-11.2, F-11.3, F-11.5)
        │  [must exist before any outbound action ships]
        ▼
Lead + Pre-Lead ingestion (F-2.1, F-2.2, F-2.3, F-2.4)
        │
        ▼
Agent Runtime + event bus (F-3.1)
        │
        ├──► Qualification Agent (F-3.2) ──► Property Matching Agent (F-3.3, F-4.5, F-4.6)
        │                                           │
        │                                           ▼
        ├──► Next Best Action engine (F-3.8) ◄── Call outcome / Customer State update
        │           │
        │           ├──► Site Visit Agent (F-3.4, F-5.1, F-5.2)
        │           ├──► Follow-Up Agent (F-3.5, F-1.2)
        │           └──► Quotation Agent (F-3.6, F-6.1) [P1]
        │
        ▼
Real-time Dashboard (F-12.1, F-12.2) — depends on all of the above emitting events
        │
        ▼
Campaign Analytics (F-1.5, F-12.3) [P1] — depends on volume of processed leads
        │
        ▼
CP Portal (F-8.1, F-8.2) [P1] — independent, can be built in parallel after Lead model exists
        │
        ▼
Booking / Payment / Document Intelligence / Support Portal [P2] — deferred, depends on
Quotation Agent and a completed Booking data model
```

**Build-order implication:** the Governance Engine's hard rules must be functional before any agent that places a call or sends a message is connected to real inventory or real contacts — even in development, to establish the habit and catch integration bugs early (this is a project value, not just a production requirement).

---

## 8. Out of Scope

Reiterating and extending Vision Document V2 Section 18 with feature-level specificity:

| Out of Scope | Reason |
|---|---|
| Live payment gateway integration | VD: payment integration is read-only; actual payments processed externally |
| Legal document e-signing | Requires explicit human action; NEXUS only routes for approval |
| Commercial real estate support | Residential only for this academic year |
| DigiLocker/Aadhaar API KYC verification | Future scope per VD §18 |
| Multi-language voice (Marathi, Tamil, Kannada, Telugu) | Phase 1 is Hindi/English only; Marathi routed to human |
| Real-time construction CCTV feeds | Manual milestone entry only |
| Full Customer Support Portal (post-booking) | Deferred — MVP target is lead-to-site-visit, not full lifecycle |
| Commission disbursement / payout automation | Tracking only; disbursement remains a manual/manager-approved step |
| Native mobile apps | Web-responsive dashboard only for this academic year |

---

## 9. Open Questions

These require a team decision (or guide input) before the dependent design document (noted) can be finalized.

| # | Question | Blocks |
|---|---|---|
| Q-1 | Which telephony provider (Twilio / Exotel / Plivo) will be evaluated and selected? | D-04 (HLD), D-12 (Integration Spec) |
| Q-2 | What is the actual DNC registry data source/API available for a student project (no production telecom license)? A synthetic/mock DNC list may be required for the prototype. | D-02 (SRS), D-11 (Testing Strategy) |
| Q-3 | Will WhatsApp Business API access be a real Meta Cloud API sandbox account or a simulated channel for demo purposes? | D-04, D-12 |
| Q-4 | What is the actual dataset/seed inventory size for property listings used in matching evaluation? | D-05 (Database Design), D-11 |
| Q-5 | Confirm final domain ownership assignment among the four team members (Section 2 of Rulebook is still TBD). | All downstream documents' ownership tables |

---

*NEXUS PRD v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
