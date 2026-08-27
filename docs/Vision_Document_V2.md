# NEXUS
## Intelligent Automated CRM System for Real Estate
### Vision Document v2.0

---

| Field | Details |
|---|---|
| **Document ID** | NEXUS-VIS-002 |
| **Version** | 2.0 |
| **Status** | Final Draft |
| **Date** | August 2026 |
| **Supersedes** | Vision Document v1.0 |
| **Project** | NEXUS — Autonomous AI-Powered Real Estate CRM |
| **Group No.** | 14 |
| **Institute** | A. P. Shah Institute of Technology |
| **Department** | Computer Science & Engineering (AI & ML) |
| **Academic Year** | 2025–2026 |
| **Guide** | Prof. VijayaBharathi Jagan |
| **Team** | Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil |

### Change Log

| Version | Date | Changes |
|---|---|---|
| v1.0 | July 2026 | Initial vision document |
| v2.0 | August 2026 | Added: AI disclosure mandate, DPDP Act compliance, TRAI calling-hour enforcement, WhatsApp API constraints, fallback & call QA design, phased MVP rollout plan, cost model, regional language position, disaster recovery, accuracy validation methodology, conclusion |
| v2.0 (Rev 2)| August 2026 | Integrated 12 Core Agentic Concepts: Replaced rigid follow-ups with Next Best Action (NBA) Engine, redefined modules as Specialized Agent Swarm, introduced Event-Driven Architecture, clarified Customer State vs Memory, added evolution summary. |

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem Statement](#2-problem-statement)
3. [Vision Statement](#3-vision-statement)
4. [Stakeholders & Users](#4-stakeholders--users)
5. [As-Is Process — How Real Estate CRM Works Today](#5-as-is-process--how-real-estate-crm-works-today)
6. [Pain Points — What Is Broken Today](#6-pain-points--what-is-broken-today)
7. [To-Be Solution — What NEXUS Will Build](#7-to-be-solution--what-nexus-will-build)
8. [System Modules](#8-system-modules)
9. [End-to-End Lifecycle Flow](#9-end-to-end-lifecycle-flow)
10. [Voice AI Agent — Design & Fallback](#10-voice-ai-agent--design--fallback)
11. [System Architecture Overview](#11-system-architecture-overview)
12. [Technology Stack](#12-technology-stack)
13. [Phased Rollout Plan (MVP → Full System)](#13-phased-rollout-plan-mvp--full-system)
14. [Regulatory & Data Privacy Compliance](#14-regulatory--data-privacy-compliance)
15. [Cost Model — Estimated Cost per Interaction](#15-cost-model--estimated-cost-per-interaction)
16. [Disaster Recovery & System Resilience](#16-disaster-recovery--system-resilience)
17. [Accuracy Validation Methodology](#17-accuracy-validation-methodology)
18. [Scope Boundaries](#18-scope-boundaries)
19. [Success Metrics & Expected Outcomes](#19-success-metrics--expected-outcomes)
20. [Team Responsibilities](#20-team-responsibilities)
21. [Conclusion](#21-conclusion)
22. [Evolution Summary: What Was Missing & Added](#22-evolution-summary-what-was-missing--added)

---

## 1. Executive Summary

The Indian real estate sector processes over 10 million property inquiries every year. Despite this volume, the majority of leads go uncontacted within 24 hours — not because companies lack interest, but because their operations are fundamentally broken. Sales teams are overwhelmed, tools are fragmented, and there is no institutional memory.

**NEXUS** is an Intelligent Automated CRM Platform purpose-built for real estate companies. It replaces the manual, disconnected, error-prone sales process with a governed, AI-driven agent runtime that autonomously executes the complete lead-to-deal lifecycle — from the moment a customer inquiry arrives, all the way through qualification, site visit scheduling, quotation, booking, and post-booking support.

NEXUS is not a chatbot layered on top of a database. It is an autonomous AI agent that **acts** — placing qualification calls within 60 seconds of lead arrival during permissible hours, matching buyers to properties semantically, booking site visits on agent calendars, sending follow-ups, generating quotations, and escalating only when a human decision is genuinely required.

Every action NEXUS takes passes through a built-in Policy, Risk & Compliance Engine — ensuring RERA compliance, DNC adherence, TRAI calling-hour enforcement, AI disclosure, consent management, and DPDP Act data protection are enforced structurally, not left to individual agent discretion.

NEXUS is designed for a **phased rollout**: beginning with AI-assisted lead response and scoring, earning trust through proven performance, then graduating to fully autonomous voice-based qualification. This sequencing is intentional — trust in an AI system handling ₹50L–₹2Cr purchase decisions must be built, not assumed.

---

## 2. Problem Statement

### 2.1 Lead Response Crisis

Real estate portals — MagicBricks, 99acres, Housing.com — report that **67% of property inquiries receive no callback within 24 hours**. Research from Harvard Business Review demonstrates that the probability of qualifying a lead drops by **21 times** if the response delay exceeds 5 minutes. Real estate companies typically respond within 48–72 hours. The result is catastrophic lead decay before a single conversation even begins.

### 2.2 Fragmented Tooling & Zero Unified Context

Sales executives today operate across 5–7 disconnected systems simultaneously:

- WhatsApp for incoming leads
- Personal phones for outbound calls
- Excel sheets for tracking conversations
- Google Calendar for visit scheduling
- Email clients for follow-ups
- Separate ERP or accounting tools for commission and payment tracking

None of these systems talk to each other. There is no unified customer record. When a customer calls back a week later, the agent handling the call has no context about the previous conversation, the properties discussed, the objections raised, or the budget shared. Customers are forced to repeat themselves every time — destroying trust before it can be built.

### 2.3 No Institutional Memory

Existing CRMs require manual data entry after every interaction. In practice, sales agents skip this step — the records remain empty. When an experienced agent leaves the company, every customer relationship, every conversation, every preference they knew leaves with them. The company has no memory of its own customers.

### 2.4 Non-Scalable Outreach

A typical sales executive can make 40–50 calls per day. A large real estate developer receives 500–2,000 inquiries per day during a new project launch. The math does not work. Human-only outreach cannot scale to match inquiry volume, and the leads at the bottom of the queue — which may be just as valuable — simply never get called.

### 2.5 Untracked Campaign Attribution

Real estate companies run campaigns across dozens of channels — Instagram ads, Facebook ads, Google ads, property portals, hoardings, referrals. Today, there is no systematic way to track which campaign generated which lead, which channel has the best conversion rate, and which marketing spend is actually delivering ROI. Decisions are made on intuition, not data.

### 2.6 Channel Partner (Broker) Opacity

A significant portion of real estate sales come through Channel Partners (brokers/agents). Today, CP registrations, CP-referred leads, and CP-assisted site visits are tracked inconsistently — often in separate spreadsheets or informal WhatsApp messages. This creates commission disputes, missed follow-ups on CP leads, and zero visibility into which CPs are actually performing.

### 2.7 Compliance Risk

RERA mandates specific disclosures during customer interactions. DNC regulations require registry checks before any outreach. TRAI's DLT framework regulates commercial voice calls and message templates. The Digital Personal Data Protection Act (DPDP, 2023) mandates consent management, data retention limits, and breach notification. Manually enforcing these rules across a distributed sales team is operationally impossible.

### 2.8 Trust in AI for High-Value Decisions

Buyers considering a ₹50L–₹2Cr purchase are understandably cautious about interacting with an AI agent. The system must earn trust through disclosure, consistency, and quality — not assume it. Sales agents must be enabled, not replaced overnight.

### 2.9 Summary

> Real estate companies lose 60–70% of their leads not because of poor products or pricing, but because of operational failure: response too slow, no institutional memory, non-scalable outreach, fragmented attribution, broker opacity, and unenforceable compliance. NEXUS addresses all of these — with trust, transparency, and regulatory correctness built in from day one.

---

## 3. Vision Statement

> **NEXUS will be the first real estate CRM where the AI agent autonomously executes the complete lead-to-deal lifecycle — from the first inbound inquiry to site visit confirmation, quotation delivery, and booking — with built-in governance, full institutional memory, transparent AI disclosure, and human oversight reserved only for decisions that genuinely require human judgment.**

NEXUS is built on four core principles:

**1. Act, Don't Just Record**
NEXUS does not wait for humans to initiate actions. It executes workflows — calls, emails, scheduling, CRM updates — autonomously, within regulatory bounds.

**2. Govern Every Action**
No call is placed, no message sent, no CRM record changed without passing through the Policy, Risk & Compliance Engine. Compliance is structural, not optional.

**3. Be Transparent — Always**
Every AI-initiated contact discloses that the caller is an AI assistant. Every buyer knows they are interacting with an automated system and retains the right to speak to a human at any point.

**4. Learn from Every Interaction**
Every call, message, and outcome is stored in structured long-term memory. Every subsequent interaction with the same customer is informed by everything that came before — across sessions, across agents, across time.

---

## 4. Stakeholders & Users

| Stakeholder | Role | How NEXUS Serves Them |
|---|---|---|
| **Real Estate Developer** | Project owner; wants leads converted to bookings | Gets 24/7 AI outreach, full pipeline visibility, compliance assurance, and phased trust-building rollout |
| **Sales Manager** | Oversees team pipeline; approves high-value decisions | Gets AI-driven pipeline insights, stall alerts, call QA reports, and approval dashboard |
| **Sales Executive (Agent)** | Makes calls, books visits, closes deals | Gets pre-qualified leads, auto-scheduled visits, call summaries — focuses on closing, not data entry |
| **Channel Partner (Broker/CP)** | Brings customers to the developer | Gets a dedicated portal for registration, lead submission, visit tracking, commission status |
| **Buyer (Customer)** | Looking to purchase a property | Gets instant, transparent AI response and the right to escalate to a human at any time |
| **Compliance Officer** | Ensures RERA, DNC, TRAI, DPDP adherence | Gets a complete audit log of every action, governance decision, and consent record |

---

## 5. As-Is Process — How Real Estate CRM Works Today

### 5.1 Campaign & Lead Source Hierarchy

Real estate companies run marketing campaigns across multiple channels organized in a parent-child hierarchy:

```
Parent Campaign: Digital Media
    ├── Child Campaign: Instagram Ads
    ├── Child Campaign: Facebook Ads
    └── Child Campaign: Google Search Ads

Parent Campaign: Property Portals
    ├── Child Campaign: 99acres
    ├── Child Campaign: MagicBricks
    └── Child Campaign: Housing.com

Parent Campaign: Offline
    ├── Child Campaign: Hoardings
    ├── Child Campaign: Events & Exhibitions
    └── Child Campaign: Walk-ins

Parent Campaign: Referrals
    ├── Child Campaign: Channel Partner (Broker)
    └── Child Campaign: Customer Referral
```

### 5.2 Lead & Pre-Lead Records

**Lead Record** — One per unique customer. Stores the customer master profile: name, contact details, project of interest, budget, configuration preference, and current CRM stage.

**Pre-Lead Record** — One per contact touchpoint, linked to the Lead. Captures the specific source through which the customer made contact.

**Example:**
- Customer Ravi Sharma calls after seeing an Instagram ad → Lead record + Pre-Lead #1 (Source: Instagram Ad)
- Same customer fills a form on 99acres → Pre-Lead #2 created — same Lead record, no duplicate

### 5.3 Lead Nurturing & Stage Progression

```
New Lead
    → Attempted Contact
    → Connected
    → Qualified  ← Deal record created here
    → Site Visit Scheduled
    → Site Visit Done
    → Negotiation
    → Booked
    → Registered
         OR
    → Lead Lost
```

A **Deal** record is created when a Lead reaches the "Qualified" stage — capturing the active opportunity, unit(s) of interest, win probability, and deal value.

### 5.4 Site Visits

A Site Visit record is created when a buyer agrees to visit. A single customer may make multiple site visits. Each visit creates a new Site Visit record under the same Lead.

### 5.5 Quotation Management

After site visits, property quotations are presented tailored to buyer preferences. Multiple quotations may be generated as preferences evolve. Quotations include unit price, payment plan options, GST, registration charges, and applicable discounts.

### 5.6 Booking & Payment Plans

When a buyer agrees to proceed, a Booking Form captures:
- Buyer personal and KYC details
- Co-applicant details (spouse, parent, or co-owner — common in Indian real estate)
- Selected unit details
- Chosen payment plan
- Booking amount paid

**Payment Plans Supported:**
- Construction-Linked Payment Plan (CLP)
- Down Payment Plan
- Flexible / Subvention Plan

### 5.7 Channel Partner (Broker) Flow

CPs bring buyers to the developer. The flow requires: CP Registration, CP-Referred Lead tagging, CP Site Visit tracking, and Commission calculation. Today this is managed through informal WhatsApp groups and Excel sheets.

### 5.8 Post-Booking Customer Support

Buyers have ongoing queries about construction progress, possession timelines, documentation status, payment receipts, and handover checklists. Today these are handled ad hoc with no structured tracking, no SLA, and no audit trail.

---

## 6. Pain Points — What Is Broken Today

| # | Pain Point | Impact |
|---|---|---|
| 1 | Lead response takes 48–72 hours | 60–70% of leads decay before first contact |
| 2 | Fragmented tools, no unified context | Customers repeat themselves; agents lack history |
| 3 | Manual CRM data entry is skipped | Empty records; no institutional memory |
| 4 | Human-only outreach doesn't scale | 40–50 calls/day vs. 500–2,000 daily inquiries |
| 5 | Campaign attribution is flat or missing | No visibility into which channels drive actual conversions |
| 6 | Pre-lead tracking is informal | Multiple contacts from same customer create duplicate lead confusion |
| 7 | CP management is unstructured | Commission disputes, missed CP lead follow-ups |
| 8 | Payment reminders are manual | Installment delays go unnoticed; collections suffer |
| 9 | Post-booking support is ad hoc | No SLA, no audit trail, no accountability |
| 10 | Compliance enforcement is discretionary | DNC violations, missing RERA disclosures, TRAI/DPDP non-compliance |
| 11 | No AI disclosure standard | Buyers unaware they are speaking to an automated system |
| 12 | Co-applicant journeys untracked | Joint buyers share one flat but treated as separate contacts |

---

## 7. To-Be Solution — What NEXUS Will Build

### 7.1 Core Design Principles

**Event-Driven Action** — NEXUS reacts to meaningful business events (LeadCreated, CallCompleted, PaymentDue) instantly, rather than running batch scripts.

**Next Best Action (NBA)** — NEXUS evaluates the current Customer State dynamically to decide the best next step, rather than blindly following rigid Day-1/Day-3 sequences.

**Govern Every Action** — No call is placed, no email sent, no CRM record changed without passing through the Policy, Risk & Compliance Engine.

**Be Transparent** — Every AI-initiated contact discloses that it is an AI. Every buyer can request a human agent at any point.

**Learn from Every Interaction** — Every call, message, and outcome stored in structured long-term memory.

**Human-in-the-Loop for High-Stakes Decisions** — Price negotiations, legal document dispatch, high-value deal approvals require explicit human approval.

**Full Attribution, Always** — Every lead traced back to its exact campaign source.

### 7.2 What NEXUS Automates

| Manual Today | Automated by NEXUS |
|---|---|
| Waiting 48–72 hrs to call a lead | AI places qualification call within 60 seconds (9AM–9PM only; queued otherwise) |
| Agent manually qualifies buyer | Voice AI conducts qualification with mandatory AI disclosure at call open |
| Agent searches listing database | Semantic search returns top-3 matched available units automatically |
| Agent manually books calendar slot | Calendar integration auto-books visit and sends confirmation |
| Agent manually sends follow-ups | Scheduled DLT-compliant multi-channel follow-up sequences |
| Agent manually updates CRM | Every call outcome auto-written to CRM with AI summary and next-action extraction |
| Manager manually reviews stalled deals | AI flags stalled deals and initiates re-engagement |
| Compliance left to agent discretion | Every outreach validated against DNC, RERA, TRAI, AI disclosure, and consent rules |
| Payment reminders sent manually | Automated reminders from payment plan schedule |
| CP leads tracked on WhatsApp/Excel | Structured CP portal with lead, visit, and commission tracking |

---

## 8. System Modules

### 8.1 Module 1 — Campaign & Lead Source Management

**Purpose:** Track marketing spend and lead attribution across all channels with full parent-child campaign hierarchy.

**Key Features:**
- Create and manage Parent and Child Campaigns
- Each campaign has source type, start/end date, budget, and expected leads target
- Every Lead and Pre-Lead tagged to a specific Child Campaign at creation
- Campaign performance dashboard: leads generated, qualification rate, site visits, bookings, cost-per-lead

**Automation:**
- Inbound webhooks from property portals auto-tag leads to the correct child campaign
- UTM parameter parsing on web forms auto-maps to campaign hierarchy
- AI-generated campaign ROI summary updated in real time

---

### 8.2 Module 2 — Customer State & Lead Management

**Purpose:** Maintain one unified customer record (Lead) tracking the dynamic **Customer State**, ensuring complete attribution and context.

**Customer State & Lead Record — Key Fields:**
- **Identity & Contact:** Customer name, phone, email, co-applicant details.
- **Requirements:** Project of interest, configuration preference, budget range, location, possession timeline.
- **Dynamic State:** 
  - **Intent & Objections:** Stated intent, historical objections raised, active concerns.
  - **Current Stage:** New / Attempted / Connected / Qualified / Negotiation / Booked.
  - **Pending Tasks:** Awaiting quotation, pending site visit confirmation.
  - **Communication Preferences:** Preferred channel (Call / WhatsApp), best time to contact.
- **Scores:** 
  - **Lead Score (0-100):** Real-time engagement and fit metric.
  - **Win Probability (0-100%):** AI-computed likelihood of closing the deal based on interactions.
- **Memory vs. Knowledge Separation:**
  - **Memory:** What happened specifically with this customer (interaction arc, sentiment trends).
  - **Knowledge:** Reference data the AI uses (property inventory, pricing, FAQs) — stored separately in the Knowledge Layer.

---

### 8.3 Module 3 — Specialized Agent Swarm & Next Best Action

**Purpose:** Replace rigid follow-up sequences with a dynamic **Next Best Action (NBA)** engine driven by a swarm of **Specialized Agents** operating under a central runtime.

**The Agent Swarm (Specialized Workers):**
NEXUS is not one monolithic LLM prompt. It is a swarm of specialized agents:
1. **Qualification Agent:** Handles initial discovery, budget alignment, and objection handling over voice.
2. **Property Matching Agent:** Operates on the Vector DB to find the best-fit inventory.
3. **Site Visit Agent:** Negotiates time slots and interfaces with the Calendar MCP.
4. **Follow-Up & Re-engagement Agent:** Drafts personalized DLT-compliant WhatsApp and email follow-ups based on past interactions.
5. **Quotation Agent:** Generates accurate pricing sheets and discount approval requests.
6. **Payment Support Agent:** Triages payment queries and schedules reminders.

**Next Best Action (NBA) Engine:**
NEXUS explicitly abandons rigid "Day-1 / Day-3 / Day-7" drip sequences. Instead, the central Agent Runtime evaluates the **Customer State** upon any new event and calculates the Next Best Action.
- *Example A:* If a buyer missed a site visit but has high engagement → NBA is a polite rescheduling WhatsApp message.
- *Example B:* If a buyer raised a price objection on a call → NBA is to wait 24 hours, then send an email highlighting the project's long-term ROI and comparable market rates.

**Calling Hour Compliance (Hard Rule):**
All outbound voice actions dictated by the NBA engine are restricted to **9:00 AM – 9:00 PM IST** per TRAI regulations.

---

### 8.4 Module 4 — Property Inventory & Matching Engine

**Purpose:** Maintain the developer's property inventory and automatically match buyers to relevant available units using semantic search.

**Property Inventory Management:**
- Admin/manager adds and manages property listings (projects, towers, floors, units)
- Each unit record: project, tower, floor, unit number, carpet area, facing, configuration, base price, availability status (Available/Booked/Reserved/On Hold), possession date, amenities
- Pricing is versioned — revisions recorded with effective date; historical prices preserved
- When a unit is booked, availability auto-updated
- When price is revised, leads who received an old-price quotation are automatically notified

**Property Matching:**
- Buyer preferences stored as structured data and semantic embeddings in vector database
- New listing added → NEXUS identifies all matching buyers and initiates proactive outreach
- During qualification call → top-3 matching available units retrieved in real time

**Matching Criteria:** Configuration, budget range, location/micro-market, possession timeline, amenity preferences

---

### 8.5 Module 5 — Site Visit Management

**Purpose:** Automate scheduling, confirmation, and tracking of buyer site visits.

**Key Features:**
- Buyer agrees to visit → NEXUS books slot on agent calendar automatically
- Buyer receives calendar invite + WhatsApp confirmation with address, Maps link, agent contact
- Day-of reminder 2 hours before visit
- Post-visit: AI feedback call placed (with AI disclosure)
- No-show → automatic re-scheduling outreach next day
- Site office hours respected — visits not scheduled outside operational hours

**Site Visit Record:** Linked Lead ID and Deal ID, scheduled date/time, assigned agent, attendance, buyer feedback (sentiment, objections, interest level), follow-up action.

---

### 8.6 Module 6 — Quotation Management

**Purpose:** Generate, track, and manage property quotations with approval workflows for discounts.

**Key Features:**
- Quotation auto-generated from CRM data
- Includes: base price, GST, registration charges, parking, amenity charges, payment plan options
- Multiple quotations per buyer supported; all versioned against Deal record
- Standard quotation (no discount) → auto-sent by NEXUS
- Discount quotation → routed to manager for approval before dispatch
- Approved → sent via email + WhatsApp PDF

---

### 8.7 Module 7 — Booking & Payment Plan Management

**Purpose:** Formalize flat booking, capture payment plan, automate payment reminders.

**Booking Form:** Auto-populated from CRM; captures KYC, co-applicant details, payment plan, booking amount. Flags missing fields. Dispatch requires Human-in-the-Loop confirmation.

**Payment Plans:** Construction-Linked (CLP), Down Payment, Flexible/Subvention.

**Automated Payment Reminders:**
- T-7 days: WhatsApp reminder (DLT template)
- T-3 days: Email reminder
- T-0: WhatsApp + SMS
- T+3 days (overdue): Escalation call by Voice AI (AI disclosure mandatory)
- T+7 days: Manager alert + formal overdue notice

**Legal Deadline Tracking:**
- RERA mandates agreement execution, stamp duty, and registration within statutory timeframes
- NEXUS tracks these deadlines per booking and sends automated reminders to buyer and legal team
- Escalation if deadline approaching with incomplete documentation

---

### 8.8 Module 8 — Channel Partner (CP) Management

**Purpose:** Structured system for broker registration, CP lead tracking, and commission management.

**CP Registration:** Dedicated CP portal. Profile: name, company, RERA number, contact, bank details, PAN. Unique CP ID assigned.

**CP Fraud Detection:**
- System cross-references CP submission timestamp against existing lead record timestamp
- If buyer was already in the system before CP submitted, attribution flagged for manager review
- Prevents retroactive commission claims on organically acquired leads

**Commission Tracking:** Commission auto-calculated when CP-referred deal reaches "Booked". Commission release requires manager approval. CP notified via portal.

**CP Portal:** Registration, referral submission, lead status tracking, site visit view, commission dashboard.

---

### 8.9 Module 9 — Document Intelligence

**Purpose:** Automate extraction, validation, and management of documents throughout the real estate transaction lifecycle.

**Documents Handled:** Enquiry forms, KYC documents (Aadhaar, PAN, address proof), Site Visit forms, Booking forms, Sale agreements, Payment receipts.

**Key Capabilities:** OCR on scanned documents, LLM-based field extraction with confidence scoring, low-confidence extractions flagged for human review, automatic CRM update.

**Governance:** Legal document dispatch requires Human-in-the-Loop. KYC data encrypted at rest (AES-256) per DPDP Act. All document actions logged.

---

### 8.10 Module 10 — Customer Support Portal

**Purpose:** Structured, tracked channel for post-booking queries — replacing informal WhatsApp and phone-based support.

**Proactive Construction Updates:** Monthly construction progress updates automatically pushed to all buyers of a project (milestone completed, current stage, updated possession estimate). Reduces inbound support tickets proactively.

**Supported Query Types:** Construction progress, possession timelines, documentation status, payment receipts, handover checklists, complaints.

**Key Features:** AI auto-categorizes queries, assigns to appropriate team member, SLA tracking per category, automated acknowledgment, escalation on SLA breach.

---

### 8.11 Module 11 — Governance & Compliance Engine

**Purpose:** Ensure every autonomous agent action is compliant with regulatory requirements — automatically, on every action, without exception.

**Checks Performed Before Every Outreach Action:**

| Check | Rule |
|---|---|
| **AI Disclosure** | Every AI-initiated call or message opens with: *"Hi, I am an AI assistant calling on behalf of [Developer Name]."* Hard rule, no exceptions |
| **DNC** | Phone verified against National DNC registry before any call |
| **TRAI Calling Hours** | Calls permitted only 9:00 AM – 9:00 PM IST. Outside hours → queued, never called immediately |
| **TRAI DLT** | All commercial SMS/WhatsApp templates must be DLT-registered. Unregistered templates blocked |
| **RERA Disclosure** | Mandatory project disclosures in every buyer communication |
| **Consent Verification** | Consent confirmed before contact. If absent → consent request sent via permitted channel |
| **Human Opt-Out** | Buyer requests human at any point → immediate warm transfer, cannot be refused or delayed |
| **Budget Authority** | Discounts beyond threshold → manager approval |
| **Legal Document Gate** | Sale agreements/allotment letters → Human-in-the-Loop before dispatch |
| **High-Value Deal Gate** | Deals >₹1 Crore in Negotiation → manager review |

**Consent Management:**
- Captured per channel at first contact (call, WhatsApp, email — separately)
- Granular: buyer can consent to WhatsApp but not calls
- Withdrawal: revocation pauses in-progress sequences for that channel immediately
- Records stored permanently: channel, date, method of capture

**Call QA & Transcript Audit:**
- Every call recorded and transcribed
- 10% random weekly sample flagged for manager QA review
- Automated checks on every transcript: AI disclosure present? RERA disclosures made? Pricing accurate?
- QA-failing calls immediately escalated to manager
- AI behavior issues trigger incident review and prompt correction

**Governance Architecture:**
- Hard rules enforced deterministically — no LLM involvement, no exceptions
- Ambiguous actions evaluated by LLM with structured policy prompt
- Below-confidence actions routed to Human-in-the-Loop dashboard
- Every governance decision logged with full audit trail

---

### 8.12 Module 12 — Analytics & Intelligence Dashboard

**Purpose:** Real-time, AI-augmented visibility into pipeline health, team performance, campaign ROI, and revenue forecast.

**Dashboard Views:**
- **Pipeline Health:** Deals by stage, active pipeline value, weighted revenue forecast, stall alerts
- **Campaign Analytics:** Leads per campaign, cost per lead, qualification rate, booking conversion rate, ROI ranking
- **Outreach Analytics:** Call connect rate, qualification duration, follow-up completion rate, AI disclosure compliance rate (100% target)
- **Agent Performance:** Calls, visits, deals per agent; stage conversion rates; response time adherence
- **Call QA Dashboard:** Weekly QA pass/fail rate, most common failure categories, AI behavior incidents
- **CP Analytics:** Leads referred, conversion rate, commission earned/disbursed, fraud flags
- **Revenue Forecast:** AI projection of monthly bookings; payment collection forecast

---

## 9. End-to-End Lifecycle Flow (Event-Driven)

NEXUS operates on an **Event-Driven Architecture**. The central Agent Runtime listens for events, understands the state, selects the right specialized agent, requests actions via tools, and observes the result.

`
[Event: LeadCreated]
        |
        ↓
[1. Agent Runtime Wakes Up]
  State parsed: New Lead, no memory, campaign tagged
  Action selected: Dispatch Qualification Agent
        |
        ↓
[2. Governance Check]
  DNC verification + TRAI calling-hour check + Consent check
        |
        ↓
[3. Qualification Agent Execution]
  Voice AI: "Hi, I am an AI assistant..."
  Qualifies budget, config, timeline
  Property Matching Agent called mid-conversation to fetch inventory
        |
        ↓
[4. Event: CallCompleted]
  Transcript generated, Memory updated, Customer State updated
  Agent Runtime evaluates Next Best Action (NBA)
        |
        ↓
[5. Next Best Action Loop]
  NBA: Buyer interested → Dispatch Site Visit Agent (books calendar)
  NBA: Buyer hesitant → Dispatch Follow-up Agent (sends WhatsApp comparison)
  NBA: Buyer requested human → Escalate to Manager
`

---

## 10. Voice AI Agent — Design & Fallback

**Mandatory Call Opening:**
> *"Hello, I am an AI assistant calling on behalf of [Developer Name]. This call may be recorded for quality purposes. You can ask to speak with a human at any time — just say 'connect me to a person' and I will transfer you immediately."*

**What the Voice Agent Does:**
1. Opens with mandatory AI disclosure (as above)
2. Confirms buyer's inquiry and property of interest
3. Qualifies: budget, configuration, location, possession timeline, financing status
4. Retrieves top-3 matching available units in real time
5. Presents shortlist with tailored pitch per property
6. Handles objections using RAG-retrieved scripts
7. Offers to schedule site visit
8. Books visit on agent calendar if agreed
9. Wraps up with summary and confirms next actions

**Language Handling:**
- Phase 1: Hindi and English
- Code-mixed Hindi-English (the dominant real-world pattern) handled gracefully
- Marathi speakers: system detects Marathi and offers warm transfer to a human Marathi-speaking agent rather than attempting and failing

**Fallback Logic:**

| Situation | System Behaviour |
|---|---|
| No answer | DLT WhatsApp template + retry call next permissible day |
| Buyer says "speak to human" | Immediate warm transfer to available agent |
| No human agent available | AI informs buyer: human callback within 2 hours. Manager alerted immediately. |
| STT misfire / repeated misunderstanding | Offer human transfer |
| LLM timeout / AI failure | Call gracefully concluded; human callback informed; manager alerted immediately |
| Price concession request | Call noted; manager dashboard routed; buyer informed |
| Off-script request | AI acknowledges limitation; offers human transfer |

---

## 11. System Architecture Overview

NEXUS is built on an Event-Driven, Multi-Agent architecture governed by a central runtime.

`
┌─────────────────────────────────────────────────────────────┐
│  L0 — EVENT BUS                                             │
│  Emits meaningful business changes (LeadCreated, CallDone)  │
├─────────────────────────────────────────────────────────────┤
│  L1 — INPUT LAYER                                           │
│  Webhook (Portals) | Web Form | Inbound Call | WhatsApp     │
├─────────────────────────────────────────────────────────────┤
│  L2 — AGENT RUNTIME (LangGraph)                             │
│  The Central Brain: Receives Event → Understands State →    │
│  Selects Specialized Agent → Plans → Requests Tool Action   │
│  (Swarm: Qualification, Support, Follow-up, Quotation)      │
├─────────────────────────────────────────────────────────────┤
│  L3 & L4 — MEMORY & KNOWLEDGE                               │
│  L3 Memory (MongoDB): What happened with this deal/customer │
│  L4 Knowledge (Qdrant): What NEXUS knows (inventory, rules) │
├─────────────────────────────────────────────────────────────┤
│  L5 — GOVERNANCE LAYER ◄── CRITICAL INVARIANT               │
│  AI Disclosure | DNC | TRAI Hours | RERA | Consent          │
│  Allows / Blocks / Escalates every proposed action          │
├─────────────────────────────────────────────────────────────┤
│  L6 — CONTROLLED TOOL EXECUTION (MCP)                       │
│  Agents do not act directly; they request L6 to execute:    │
│  Email | WhatsApp (DLT) | Calendar | CRM | Telephony        │
└─────────────────────────────────────────────────────────────┘
`

---

## 12. Technology Stack

> **Note:** The technology stack listed here reflects the current research direction. Final decisions will be locked in the System Architecture Document (HLD) after formal evaluation.

| Layer | Candidate Technology | Purpose |
|---|---|---|
| Frontend | React.js + Tailwind CSS | CRM Dashboard, Pipeline Kanban, Analytics |
| Frontend | React Flow | Visual deal pipeline |
| Frontend | Recharts / Chart.js | Analytics charts and revenue forecasts |
| Backend | FastAPI (Python) | REST API, webhook endpoints, async task dispatch |
| Backend | Celery + Redis | Follow-up scheduler, background task queue |
| Agent Runtime | LangGraph | Multi-step stateful agent reasoning graph |
| Agent Runtime | LangChain | Tool wrappers, prompt templates |
| LLM | Claude Sonnet / GPT-4o | Reasoning, conversation, summarization |
| Voice AI | Pipecat | Real-time voice pipeline orchestration |
| Voice AI | Deepgram | Streaming Speech-to-Text |
| Voice AI | ElevenLabs | Text-to-Speech synthesis |
| Memory DB | MongoDB Atlas | Session memory, long-term history, CRM records |
| Vector DB | Qdrant | Semantic search embeddings |
| Cache | Redis | Session cache, rate limiting, task broker |
| Tool Integration | MCP (Model Context Protocol) | Standardized tool registry |
| Observability | Langfuse | LLM tracing, cost tracking |
| Deployment | Docker + Docker Compose | Containerized services |
| CI/CD | GitHub Actions | Automated testing and deployment |

**External Integrations:**
- Property Portals: 99acres, MagicBricks, Housing.com (webhook/API)
- WhatsApp Business API: Meta Cloud API with DLT-registered templates
- Telephony: SIP/PSTN provider (Twilio / Exotel / Plivo — to be evaluated)
- Google Calendar / Outlook: Site visit scheduling
- Email: SMTP / SendGrid for follow-up emails
- Google Maps API: Property location in buyer communications

---

## 13. Phased Rollout Plan (MVP → Full System)

A real estate developer will not grant an AI system autonomous cold-calling access on day one. Trust must be earned through demonstrated performance. NEXUS is designed for a three-phase rollout.

### Phase 1 — Assisted Intelligence (MVP)
**Duration:** First 4–6 weeks of deployment

**Automated:**
- Lead ingestion and deduplication
- WhatsApp acknowledgment within 60 seconds (DLT-approved template)
- AI lead scoring and prioritization
- Pre-qualification extraction from inquiry messages
- Lead assignment to human agents with full context pre-populated
- Follow-up email sequences (Day 3, Day 7)
- Payment reminders

**Stays Human:** All outbound qualification calls, site visit scheduling, quotation generation

**Trust Metric:** Agent adoption rate, lead response time improvement, CRM completeness rate

---

### Phase 2 — Supervised Autonomy
**Duration:** Weeks 6–12 of deployment

**Added Automation:**
- AI places outbound qualification calls with AI disclosure — all transcripts reviewed weekly by manager
- Auto-scheduling of site visits with agent confirmation step
- Auto-generation of standard quotations for manager approval before send

**Mandatory:** 10% weekly call QA sample reviewed by manager. Any AI behavior issue triggers rollback review.

**Trust Metric:** Qualification accuracy rate, call QA pass rate, buyer complaint rate

---

### Phase 3 — Full Autonomy
**Duration:** After Phase 2 trust metrics are met

**Automated:**
- Full lead-to-site-visit flow
- Standard quotation generation and dispatch (no discount)
- All payment reminders and overdue escalation calls
- Customer support triage and assignment

**Always Human:**
- Any discount or price negotiation
- Legal document dispatch
- Deals >₹1 Crore in negotiation
- High-priority complaint resolution

---

## 14. Regulatory & Data Privacy Compliance

### 14.1 RERA
- Mandatory disclosures in every buyer communication
- Sale agreement review against RERA-compliant templates
- Legal deadline tracking for agreement, registration, and possession

### 14.2 DNC (Do Not Call Registry)
- Every outbound number verified against National DNC registry before dialing
- DNC check is a hard rule — any listed number permanently blocked from AI calls

### 14.3 TRAI Regulations
- **Calling Hours:** 9:00 AM – 9:00 PM IST — hard rule, no exceptions
- **DLT Framework:** All commercial SMS, WhatsApp messages, and call headers registered on TRAI DLT. Unregistered templates blocked by Governance Engine
- **AI Disclosure:** Every AI-initiated call opens with mandatory disclosure identifying the caller as an AI

### 14.4 Digital Personal Data Protection (DPDP) Act, 2023

| Requirement | NEXUS Implementation |
|---|---|
| Consent for data collection | Captured per channel at first contact; stored with timestamp and method |
| Purpose limitation | CRM data used only for sales process, not other purposes |
| Data minimisation | Only fields required for sales process collected |
| Storage limitation | Personal data retained max 3 years post-lead closure; KYC per legal requirements |
| Right to erasure | Buyer can request deletion; records anonymized within 30 days |
| Data security | All PII encrypted at rest (AES-256); transmitted over TLS |
| Breach notification | Internal team alerted within 24 hours; impacted individuals within 72 hours |
| Access control | Role-based — agents see only assigned leads; CPs see only their referred leads |

### 14.5 AI Disclosure Standard

Every AI-initiated outbound call opens with:

> *"Hello, I am an AI assistant calling on behalf of [Developer Name]. This call may be recorded for quality and training purposes. You are welcome to speak with a human agent at any time — just say 'connect me to a person' and I will transfer you immediately."*

This is a **hard governance rule** — cannot be disabled by any configuration or override. Every violation logged as a governance incident.

---

## 15. Cost Model — Estimated Cost per Interaction

> **Note:** Estimates based on published API pricing at time of writing. Actual costs vary by volume, call duration, and negotiated pricing. Detailed cost modelling completed during System Architecture phase.

**Estimated cost per outbound qualification call (3-minute average):**

| Component | Estimated Cost |
|---|---|
| Speech-to-Text (STT) — 3 min | ~₹1.50–₹3.00 |
| LLM Reasoning (~5–8 LLM calls per call) | ~₹3.00–₹8.00 |
| Text-to-Speech (TTS) — 3 min output | ~₹2.00–₹5.00 |
| Telephony (outbound call — 3 min) | ~₹1.00–₹3.00 |
| Vector DB retrieval + Memory ops | ~₹0.10–₹0.50 |
| **Total cost per call** | **~₹7.50–₹19.50** |

**ROI Comparison:**

| | Human Agent | NEXUS AI Agent |
|---|---|---|
| Cost per call | ₹25–₹40 | ₹7.50–₹19.50 |
| Calls per day | 40–50 | 500–2,000 (concurrent) |
| Response time | 48–72 hours | <60 seconds (permissible hours) |
| CRM completeness | ~30% | >95% |
| Available hours | Business hours | 9 AM–9 PM, 7 days/week |

At 500 leads/day, NEXUS replaces the calling capacity equivalent of **15–20 human agents** at a fraction of the cost.

---

## 16. Disaster Recovery & System Resilience

### 16.1 Critical Failure Scenarios

| Failure | Response |
|---|---|
| Governance Engine unavailable | Hard stop — all AI outreach halts. Leads queue. Human agents take over from dashboard. |
| LLM API unavailable | Active calls gracefully terminated; buyer informed of human callback. All scheduled calls queued. |
| Memory Layer unavailable | AI falls back to stateless qualification script (no personalisation). New leads still ingested. |
| Database unavailable | All inbound processing paused. No customer-facing actions taken until DB restored. |
| Voice pipeline failure mid-call | Buyer receives automated message: *"Sorry, technical issue. A team member will call you within 30 minutes."* Manager alerted. |

### 16.2 Safe Mode

If Governance Engine or any critical layer fails, NEXUS enters **Safe Mode**:
- All autonomous AI outreach halts immediately
- Human agents receive dashboard alert with assigned leads and last known context
- Human agents operate system manually until restored
- No customer-facing AI action taken in Safe Mode

### 16.3 Data Backup
- CRM data (MongoDB): automated daily backup, 30-day retention
- Vector embeddings: snapshot every 6 hours
- Call recordings: object storage, 90-day retention; archived for compliance

---

## 17. Accuracy Validation Methodology

| Metric | Target | Measurement Method |
|---|---|---|
| Lead qualification accuracy | >85% | 100 random calls reviewed by human sales expert; AI-extracted fields vs. ground truth |
| RAG property match precision | >90% top-3 | 50 test buyer profiles against seeded inventory; domain expert evaluation |
| Voice round-trip latency | <800ms | Automated latency logging; 95th percentile across 100 test calls |
| AI disclosure compliance | 100% | Automated transcript scan on every call; any miss = governance incident |
| Call QA automated accuracy | >90% | Human QA review of 100 flagged calls vs. automated decisions |
| Governance compliance (hard rules) | 100% | Zero DNC violations, zero outside-hours calls — measured across all test calls |

Validation test sets documented in the Testing Strategy Document. Results reported in the Research Paper.

---

## 18. Scope Boundaries

| Out of Scope | Reason |
|---|---|
| In-person site visits by agents | NEXUS handles scheduling; physical visit remains human |
| Legal document signing | Requires explicit human action; NEXUS only routes for approval |
| Financial transactions (payments) | Payment gateway integration is read-only; actual payments processed externally |
| Commercial real estate (CRE) | Initial scope is residential real estate; CRE is a future phase |
| DigiLocker / Aadhaar API for KYC | Planned as future scope |
| Multi-language voice (Marathi, Tamil, Kannada, Telugu) | Phase 1: Hindi and English. Marathi buyers offered human agent transfer |
| Real-time construction CCTV feeds | Progress updates based on manually entered milestones, not live feeds |

---

## 19. Success Metrics & Expected Outcomes

| Metric | Current (Industry Avg.) | NEXUS Target | Validation Method |
|---|---|---|---|
| Lead response time | 48–72 hours | <60 seconds (permissible hours) | Timestamp: lead arrival vs. call placed |
| Outreach capacity | 40–50 calls/day per agent | 15–20 agents equivalent per instance | Concurrent call volume measurement |
| CRM record completeness | ~30% | >95% | Field completion rate across Lead records |
| Lead qualification accuracy | Variable / manual | >85% | Human expert review of sample transcripts |
| RAG property match precision | N/A | >90% top-3 | Domain expert evaluation on test set |
| Voice round-trip latency | N/A | <800ms | 95th percentile across test calls |
| Governance compliance (hard rules) | Discretionary | 100% | Automated audit log analysis |
| AI disclosure compliance | N/A | 100% | Automated transcript scan |
| Lead-to-site-visit conversion | ~15% industry avg | 30–40% improvement | Pipeline stage tracking over pilot |
| Campaign attribution completeness | Partial / informal | 100% | Attribution field completion rate |
| Call QA pass rate | N/A | >90% | Automated QA vs. human review |

---

## 20. Team Responsibilities

| Member | Primary Responsibility |
|---|---|
| **Umesh Phulare** | Agent Runtime (LangGraph), Governance Engine, System Architecture |
| **Ved Sawant** | Voice Pipeline (STT, TTS, Telephony), MCP Integrations, External API integrations |
| **Pranay Bhere** | Frontend Dashboard (React), Pipeline Kanban, Analytics UI, API design |
| **Vinay Patil** | Database Design (MongoDB, Qdrant), RAG Pipeline, Document Intelligence |

---

## 21. Conclusion

### What NEXUS Is

NEXUS is an Autonomous AI-Powered CRM Platform built specifically for the Indian residential real estate market. It solves a fundamental operational problem: real estate developers receive thousands of inquiries that go uncontacted for 48–72 hours, resulting in the loss of 60–70% of leads before a single conversation happens.

NEXUS replaces this broken, manual, fragmented process with an AI agent that responds within 60 seconds (within permissible hours), qualifies buyers through natural voice conversations, matches them to available properties semantically, schedules site visits, manages quotations, tracks payments, and maintains complete institutional memory — all automatically, all governed, all transparent.

### What Makes NEXUS Different

- **It acts, not just records.** Most CRMs are passive — agents must initiate everything. NEXUS initiates on its own, within regulatory bounds.
- **Governance is structural, not optional.** AI disclosure, TRAI calling hours, DNC, RERA, consent, and DPDP compliance are enforced at the architecture level — not through policy documents.
- **Trust is earned, not assumed.** The phased rollout ensures developers validate AI performance before granting full autonomy. This is how enterprise AI should work for high-value decisions.
- **It is transparent.** Every buyer knows they are speaking to an AI and can request a human at any point. This is not just ethical — it is a hard technical rule.
- **It learns continuously.** Long-term memory means the system improves over time — both for individual buyers and for the developer's overall sales strategy.

### What We Are Building This Academic Year

This project delivers a working prototype covering the complete lead-to-site-visit pipeline:
- Voice AI qualification agent with AI disclosure and TRAI-compliant calling
- Property matching using vector semantic search
- Governed outreach (DNC, consent, calling-hour enforcement)
- Real-time CRM dashboard
- Automated follow-up sequences (DLT-compliant)
- Basic CP portal

The research contribution is the **governed agentic architecture** — a design pattern where an autonomous AI agent operates within hard compliance constraints without degrading performance. Experimental results will quantify: qualification accuracy, voice latency, governance compliance rate, and ROI vs. human-agent baseline.

### The Path Forward

NEXUS is a foundation, not a ceiling. After the core system is validated:
- Multi-language voice (Marathi, Tamil, Kannada, Telugu) opens the entire Indian market
- Predictive lead decay models replace fixed follow-up schedules
- Competitive intelligence mining extracts market insights from thousands of calls
- The architecture extends to commercial real estate, property management, and developer project tracking

The Indian real estate market is large, underserved by technology, and uniquely positioned for AI-powered transformation. NEXUS is designed to be the system that makes that transformation trustworthy.

---

## 22. Evolution Summary: What Was Missing & Added

This document has undergone critical revisions from V1.0 to this finalized version (V2.0 Rev 2) to ensure the system is not just a standard CRM with a voice bot, but a **pure, compliant Multi-Agent AI System**.

### What Was Missing in Early Drafts:
1. **Compliance Gaps:** V1 lacked explicit mechanisms for TRAI DLT registration (WhatsApp templates), the DPDP Act (data privacy/encryption), strict 9 AM–9 PM calling hour enforcement, and mandatory AI disclosure. 
2. **Monolithic Design:** The system originally treated "Nurturing" as a single giant feature rather than a swarm of specialized agents (Qualification, Follow-up, Quotation).
3. **Rigid Sequences:** Early designs relied on outdated CRM paradigms like "Day 1 / Day 3 / Day 7" drip campaigns, which contradict true agentic behavior.
4. **Agentic Runtime Clarity:** The distinction between Customer Memory (what happened) and Knowledge (inventory/pricing), as well as the Event-Driven execution loop, was blurred.
5. **Human-in-the-Loop & Fallback:** Escalation procedures for AI failures, STT misfires, and high-value approvals were undefined.

### What We Added (The Final NEXUS Definition):
1. **The 12 Core Agentic Concepts:** NEXUS is now formally defined by an Event-Driven architecture, a central Agent Runtime (LangGraph), Specialized Agents, dynamic Customer State tracking, and strict separation of Memory vs. Knowledge.
2. **Next Best Action (NBA) Engine:** Rigid drip campaigns have been completely replaced by an NBA engine that dynamically evaluates the customer's state to determine the most effective next step.
3. **Structural Governance (Layer 5):** Compliance (DNC, TRAI, RERA, AI Disclosure, DPDP) is now a structural hard-gate. Tools cannot be executed without passing this layer.
4. **Controlled Tool Execution:** Agents do not manipulate external systems directly; they emit structured requests to an MCP Integration Layer.
5. **Clear Focus on the Agentic Core:** We explicitly prioritized building the closed-loop agentic core (Phase 1) before building supporting standard CRM features (like Channel Partner portals or heavy analytics), ensuring the highest-risk autonomous behaviors are stabilized first.

---

*NEXUS Vision Document v2.0 (Rev 2) — Group 14 — A. P. Shah Institute of Technology — 2025–2026*

