# NEXUS — Use Case & User Story Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-03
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
2. [Actors](#2-actors)
3. [Use Case Diagram (Textual)](#3-use-case-diagram-textual)
4. [Detailed Use Cases](#4-detailed-use-cases)
5. [User Journey Maps](#5-user-journey-maps)

---

## 1. Purpose & Scope

The PRD (D-01) lists *what* features exist. This document shows *how those features behave in practice* — the exact step-by-step interaction, including what happens when something goes wrong (buyer doesn't answer, AI fails mid-call, external API is down). Every use case here corresponds to one or more P0/P1 features from the PRD and functional requirements from the SRS.

Use cases are scoped to the MVP (lead-to-site-visit pipeline, per PRD Section 4). Booking, payment, document intelligence, and support-portal flows are included at a lighter level of detail since they are P1/P2 for this academic year.

---

## 2. Actors

| Actor | Description |
|---|---|
| **Buyer** | A prospective customer inquiring about or purchasing a property |
| **Sales Agent** | Human agent who owns assigned leads, conducts site visits, closes deals |
| **Sales Manager** | Approves discounts, high-value deals, reviews call QA, handles escalations |
| **Channel Partner (CP)** | Independent broker referring buyers |
| **Compliance Officer** | Audits governance decisions and consent records |
| **AI Agent (Qualification/Site Visit/Follow-Up/etc.)** | The autonomous system actor initiating calls, messages, and CRM updates |
| **System Administrator** | Manages campaigns, inventory, users, and roles (implicit actor, not separately profiled in the Vision Document but required for the system to function) |

---

## 3. Use Case Diagram (Textual)

```
                    ┌─────────────┐
                    │    Buyer     │
                    └──────┬───────┘
        ┌───────────────────┼───────────────────┬─────────────────────┐
        ▼                   ▼                   ▼                     ▼
  UC-01 Submit        UC-02 Receive       UC-04 Attend         UC-11 Request
  Inquiry             AI Qualification    Site Visit           Human Agent
                       Call                                     (any time)
                          │
                          ▼
                    UC-03 Get Matched
                    Properties

                    ┌─────────────┐
                    │ Sales Agent  │
                    └──────┬───────┘
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
  UC-05 View Lead     UC-06 Conduct        UC-07 Log Site
  Dashboard            Site Visit           Visit Feedback

                    ┌─────────────┐
                    │Sales Manager │
                    └──────┬───────┘
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
  UC-08 Approve       UC-09 Review Call    UC-10 Review
  Discount/High-       QA Sample            Stalled Deal
  Value Deal

                    ┌─────────────┐
                    │Channel Partner│
                    └──────┬───────┘
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
  UC-12 Register      UC-13 Submit         UC-14 Track
  as CP                Referral             Referral Status

                    ┌──────────────────┐
                    │ Compliance Officer│
                    └──────────┬─────────┘
                               ▼
                    UC-15 Audit Governance Log

                    ┌─────────────┐
                    │  AI Agent    │
                    └──────┬───────┘
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
  UC-16 Detect        UC-17 Re-engage      UC-18 Send Payment
  Stalled Deal         Stalled Lead         Reminder
```

---

## 4. Detailed Use Cases

Each use case follows: Preconditions → Main Flow → Alternate Flows → Exception Flows → Postconditions. Referenced FR/US IDs link back to the SRS and PRD.

---

### UC-01: Submit Inquiry (Buyer → System)

**Related:** FR-CAM-003, FR-LEAD-001–004, US-01

**Preconditions:** None — this is the entry point for a new or returning customer.

**Main Flow:**
1. Buyer submits an inquiry via property portal, web form, WhatsApp, or inbound call.
2. System normalizes the inquiry into a unified Lead object.
3. System performs de-duplication (fuzzy match on phone/email).
4. If no match: system creates a new Lead + Pre-Lead, tagged to the resolved Child Campaign.
5. System extracts budget, configuration, location, and timeline from free-text content via LLM.
6. System emits `LeadCreated`.

**Alternate Flows:**
- **A1 — Returning customer, new channel:** De-dup match found → system creates a new Pre-Lead linked to the existing Lead; no new Lead record created; Lead's Customer State is updated with the new touchpoint.
- **A2 — Low-confidence extraction:** If LLM extraction confidence is below threshold, fields are stored with a "needs confirmation" flag rather than treated as verified.

**Exception Flows:**
- **E1 — Campaign mapping fails (no matching Child Campaign for the inbound source):** Lead is still created, tagged to a default "Unattributed" campaign, and flagged for manual campaign assignment.
- **E2 — Duplicate submission within a short window (e.g., double form submit):** System deduplicates at the Pre-Lead level too — a second identical Pre-Lead within a short deduplication window is discarded, not stored.

**Postconditions:** A Lead (new or existing) has a fresh Pre-Lead; `LeadCreated` (or equivalent update event) has been emitted; the Agent Runtime is now eligible to act.

---

### UC-02: Receive AI Qualification Call (Buyer ↔ AI Agent)

**Related:** FR-AGT-002/003/007, FR-GOV-001–006, FR-VOICE-001–003, US-01, US-02

**Preconditions:** `LeadCreated` event exists; current time is within 09:00–21:00 IST (FR-AGT-007), or the call has been queued from an earlier out-of-hours attempt.

**Main Flow:**
1. Agent Runtime loads Customer State, selects the Qualification Agent.
2. Governance Service checks DNC status, calling-hour compliance, and consent status.
3. On "Allow," Tool Execution places the outbound call via the telephony MCP.
4. Voice Agent opens with the mandatory AI disclosure statement.
5. Voice Agent confirms the buyer's inquiry, then qualifies budget, configuration, location, timeline, financing status.
6. Voice Agent calls the Property Matching Agent mid-conversation for a top-3 shortlist (UC-03).
7. Voice Agent handles objections using RAG-retrieved scripts.
8. Voice Agent offers a site visit; if accepted, hands off to Site Visit booking (UC-04 precursor).
9. Call wraps up with a summary; `call.completed` is emitted with transcript and extracted fields.

**Alternate Flows:**
- **A1 — Buyer not ready to decide:** Voice Agent notes objection/hesitation, ends call politely; NBA engine schedules a Follow-Up Agent action instead of a site visit.
- **A2 — Buyer requests price concession:** Call is not derailed but the request is logged; buyer is told a manager will follow up; routed to manager dashboard (Governance escalation, not blocked entirely).

**Exception Flows:**
- **E1 — Governance blocks the call (DNC hit or missing consent):** Call is never placed; system instead triggers a consent-request message on a permitted channel (if consent is the blocker) or permanently suppresses outreach (if DNC).
- **E2 — Outside calling hours:** Call is queued for the next permissible window; buyer receives a WhatsApp acknowledgment in the interim.
- **E3 — No answer:** WhatsApp message with brochure link is sent; retry call is scheduled for the next permissible day.
- **E4 — Buyer says "connect me to a person" at any point:** Immediate warm transfer initiated; NBA/qualification flow is abandoned in favor of the transfer, regardless of qualification progress.
- **E5 — STT repeated misunderstanding (2+ consecutive failures):** Voice Agent offers human transfer.
- **E6 — LLM timeout/failure mid-call:** Call gracefully concluded; buyer informed of human callback; manager alerted immediately; `call.failed` emitted.
- **E7 — Buyer's language detected as unsupported (e.g., Marathi):** Voice Agent offers warm transfer to a human Marathi-speaking agent rather than continuing in a language it cannot serve.

**Postconditions:** Customer State updated with call outcome, transcript stored, NBA re-evaluated for next action; if call failed, human callback task created.

---

### UC-03: Get Matched to Properties (Buyer ↔ AI Agent, mid-call)

**Related:** FR-INV-005–006, US-03

**Preconditions:** Buyer has stated at least configuration and budget range during the current call (partial preferences acceptable — matching degrades gracefully with fewer signals).

**Main Flow:**
1. Voice Agent (via Agent Runtime) requests a match from the Property Matching Agent with the buyer's stated preferences.
2. Property Matching Agent queries Qdrant for the top-3 units with status = Available, ranked by embedding similarity.
3. Results returned within 2 seconds; Voice Agent presents each with a tailored one-line pitch.

**Alternate Flows:**
- **A1 — No units meet a hard filter (e.g., budget):** Voice Agent presents the closest available alternatives and is transparent that they exceed the stated budget, rather than silently substituting.

**Exception Flows:**
- **E1 — Knowledge Service timeout:** Voice Agent falls back to a generic scripted response ("let me have an agent follow up with specific options") rather than stalling the call.

**Postconditions:** Buyer has seen a shortlist (or a transparent no-match message); shortlist is logged against the Lead for the sales agent's future reference.

---

### UC-04: Attend Site Visit (Buyer ↔ Sales Agent)

**Related:** FR-VIS-001–007, US-04

**Preconditions:** Buyer agreed to a site visit during a qualification call or follow-up interaction.

**Main Flow:**
1. Site Visit Agent books a slot on an available agent's calendar (respecting office hours) via the Calendar MCP.
2. Buyer receives calendar invite + WhatsApp confirmation with address, map link, agent contact.
3. System sends a T-2hr reminder.
4. Buyer visits; Sales Agent hosts the visit in person (physical visit is out of NEXUS's automation scope).
5. Sales Agent marks the visit "attended" and logs feedback in the dashboard.
6. Post-visit, AI Agent places a feedback call (with disclosure) to capture sentiment and interest level.

**Alternate Flows:**
- **A1 — Buyer requests a different time after confirmation:** Site Visit Agent re-books, cancels the old calendar entry, re-sends confirmation.
- **A2 — Multiple visits for the same Lead:** Each visit creates an independent Site Visit record; no overwrite of prior visit history.

**Exception Flows:**
- **E1 — No-show:** Visit marked "not attended" by end of day; system automatically triggers a re-scheduling outreach the next day.
- **E2 — Calendar MCP failure at booking time:** Booking attempt fails gracefully, buyer is told an agent will confirm the exact time shortly, and a task is created for a human agent to manually confirm.

**Postconditions:** Site Visit record reflects attendance and feedback; Win Probability score updated; NBA re-evaluated.

---

### UC-05: View Lead Dashboard (Sales Agent)

**Related:** FR-DASH-001–002, US-05, US-06

**Preconditions:** Sales Agent is authenticated and has at least one assigned Lead.

**Main Flow:**
1. Sales Agent opens the CRM dashboard.
2. Dashboard displays assigned leads grouped by pipeline stage (Kanban view), each showing the AI-generated qualification summary.
3. Dashboard updates live via WebSocket as stage changes or new call outcomes arrive — no manual refresh needed.

**Alternate Flows:**
- **A1 — Agent filters by campaign or stage:** Dashboard applies client-side/query-side filter without a full reload.

**Exception Flows:**
- **E1 — WebSocket connection drops:** Dashboard falls back to a polling refresh (e.g., every 30s) until reconnected, with a visible "reconnecting" indicator rather than silently showing stale data.

**Postconditions:** Agent has current context on all assigned leads without needing to ask the buyer to repeat information.

---

### UC-06 & UC-07: Conduct Site Visit / Log Feedback (Sales Agent)

Covered in UC-04 steps 4–5 above; separated in the diagram for actor clarity but not duplicated here to avoid redundant specification.

---

### UC-08: Approve Discount / High-Value Deal (Sales Manager)

**Related:** FR-GOV-007–008, FR-QUO-003, US-07

**Preconditions:** A quotation with a discount has been generated, or a Deal >₹1 Crore has entered Negotiation stage.

**Main Flow:**
1. Governance Service blocks the action (quotation dispatch or concession) and creates a pending approval task on the Manager dashboard.
2. Manager reviews the deal context, buyer history, and proposed discount/concession.
3. Manager approves or rejects.
4. On approval, the Governance Service allows the original action to proceed to Tool Execution.

**Alternate Flows:**
- **A1 — Manager requests more information before deciding:** Task remains pending; no default timeout auto-approval exists (approval must be explicit).

**Exception Flows:**
- **E1 — Manager rejects:** Sales Agent/AI Agent is notified; buyer is informed a smaller/no discount is available, or the negotiation continues manually.

**Postconditions:** Audit log reflects the approval decision with approver identity and timestamp; action proceeds or is permanently blocked.

---

### UC-09: Review Call QA Sample (Sales Manager)

**Related:** FR-GOV-011, US-08

**Preconditions:** At least one week of completed calls exists in the system.

**Main Flow:**
1. Every week, system randomly selects 10% of completed calls.
2. Manager opens the Call QA dashboard, sees automated checks (disclosure present, RERA disclosure present, pricing accuracy) alongside each flagged transcript.
3. Manager confirms pass/fail per call, optionally overriding an automated check result.

**Exception Flows:**
- **E1 — Automated check flags a disclosure failure:** Call is auto-escalated regardless of the weekly sample, per Governance rules (VD §8.11) — this is a mandatory review, not a sampled one.

**Postconditions:** QA pass/fail rate is recorded and feeds the Call QA Analytics view (FR-DASH-005); any AI behavior issue triggers an incident review per VD §14.5.

---

### UC-10 & UC-16 & UC-17: Stalled Deal Detection and Re-engagement

**Related:** FR-AGT-005–006, US covered implicitly under Manager oversight

**Preconditions:** A Deal has had no Customer State update for more than 7 consecutive days.

**Main Flow:**
1. Scheduler/Agent Runtime detects the stall condition.
2. Follow-Up Agent is dispatched to attempt re-engagement (call or message, governed as any other outbound action).
3. If the Deal remains stalled after this attempt, the assigned Sales Manager is alerted.

**Postconditions:** Either the Deal resumes activity (Customer State updated) or a Manager review task exists.

---

### UC-11: Request Human Agent at Any Time (Buyer)

**Related:** FR-GOV-006, US-02

Covered as Exception Flow E4 under UC-02; called out separately in the diagram because it can interrupt *any* AI-buyer interaction (qualification, site visit feedback, payment escalation calls), not only the qualification call. This is a hard rule cutting across all voice use cases.

---

### UC-12, UC-13, UC-14: Channel Partner Registration, Referral, Tracking

**Related:** FR-CP-001–003/006, US-09

**Preconditions (UC-12):** None — open self-registration.

**Main Flow (UC-12 → UC-13 → UC-14):**
1. CP registers via the CP portal with profile and bank details; system assigns a unique CP ID upon approval.
2. CP submits a customer referral (buyer contact details); system creates a Lead tagged with the CP ID.
3. CP views referral status, scheduled visits, and commission status in their portal, scoped only to their own referrals (role-based access).

**Exception Flows:**
- **E1 — Referred phone number matches a Lead that pre-dates the CP submission:** System flags the referral for manager review instead of auto-crediting the CP (fraud detection, FR-CP-003).
- **E2 — CP registration details fail RERA number validation:** Registration held in "Pending" status until manually verified.

**Postconditions:** CP-tagged Lead is traceable through the full lifecycle for commission purposes.

---

### UC-15: Audit Governance Log (Compliance Officer)

**Related:** FR-GOV-009–010, US-10

**Preconditions:** At least one governed action has been evaluated by the system.

**Main Flow:**
1. Compliance Officer opens the Governance Audit Log view.
2. Filters by date range, action type, Lead, or decision outcome (Allowed/Blocked/Escalated).
3. Reviews the full rule trace for any specific action.

**Postconditions:** Officer can produce a complete audit trail for any regulatory inquiry without engineering assistance.

---

### UC-18: Send Payment Reminder (AI Agent, P1 depth)

**Related:** FR-PAY-002–006

**Preconditions:** A Booking exists with an active payment schedule.

**Main Flow:**
1. Scheduler emits `payment.due` at T-7, T-3, T-0 per the installment schedule.
2. Governance Service validates the WhatsApp/SMS template against the DLT registry before allowing dispatch.
3. Reminder is sent on the appropriate channel.

**Exception Flows:**
- **E1 — Payment overdue past T+3:** Escalation call placed (with AI disclosure, as any other outbound call). Past T+7: Manager alerted, formal overdue notice generated.
- **E2 — Template not DLT-registered:** Governance blocks dispatch; falls back to email (which has no DLT requirement) and flags the template gap for correction.

**Postconditions:** Payment status tracked; overdue escalations logged.

---

## 5. User Journey Maps

### 5.1 Buyer Journey

```
Inquiry (UC-01) → AI Qualification Call (UC-02) → Property Match (UC-03)
  → Site Visit (UC-04) → [Quotation — P1] → [Booking — P2] → [Support — P2, deferred]
```

At every step, the buyer retains the standing ability to invoke UC-11 (request human) and to withdraw consent on any channel, which pauses all in-progress and queued sequences for that channel (FR-GOV-013).

### 5.2 Sales Agent Journey

```
Login → View Lead Dashboard (UC-05) → Receive pre-qualified lead context
  → Host Site Visit (UC-06/UC-04) → Log Feedback (UC-07) → Handle any
  Governance-escalated interaction (price request, human transfer)
```

### 5.3 Channel Partner Journey

```
Register (UC-12) → Submit Referral (UC-13) → Track Status (UC-14)
  → [View Commission — once Deal reaches Booked, P2 depth]
```

### 5.4 Sales Manager Journey

```
View Pipeline (via Dashboard, UC-05 equivalent for managers) → Approve
Discount/High-Value Deal (UC-08) → Review Call QA (UC-09) → Review
Stalled Deals (UC-10) → Review Compliance Audit Log (as needed, UC-15
access is also available to managers, not exclusive to Compliance Officer)
```

---

*NEXUS Use Case & User Story Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
