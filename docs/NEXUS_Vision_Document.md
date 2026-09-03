# NEXUS
## Intelligent Automated CRM System for Real Estate
### Vision Document v1.0

**Project:** NEXUS — Autonomous AI-Powered Real Estate CRM
**Group No:** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Academic Year:** 2025–2026
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem Statement](#2-problem-statement)
3. [Vision Statement](#3-vision-statement)
4. [Stakeholders & Users](#4-stakeholders--users)
5. [As-Is Process — How Real Estate CRM Works Today](#5-as-is-process--how-real-estate-crm-works-today)
   - 5.1 [Campaign & Lead Source Hierarchy](#51-campaign--lead-source-hierarchy)
   - 5.2 [Lead & Pre-Lead Records](#52-lead--pre-lead-records)
   - 5.3 [Lead Nurturing & Stage Progression](#53-lead-nurturing--stage-progression)
   - 5.4 [Site Visits](#54-site-visits)
   - 5.5 [Quotation Management](#55-quotation-management)
   - 5.6 [Booking & Payment Plans](#56-booking--payment-plans)
   - 5.7 [Channel Partner (Broker) Flow](#57-channel-partner-broker-flow)
   - 5.8 [Post-Booking Customer Support](#58-post-booking-customer-support)
6. [Pain Points — What Is Broken Today](#6-pain-points--what-is-broken-today)
7. [To-Be Solution — What NEXUS Will Build](#7-to-be-solution--what-nexus-will-build)
   - 7.1 [Core Design Principles](#71-core-design-principles)
   - 7.2 [What NEXUS Automates](#72-what-nexus-automates)
8. [System Modules](#8-system-modules)
   - 8.1 [Module 1 — Campaign & Lead Source Management](#81-module-1--campaign--lead-source-management)
   - 8.2 [Module 2 — Lead & Pre-Lead Management](#82-module-2--lead--pre-lead-management)
   - 8.3 [Module 3 — Autonomous Lead Nurturing & Outreach Engine](#83-module-3--autonomous-lead-nurturing--outreach-engine)
   - 8.4 [Module 4 — Property Matching Engine](#84-module-4--property-matching-engine)
   - 8.5 [Module 5 — Site Visit Management](#85-module-5--site-visit-management)
   - 8.6 [Module 6 — Quotation Management](#86-module-6--quotation-management)
   - 8.7 [Module 7 — Booking & Payment Plan Management](#87-module-7--booking--payment-plan-management)
   - 8.8 [Module 8 — Channel Partner (CP) Management](#88-module-8--channel-partner-cp-management)
   - 8.9 [Module 9 — Document Intelligence](#89-module-9--document-intelligence)
   - 8.10 [Module 10 — Customer Support Portal](#810-module-10--customer-support-portal)
   - 8.11 [Module 11 — Governance & Compliance Engine](#811-module-11--governance--compliance-engine)
   - 8.12 [Module 12 — Analytics & Intelligence Dashboard](#812-module-12--analytics--intelligence-dashboard)
9. [End-to-End Lifecycle Flow](#9-end-to-end-lifecycle-flow)
10. [Voice AI Agent — How It Works](#10-voice-ai-agent--how-it-works)
11. [System Architecture Overview](#11-system-architecture-overview)
12. [Technology Stack](#12-technology-stack)
13. [What NEXUS Does NOT Do (Scope Boundaries)](#13-what-nexus-does-not-do-scope-boundaries)
14. [Success Metrics & Expected Outcomes](#14-success-metrics--expected-outcomes)
15. [Team Responsibilities](#15-team-responsibilities)

---

## 1. Executive Summary

The Indian real estate sector processes over 10 million property inquiries every year. Despite this volume, the majority of leads go uncontacted within 24 hours — not because companies lack interest, but because their operations are fundamentally broken. Sales teams are overwhelmed, tools are fragmented, and there is no institutional memory.

**NEXUS** is an Intelligent Automated CRM Platform purpose-built for real estate companies. It replaces the manual, disconnected, error-prone sales process with a governed, AI-driven agent runtime that autonomously executes the complete lead-to-deal lifecycle — from the moment a customer inquiry arrives, all the way through qualification, site visit scheduling, quotation, booking, and post-booking support.

NEXUS is not a chatbot layered on top of a database. It is an autonomous AI agent that **acts** — placing qualification calls within 60 seconds of lead arrival, matching buyers to properties semantically, booking site visits on agent calendars, sending follow-ups, generating quotations, and escalating only when a human decision is genuinely required (price negotiations, legal dispatch, high-value deal approvals).

Every action NEXUS takes passes through a built-in Policy, Risk & Compliance Engine, ensuring RERA compliance, DNC adherence, and consent management are enforced systematically — not left to individual agent discretion.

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

RERA (Real Estate Regulation and Development Act) mandates specific disclosures during customer interactions. DNC (Do Not Call) regulations require registry checks before any outreach. Consent for call recording must be obtained. Manually enforcing these rules across a large, distributed sales team is operationally impossible. A single non-compliant call can result in regulatory penalties.

### 2.8 Summary

> Real estate companies lose 60–70% of their leads not because of poor products or pricing, but because of operational failure: response too slow, no institutional memory, non-scalable outreach, fragmented attribution, broker opacity, and unenforceable compliance.

---

## 3. Vision Statement

> **NEXUS will be the first real estate CRM where the AI agent autonomously executes the complete lead-to-deal lifecycle — from the first inbound inquiry to site visit confirmation, quotation delivery, and booking — with built-in governance, full institutional memory, and human oversight reserved only for decisions that genuinely require human judgment.**

NEXUS is built on three core principles:

**1. Act, Don't Just Record**
NEXUS does not wait for humans to initiate actions. It executes workflows — calls, emails, scheduling, CRM updates — autonomously.

**2. Govern Every Action**
No call is placed, no message sent, no CRM record changed without passing through the Policy, Risk & Compliance Engine. Compliance is structural, not optional.

**3. Learn from Every Interaction**
Every call, message, and outcome is stored in structured long-term memory. Every subsequent interaction with the same customer is informed by everything that came before — across sessions, across agents, across time.

---

## 4. Stakeholders & Users

| Stakeholder | Role | How NEXUS Serves Them |
|---|---|---|
| **Real Estate Developer** | Project owner; wants leads converted to bookings | Gets 24/7 AI outreach, full pipeline visibility, compliance assurance |
| **Sales Manager** | Oversees team pipeline; approves high-value decisions | Gets AI-driven pipeline insights, stall alerts, approval dashboard |
| **Sales Executive (Agent)** | Makes calls, books visits, closes deals | Gets pre-qualified leads, auto-scheduled visits, call summaries — focuses on closing |
| **Channel Partner (Broker/CP)** | Brings customers to the developer | Gets a dedicated portal for registration, lead submission, visit tracking, commission status |
| **Buyer (Customer)** | Looking to purchase a property | Gets instant response (60 seconds), consistent information, 24/7 availability |
| **Compliance Officer** | Ensures RERA, DNC, consent adherence | Gets a complete audit log of every action and governance decision |

---

## 5. As-Is Process — How Real Estate CRM Works Today

This section documents the existing real estate sales workflow — the operational ground truth that NEXUS is designed to automate and improve.

### 5.1 Campaign & Lead Source Hierarchy

Real estate companies run marketing campaigns across multiple channels. These campaigns are organized in a **parent-child hierarchy**:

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

Each child campaign tracks which specific source brought a customer into the funnel. This attribution is critical for measuring marketing ROI.

### 5.2 Lead & Pre-Lead Records

When a customer contacts the company for the first time, two records are created:

**Lead Record** — One per unique customer. Stores the customer's master profile: name, contact details, project of interest, budget, configuration preference, and current CRM stage.

**Pre-Lead Record** — One per contact touchpoint, linked to the Lead. Captures the specific source (which campaign, which channel, which ad) through which the customer made contact. A single customer can contact through multiple sources over time — each contact creates a new Pre-Lead record under the same Lead.

**Example:**
- Customer Ravi Sharma calls after seeing an Instagram ad → Lead record created + Pre-Lead #1 (Source: Instagram Ad, Campaign: Digital Media > Instagram Ads)
- Same customer Ravi Sharma later fills a form on 99acres → Pre-Lead #2 created (Source: 99acres, Campaign: Property Portals > 99acres) — same Lead record, no duplicate

This design ensures one source of truth per customer while preserving the full attribution history of how they engaged.

### 5.3 Lead Nurturing & Stage Progression

Once a Lead is created, it enters the nurturing process. Sales executives attempt contact, qualify the buyer, understand their requirements, and move the lead through defined pipeline stages:

```
New Lead
    → Attempted Contact (calls placed, no response)
    → Connected (first conversation happened)
    → Qualified (budget, config, timeline confirmed)
    → Site Visit Scheduled
    → Site Visit Done
    → Negotiation
    → Booked
    → Registered (agreement signed, flat registered)
         OR
    → Lead Lost (customer not interested / competitor chosen / unresponsive)
```

At each stage, the sales executive is expected to log call notes, update the CRM record, and schedule next actions. In practice, this logging is done inconsistently or skipped entirely.

### 5.4 Site Visits

When a buyer agrees to visit the project site, a Site Visit record is created under their Lead. Key details include the scheduled date/time, assigned agent, and whether the visit was attended.

A single customer may make **multiple site visits** (e.g., first visit solo, second visit with family). Each visit creates a new Site Visit record under the same Lead. Post-visit, the sales executive is expected to log feedback and update the deal stage.

### 5.5 Quotation Management

After one or more site visits, the sales team presents property quotations tailored to the buyer's preferences — unit type, floor, facing, configuration. Multiple quotations may be generated and sent to the same buyer across different interactions as preferences evolve or pricing changes.

Quotations include unit price, payment plan options, GST, registration charges, and any applicable discounts (subject to manager approval).

### 5.6 Booking & Payment Plans

When a buyer agrees to proceed, a Booking Form is created. This formalizes the flat booking and captures:

- Buyer personal and KYC details
- Selected unit details
- Chosen payment plan (Construction-Linked Plan, Down Payment Plan, Flexi Plan, etc.)
- Booking amount paid

Based on the payment plan selected, a payment schedule is generated. The system must then:

- Track each installment due date
- Send reminders to the buyer before each due date (via WhatsApp, email, or call)
- Log payment receipts when received
- Flag overdue payments for follow-up

### 5.7 Channel Partner (Broker) Flow

Channel Partners (CPs) — independent brokers/agents — bring buyers to the real estate developer. The CP flow runs in parallel to the direct sales flow and requires its own set of records:

**CP Registration** — Brokers register with the developer. Their profile, RERA registration number, contact details, and bank details (for commission) are stored.

**CP-Referred Lead** — When a CP brings a customer, the lead is tagged to the CP. This CP attribution is maintained throughout the lifecycle for commission calculation.

**CP Site Visit** — Site visits arranged through a CP are tracked separately to credit the CP appropriately.

**Commission Tracking** — When a CP-referred deal is booked, the CP's commission is calculated and tracked through approval and disbursement.

Today, this entire CP flow is managed through informal WhatsApp groups, Excel sheets, and verbal agreements — creating commission disputes and missed follow-ups.

### 5.8 Post-Booking Customer Support

After booking, the customer's relationship with the company does not end — it evolves. Buyers have ongoing queries about:

- Construction progress updates
- Possession timelines
- Documentation status (agreement, registration)
- Payment receipt and acknowledgment
- Flat handover checklists

Today, these queries are handled ad hoc through personal phone calls or WhatsApp messages to individual sales executives — with no structured tracking, no SLA, and no audit trail.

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
| 10 | Compliance enforcement is discretionary | DNC violations, missing RERA disclosures, consent not captured |

---

## 7. To-Be Solution — What NEXUS Will Build

### 7.1 Core Design Principles

**Act, Don't Just Record** — NEXUS executes workflows autonomously; it does not wait for humans to initiate actions.

**Govern Every Action** — No call is placed, no email sent, no CRM record changed without passing through the Policy, Risk & Compliance Engine.

**Learn from Every Interaction** — Every call, message, and outcome is stored in structured long-term memory, improving every subsequent interaction.

**Human-in-the-Loop for High-Stakes Decisions** — Price negotiations, legal document dispatch, high-value deal approvals, and CP commission releases require explicit human approval before action.

**Full Attribution, Always** — Every lead is traced back to its exact campaign source. Every CP lead is tagged. Every channel's ROI is measurable.

### 7.2 What NEXUS Automates

| Manual Today | Automated by NEXUS |
|---|---|
| Waiting 48–72 hrs to call a lead | AI places qualification call within 60 seconds of lead arrival |
| Agent manually qualifies buyer over call | Voice AI conducts structured qualification dialogue |
| Agent searches listing database for matching properties | Semantic search returns top-3 matched properties automatically |
| Agent manually books calendar slot for site visit | Calendar integration auto-books visit and sends confirmation |
| Agent manually sends follow-up emails/WhatsApp | Scheduled multi-channel follow-up sequences run automatically |
| Agent manually updates CRM after every call | Every call outcome auto-written to CRM with AI-generated summary |
| Manager manually reviews stalled deals | AI flags stalled deals and initiates re-engagement automatically |
| Compliance is left to individual agent discretion | Every outreach validated against DNC, RERA, consent rules before execution |
| Payment reminders sent manually | Automated reminders triggered on schedule from payment plan |
| CP leads tracked on WhatsApp/Excel | Structured CP portal with lead, visit, and commission tracking |

---

## 8. System Modules

### 8.1 Module 1 — Campaign & Lead Source Management

**Purpose:** Track marketing spend and lead attribution across all channels with full parent-child campaign hierarchy.

**Key Features:**
- Create and manage Parent Campaigns (e.g., Digital Media, Property Portals, Offline, Referrals)
- Create Child Campaigns under each parent (e.g., Instagram Ads, 99acres, Hoardings)
- Each campaign has a defined source type, start/end date, budget, and expected leads target
- Every Lead and Pre-Lead record is tagged to a specific Child Campaign at creation
- Campaign performance dashboard: leads generated, qualification rate, site visits, bookings, and cost-per-lead per campaign

**Automation:**
- Inbound webhooks from property portals auto-tag leads to the correct child campaign
- UTM parameter parsing on web forms auto-maps to campaign hierarchy
- AI-generated campaign ROI summary updated in real time as leads progress through stages

---

### 8.2 Module 2 — Lead & Pre-Lead Management

**Purpose:** Maintain one unified customer record (Lead) with full contact history (Pre-Leads), ensuring no duplicates and complete attribution across all touchpoints.

**Lead Record — Key Fields:**
- Customer name, phone, email
- Project of interest
- Configuration preference (1BHK / 2BHK / 3BHK / Villa)
- Budget range (min–max)
- Preferred location / micro-market
- Possession timeline requirement
- Current CRM stage
- Assigned sales agent
- Lead score (0–100, AI-generated)
- Consent status (call, WhatsApp, email, date captured)
- AI-generated memory summary (updated after every interaction)

**Pre-Lead Record — Key Fields:**
- Linked Lead ID (parent)
- Source channel (portal, web form, inbound call, WhatsApp, walk-in, CP referral)
- Child Campaign reference
- Date and time of contact
- Initial query / message content
- Disposition (first contact, repeat contact, re-engagement)

**Business Rules:**
- One Lead per unique customer (de-duplication by phone number and email)
- Multiple Pre-Lead records per Lead (one per distinct contact event)
- If a known customer contacts through a new channel, a new Pre-Lead is created — the Lead record is not duplicated
- Lead score is recalculated by AI after every interaction update

**Automation:**
- Inbound leads from portals, web forms, and WhatsApp auto-create Lead + Pre-Lead records
- Semantic de-duplication detects if an incoming contact matches an existing Lead (fuzzy match on name + phone)
- AI extracts budget, configuration, location, and timeline from free-text inquiry messages

---

### 8.3 Module 3 — Autonomous Lead Nurturing & Outreach Engine

**Purpose:** Replace manual, inconsistent outreach with an autonomous, governed, multi-channel communication engine that responds instantly and follows up systematically.

**Instant Callback:**
- When a new lead arrives, NEXUS places an outbound qualification call within 60 seconds — day or night
- The Voice AI Agent conducts a structured qualification dialogue (see Section 10)
- If the call is not answered, NEXUS sends a WhatsApp message with a property brochure link and schedules a retry call

**Multi-Channel Follow-Up Sequence (configurable per project):**

```
Day 0:   Inbound lead arrives → AI qualification call placed (60 seconds)
Day 1:   If not qualified → retry call
Day 3:   Follow-up email with project brochure and shortlisted properties
Day 7:   WhatsApp message with a personalised property comparison
Day 14:  Re-engagement call — "checking in, any questions?"
Day 30:  Final re-engagement before marking lead as inactive
```

**Pipeline Stage Transitions:**
- NEXUS automatically moves a lead to the next CRM stage based on observed outcomes
- Example: buyer agrees to a site visit on call → stage auto-updated to "Site Visit Scheduled"

**Stall Detection & Re-Engagement:**
- Deals inactive for more than 7 days are automatically flagged
- NEXUS initiates a re-engagement call or message without human initiation
- Manager is alerted if the deal remains stalled after re-engagement

**Human-in-the-Loop Escalations:**
- If the buyer requests a price concession during a call → call paused, routed to manager dashboard
- If the deal value exceeds ₹1 Crore and enters Negotiation stage → manager approval required before any concession is offered

---

### 8.4 Module 4 — Property Matching Engine

**Purpose:** Automatically match buyers to relevant properties from the listing inventory using semantic search, removing the manual effort of browsing listings during or after a call.

**How It Works:**
- Buyer preferences (BHK, budget, location, possession timeline, amenities) are stored as structured data and as semantic embeddings in the vector database (Qdrant)
- When a new property listing is added to the inventory, NEXUS automatically identifies all buyers whose preferences match the listing and initiates proactive outreach
- During a qualification call, the Voice AI retrieves the top-3 matching properties in real time and presents them to the buyer with an AI-generated pitch

**Matching Criteria:**
- Configuration (1/2/3 BHK, Villa, Studio)
- Budget range alignment
- Location / micro-market preference (radius-based)
- Possession timeline compatibility
- Amenity preferences (gym, pool, school nearby, etc.)

**Output:**
- Ranked shortlist of top-3 matching properties with justification
- AI-generated comparison table on request (side-by-side: price, carpet area, amenities, possession)
- Proactive match alert to buyer when a new matching listing is added

---

### 8.5 Module 5 — Site Visit Management

**Purpose:** Automate the scheduling, confirmation, and tracking of buyer site visits, including follow-up after each visit.

**Key Features:**
- When a buyer agrees to a site visit during a call, NEXUS books a slot on the assigned agent's calendar automatically (Calendar MCP integration)
- Buyer receives a Google Calendar invite + WhatsApp confirmation with property address, Google Maps link, and agent contact
- Day-of reminder sent to buyer 2 hours before the visit
- Post-visit: NEXUS places a feedback call to the buyer to capture impressions and intent

**Site Visit Record — Key Fields:**
- Linked Lead ID and Deal ID
- Scheduled date and time
- Assigned agent
- Visit attended (Yes / No)
- Buyer feedback (sentiment, objections raised, interest level)
- Follow-up action triggered post-visit

**Business Rules:**
- Multiple site visits per Lead are supported (each visit = new Site Visit record)
- A no-show visit triggers an automatic re-scheduling outreach the next day
- Post-visit feedback updates the Deal's win probability score

---

### 8.6 Module 6 — Quotation Management

**Purpose:** Generate, track, and manage property quotations sent to buyers, with approval workflows for discounts and special pricing.

**Key Features:**
- Quotation auto-generated from CRM data (buyer name, unit selected, configuration, floor, facing)
- Quotation includes: base price, GST, registration charges, parking, amenity charges, payment plan options
- Multiple quotations can be generated and sent to the same buyer as preferences evolve
- All quotations versioned and stored against the Deal record

**Approval Workflow:**
- Standard quotations (no discount) → auto-generated and sent by NEXUS
- Quotations with a discount → routed to manager dashboard for approval before dispatch
- Approved quotation → sent to buyer via email + WhatsApp PDF attachment

**Quotation Record — Key Fields:**
- Linked Deal ID and Contact ID
- Unit details (project, tower, floor, unit number, carpet area)
- Pricing breakdown (base price, charges, GST, total)
- Discount applied (if any) and approval reference
- Version number and status (Draft / Sent / Accepted / Expired)
- Date sent and buyer response

---

### 8.7 Module 7 — Booking & Payment Plan Management

**Purpose:** Formalize the flat booking, capture the agreed payment plan, and automate payment reminders throughout the customer's payment journey.

**Booking Form:**
- Auto-populated from CRM data (buyer details, unit details, agreed pricing)
- Captures: KYC documents, co-applicant details, selected payment plan, booking amount paid
- Flags missing or inconsistent fields before submission
- Booking Form dispatch requires Human-in-the-Loop confirmation

**Payment Plans Supported:**
- Construction-Linked Payment Plan (CLP) — installments tied to construction milestones
- Down Payment Plan — higher upfront payment with discount
- Flexible / Subvention Plan — bank loan arranged; developer pays interest during construction

**Payment Schedule:**
- Once the payment plan is selected, a full payment schedule is generated automatically
- Each installment: due date, amount, trigger event (if construction-linked), status (Upcoming / Due / Paid / Overdue)

**Automated Payment Reminders:**
- T-7 days before due date: WhatsApp reminder to buyer
- T-3 days before due date: Email reminder with payment details
- T-0 (due date): WhatsApp reminder + SMS
- T+3 days (overdue): Escalation call placed by Voice AI agent
- T+7 days (overdue): Manager alert + formal overdue notice

**Payment Record — Key Fields:**
- Linked Booking ID and Contact ID
- Installment number, due date, amount due
- Payment plan type
- Status (Upcoming / Due / Paid / Overdue)
- Payment received date and receipt reference

---

### 8.8 Module 8 — Channel Partner (CP) Management

**Purpose:** Provide a structured system for broker registration, CP-referred lead tracking, CP site visit tracking, and commission management — replacing the current informal WhatsApp/Excel-based approach.

**CP Registration:**
- Brokers register through a dedicated CP portal
- CP profile: name, company, RERA registration number, contact details, bank details, PAN
- CP status: Registered / Active / Inactive / Blacklisted
- Each CP assigned a unique CP ID used for all subsequent referrals

**CP-Referred Lead:**
- When a CP brings a customer, the lead is tagged with the CP's ID at creation
- CP attribution is preserved throughout the entire lead lifecycle (Lead → Booking → Registration)
- CP can track the status of their referred leads through the CP portal

**CP Site Visit:**
- Site visits arranged through a CP are recorded with CP attribution
- CP receives confirmation and reminder notifications for visits they have arranged

**Commission Tracking:**
- Commission rate defined at registration or per-project (% of deal value or flat fee)
- When a CP-referred deal reaches "Booked" stage, commission is calculated automatically
- Commission release requires manager approval
- CP receives payment status update through the portal

**CP Portal Features:**
- CP self-registration and profile management
- Submit new customer referrals
- Track status of all referred leads in real time
- View scheduled site visits
- View commission earned and disbursement status

---

### 8.9 Module 9 — Document Intelligence

**Purpose:** Automate the extraction, validation, and management of data from physical and digital documents used throughout the real estate transaction lifecycle.

**Documents Handled:**
- Enquiry forms (extract name, contact, budget, configuration, source)
- KYC documents (Aadhaar, PAN, address proof — OCR + field extraction + completeness validation)
- Site Visit forms (extract visit details, feedback, and signature confirmation)
- Booking forms (auto-populate from CRM; flag missing or inconsistent fields)
- Sale agreements (flag non-standard clauses against RERA-compliant templates using RAG)
- Payment receipts (extract amount, date, reference number; update payment schedule)

**Key Capabilities:**
- OCR on scanned documents using Unstructured.io
- LLM-based field extraction with confidence scoring
- Low-confidence extractions flagged for human review
- Automatic CRM record update when document data is extracted

**Governance:**
- Legal document dispatch (sale agreements, allotment letters) requires Human-in-the-Loop approval before sending
- All document actions logged in the Governance Audit Log

---

### 8.10 Module 10 — Customer Support Portal

**Purpose:** Provide buyers with a structured, tracked channel for post-booking queries and support — replacing informal WhatsApp and phone-based support.

**Supported Query Types:**
- Construction progress enquiries
- Possession timeline updates
- Documentation status (agreement, registration, allotment letter)
- Payment receipt and acknowledgment requests
- Flat handover checklists
- General complaints and escalations

**Key Features:**
- Buyer logs query through web portal or WhatsApp
- Query auto-categorized by AI (Documentation / Payment / Construction / Complaint / General)
- Assigned to appropriate team member based on category
- SLA tracking: each query category has a defined response time (e.g., payment queries: 24 hours)
- Automated acknowledgment sent to buyer on query submission
- Escalation triggered if SLA is breached

**Support Ticket Record — Key Fields:**
- Linked Contact ID and Booking ID
- Query type and description
- Priority (Low / Medium / High / Urgent)
- Assigned agent
- Status (Open / In Progress / Resolved / Escalated)
- SLA due date and actual resolution date
- Resolution notes

---

### 8.11 Module 11 — Governance & Compliance Engine

**Purpose:** Ensure that every action taken by the NEXUS autonomous agent is compliant with regulatory requirements and company policies — automatically, on every action, without exception.

**Checks Performed Before Every Outreach Action:**

| Check | Rule |
|---|---|
| DNC (Do Not Call) | Phone number verified against DNC registry before any call |
| RERA Disclosure | Mandatory project disclosures included in every buyer communication |
| Consent Verification | Call and WhatsApp consent confirmed before initiating contact |
| Budget Authority | Discounts beyond defined thresholds require manager approval |
| Legal Document Gate | Sale agreements and allotment letters require Human-in-the-Loop before dispatch |
| High-Value Deal Gate | Deals above ₹1 Crore in Negotiation stage require manager review |

**Governance Architecture:**
- Hard rules (DNC, RERA, consent) enforced deterministically — no exceptions
- Ambiguous actions (borderline discounts, unusual buyer requests) evaluated by LLM with structured policy prompt
- Actions below confidence threshold routed to Human-in-the-Loop approval dashboard
- Every governance decision logged: action proposed, rule checked, outcome (Allowed / Blocked / Escalated), timestamp

**Audit Log Record — Key Fields:**
- Action type and proposed by (agent / system)
- Contact ID and Deal ID
- Policy checks performed (rule, result, reason)
- Decision: Allowed / Blocked / Escalated
- Human approval: Required (Yes/No), approver, decision, timestamp

---

### 8.12 Module 12 — Analytics & Intelligence Dashboard

**Purpose:** Provide real-time, AI-augmented visibility into pipeline health, team performance, campaign ROI, and revenue forecast — enabling data-driven decisions at every level.

**Dashboard Views:**

**Pipeline Health**
- Deals by stage (count and value)
- Total active pipeline value
- Weighted revenue forecast
- Stalled deal alerts

**Campaign & Lead Source Analytics**
- Leads generated per campaign (parent and child)
- Cost per lead per channel
- Lead-to-qualification rate per source
- Lead-to-booking conversion rate per channel
- Best and worst performing campaigns (ROI ranked)

**Outreach Analytics**
- Call connect rate (calls placed vs. answered)
- Average qualification conversation duration
- Follow-up sequence completion rate
- Channel-wise response rates (call / email / WhatsApp)

**Agent Performance**
- Calls made, site visits booked, deals progressed per agent
- Stage conversion rates per agent
- Response time adherence

**CP Analytics**
- Leads referred per CP
- CP-referred lead conversion rate
- Commission earned and disbursed per CP

**Revenue Forecast**
- AI projection of monthly bookings based on pipeline health and historical conversion
- Payment collection forecast based on upcoming installment schedule

---

## 9. End-to-End Lifecycle Flow

The complete journey of a customer from first inquiry to post-booking support in NEXUS:

```
[Customer Inquiry Arrives]
        |
        ↓
[1. Input Layer]
  Lead + Pre-Lead record created
  Tagged to Campaign / Child Campaign
  De-duplicated against existing contacts
        |
        ↓
[2. Governance Check]
  DNC verification
  Consent status check
  RERA disclosure requirement confirmed
        |
        ↓
[3. Memory Retrieval]
  Prior interactions loaded (if returning contact)
  Buyer preferences retrieved from long-term memory
        |
        ↓
[4. AI Qualification Call — within 60 seconds]
  Voice AI places outbound call
  Qualifies: budget, config, location, timeline
  Retrieves top-3 matching properties via semantic search
  Presents shortlist to buyer during call
  Handles objections using RAG-powered scripts
        |
        ↓
[5. Outcome Routing]
  Buyer interested → Site Visit Scheduled
  Buyer not ready → Follow-up sequence initiated
  Buyer not reachable → WhatsApp message + retry call
  Buyer lost → Marked Lead Lost with reason
        |
        ↓
[6. Site Visit]
  Calendar slot auto-booked on agent calendar
  Buyer receives Google Calendar invite + WhatsApp confirmation
  Day-of reminder sent automatically
  Post-visit: AI feedback call placed
        |
        ↓
[7. Quotation]
  Quotation auto-generated from CRM data
  Sent to buyer via email + WhatsApp
  Discount requests → Manager approval required
  Multiple quotation versions tracked
        |
        ↓
[8. Booking]
  Booking Form auto-populated
  KYC documents processed via Document Intelligence
  Payment plan selected → Payment schedule generated
  Booking confirmation → Human approval before dispatch
        |
        ↓
[9. Payment Journey]
  Automated reminders at T-7, T-3, T-0 days
  Overdue: escalation call + manager alert
  Receipts captured and CRM updated
        |
        ↓
[10. Post-Booking Support]
  Customer queries via portal or WhatsApp
  Auto-categorized and assigned with SLA tracking
  Escalation triggered on SLA breach
        |
        ↓
[11. Learning & Memory Update]
  Full interaction arc stored in long-term memory
  Win probability model updated
  Campaign ROI metrics updated
  Agent performance metrics updated
```

---

## 10. Voice AI Agent — How It Works

The Voice AI is the most visible and differentiating capability of NEXUS. It enables the system to conduct real, human-quality qualification conversations with buyers — instantly and at scale.

**Technology:**

| Component | Technology | Role |
|---|---|---|
| Voice Pipeline Orchestration | Pipecat | Manages the real-time audio pipeline end-to-end |
| Speech-to-Text (STT) | Deepgram | Converts buyer speech to text with <300ms latency |
| Reasoning & Response Generation | LangGraph + Claude / GPT-4o | Generates contextual, intelligent responses |
| Text-to-Speech (TTS) | ElevenLabs | Converts AI response to natural-sounding voice |
| Full Round-Trip Target | — | Under 800ms (below threshold of perceptible pause) |

**What the Voice Agent Does During a Qualification Call:**

1. Introduces the project and the company
2. Confirms the buyer's inquiry and the property they are interested in
3. Qualifies: budget range, configuration preference, preferred location, possession timeline, financing status
4. Retrieves top-3 matching properties from the listing database in real time
5. Presents the shortlist with a tailored pitch per property
6. Handles common objections (price, possession timeline, builder reputation) using RAG-retrieved scripts
7. Offers to schedule a site visit if the buyer is interested
8. Books the site visit on the agent's calendar if agreed
9. Wraps up with a summary and confirms follow-up actions

**Fallback Logic:**
- No answer on call → WhatsApp message with brochure link → retry call scheduled
- Mid-call ambiguity or sensitive request → escalated to human agent in real time
- Price concession request → call noted, buyer informed manager will follow up → routed to Human-in-the-Loop dashboard

---

## 11. System Architecture Overview

NEXUS is built on a seven-layer governed architecture. The critical design invariant is **Layer 5 — the Governance Engine**: no proposed action reaches a customer or enterprise system without passing through it.

```
┌─────────────────────────────────────────────────────────────┐
│  L1 — INPUT LAYER                                           │
│  Webhook (Portals) | Web Form | Inbound Call | WhatsApp     │
│  → Normalize to unified Lead object                         │
├─────────────────────────────────────────────────────────────┤
│  L2 — REASONING LAYER (LangGraph)                           │
│  Multi-step planner: Reason → Act → Observe → Repeat        │
│  Decomposes goals into executable sub-tasks                  │
├─────────────────────────────────────────────────────────────┤
│  L3 — MEMORY LAYER (MongoDB)                                │
│  Session Memory: current conversation context               │
│  Long-Term Memory: all prior interactions per contact        │
├─────────────────────────────────────────────────────────────┤
│  L4 — KNOWLEDGE LAYER (RAG + Qdrant)                        │
│  Property listings | Pricing sheets | FAQs                  │
│  Objection scripts | RERA documentation | Brochures          │
├─────────────────────────────────────────────────────────────┤
│  L5 — GOVERNANCE LAYER ◄── CRITICAL INVARIANT               │
│  DNC Check | RERA Disclosure | Consent | Budget Authority    │
│  Allows / Blocks / Escalates every proposed action           │
├─────────────────────────────────────────────────────────────┤
│  L6 — INTEGRATION LAYER (MCP Tool Registry)                 │
│  CRM DB | Email | WhatsApp | Calendar | Listing DB           │
│  Document Store | Payment Gateway (read-only)                │
├─────────────────────────────────────────────────────────────┤
│  L7 — RESPONSE & LEARNING LAYER                             │
│  Voice / Text response to customer                          │
│  Memory updated | Follow-up tasks scheduled                  │
│  Dashboard insights surfaced                                 │
└─────────────────────────────────────────────────────────────┘
```

---

## 12. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Frontend | React.js + Tailwind CSS | CRM Dashboard, Pipeline Kanban, Analytics |
| Frontend | React Flow | Visual deal pipeline with drag-and-drop stages |
| Frontend | Recharts / Chart.js | Analytics charts and revenue forecasts |
| Frontend | Socket.IO (client) | Real-time live call status on dashboard |
| Backend | FastAPI (Python 3.11) | REST API, webhook endpoints, async task dispatch |
| Backend | Celery + Redis | Follow-up scheduler, background task queue |
| Agent Runtime | LangGraph | Multi-step stateful agent reasoning graph |
| Agent Runtime | LangChain | Tool wrappers, prompt templates, chain utilities |
| LLM | Claude Sonnet / GPT-4o | Reasoning, conversation, summarization |
| Voice AI | Pipecat | Real-time voice pipeline orchestration |
| Voice AI | Deepgram | Streaming Speech-to-Text (<300ms latency) |
| Voice AI | ElevenLabs | Text-to-Speech synthesis (configurable persona) |
| Memory DB | MongoDB Atlas | Session memory, long-term contact history, CRM records |
| Vector DB | Qdrant | Property and buyer profile semantic search embeddings |
| Cache | Redis | Session cache, rate limiting, Celery broker |
| Tool Integration | MCP (Model Context Protocol) | Standardized tool registry for Email, Calendar, WhatsApp |
| Observability | Langfuse | LLM tracing, agent step logging, cost tracking |
| Deployment | Docker + Docker Compose | Containerized microservices |
| CI/CD | GitHub Actions | Automated testing and deployment pipeline |

**External Integrations:**
- Property Portals: 99acres, MagicBricks, Housing.com (webhook/API for lead ingestion)
- WhatsApp Business API: Meta Cloud API for automated messaging
- Google Calendar / Outlook: Calendar MCP for site visit scheduling
- Email: SMTP / SendGrid for templated follow-up emails
- Google Maps API: Property location embedding in buyer communications

---

## 13. What NEXUS Does NOT Do (Scope Boundaries)

To maintain a clear and achievable project scope, the following are explicitly out of scope:

| Out of Scope | Reason |
|---|---|
| In-person site visits by agents | NEXUS handles scheduling; the physical visit remains human |
| Legal document signing | Requires explicit human action; NEXUS only routes for approval |
| Financial transactions (payments) | Payment gateway integration is read-only; actual payments processed externally |
| Commercial real estate (CRE) | Initial scope is residential real estate; CRE is a future phase |
| DigiLocker / Aadhaar API for KYC verification | Planned as future scope |
| Multi-language voice (beyond Hindi/English) | Phase 1 targets Hindi and English only |

---

## 14. Success Metrics & Expected Outcomes

| Metric | Current (Industry Avg.) | NEXUS Target |
|---|---|---|
| Lead response time | 48–72 hours | Under 60 seconds |
| Outreach capacity | 40–50 calls/day per agent | Equivalent of 15–20 agents per instance |
| CRM record completeness | ~30% | >95% |
| Lead qualification accuracy | Variable / manual | >85% (validated on call transcripts) |
| RAG property match precision | N/A | >90% top-3 precision |
| Voice round-trip latency | N/A | <800ms |
| Governance compliance rate | Discretionary | 100% on hard rules (zero DNC violations) |
| Lead-to-site-visit conversion | Industry avg ~15% | Target improvement of 30–40% |
| Campaign attribution completeness | Partial / informal | 100% of leads attributed to child campaign |

---

## 15. Team Responsibilities

| Member | Primary Responsibility |
|---|---|
| **Umesh Phulare** | Agent Runtime (LangGraph), Governance Engine, System Architecture |
| **Ved Sawant** | Voice Pipeline (Pipecat, Deepgram, ElevenLabs), MCP Integrations |
| **Pranay Bhere** | Frontend Dashboard (React), Pipeline Kanban, Analytics UI |
| **Vinay Patil** | Database Design (MongoDB, Qdrant), RAG Pipeline, Document Intelligence |

---

*NEXUS Vision Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
