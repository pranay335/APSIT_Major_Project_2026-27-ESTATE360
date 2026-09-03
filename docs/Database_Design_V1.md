# NEXUS — Database Design Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-05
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

1. [Purpose & Scope](#1-purpose--scope)
2. [Database Technology Choices](#2-database-technology-choices)
3. [Entity-Relationship Diagram (Textual)](#3-entity-relationship-diagram-textual)
4. [Entity Schemas (MongoDB)](#4-entity-schemas-mongodb)
5. [Embedding vs. Referencing Decisions](#5-embedding-vs-referencing-decisions)
6. [Vector Database Collection Design (Qdrant)](#6-vector-database-collection-design-qdrant)
7. [Indexing Strategy](#7-indexing-strategy)
8. [Caching Strategy](#8-caching-strategy)
9. [Data Retention & Deletion](#9-data-retention--deletion)

---

## 1. Purpose & Scope

This document is the single source of truth for every entity, field, and relationship in NEXUS. It implements the data model implied by the SRS (D-02) functional requirements and the Memory/Knowledge separation principle established in the Vision Document V2 Section 8.2 and Section 21.

Scope covers all entities needed for the MVP (lead-to-site-visit) plus the P1/P2 entities (Quotation, Booking, Payment, CP, Support Ticket) at full schema depth, since a wrong schema is expensive to fix later even for a feature built in a later sprint (per Rulebook D-05 rationale).

---

## 2. Database Technology Choices

| Store | Technology | Used For |
|---|---|---|
| Document store | MongoDB Atlas | All structured business entities (Lead, Deal, Site Visit, Quotation, Booking, Payment, CP, Support Ticket, Audit Log, User) |
| Vector store | Qdrant | Property unit embeddings, buyer preference embeddings, RAG document chunks (objection scripts, FAQs, RERA templates) |
| Cache/broker | Redis | Session cache, rate-limit counters, Celery task queue, event bus (Redis Streams) — no business entities live here permanently |

**Why MongoDB over a relational database:** The Customer State object (VD §8.2) is heterogeneous and evolves per interaction — objections, pending tasks, and communication preferences do not fit a fixed relational shape without excessive joins or sparse columns. A document model lets each Lead carry a nested, evolving state object naturally. This is a locked decision per the HLD (D-04).

---

## 3. Entity-Relationship Diagram (Textual)

```
Campaign (Parent) 1───* Campaign (Child)
                              │
                              │ 1
                              │
                              * 
                        Pre-Lead *───1 Lead 1───* Deal
                                                    │
                                                    ├──1───* SiteVisit
                                                    ├──1───* Quotation
                                                    ├──1───1 Booking ───1───* PaymentInstallment
                                                    └──1───* SupportTicket

PropertyProject 1───* PropertyUnit ───(referenced by)──── Deal, Quotation, SiteVisit

ChannelPartner 1───* Lead (via referredByCpId)
ChannelPartner 1───* Commission

User (staff) 1───* Lead (via assignedAgentId)
User (staff) 1───* SiteVisit (via assignedAgentId)

Lead 1───* CallRecord
Lead 1───* GovernanceAuditLog (via subjectLeadId)

GovernanceAuditLog *───1 User (approver, nullable)
```

---

## 4. Entity Schemas (MongoDB)

Notation: field name, type, required?, notes. `ObjectId` refers to MongoDB's native ID type unless otherwise stated.

### 4.1 Campaign (Parent & Child, single collection with `type` discriminator)

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `type` | enum(`parent`, `child`) | Yes | |
| `parentId` | ObjectId (ref: Campaign) | Required if `type=child` | Null for parent campaigns |
| `name` | string | Yes | e.g., "Instagram Ads" |
| `sourceType` | enum(`digital`, `portal`, `offline`, `referral`) | Yes | |
| `startDate` | date | Yes | |
| `endDate` | date | No | |
| `budget` | decimal | No | |
| `expectedLeadsTarget` | integer | No | |
| `createdAt` / `updatedAt` | date | Yes | |

### 4.2 Lead

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `name` | string | Yes | |
| `phone` | string (E.164) | Yes | De-dup key (Section 5, FR-LEAD-001) |
| `email` | string | No | Secondary de-dup key |
| `coApplicant` | object `{name, phone, relation}` | No | VD V2 §5.6 |
| `projectOfInterest` | ObjectId (ref: PropertyProject) | No | |
| `configPreference` | array of enum(`1BHK`,`2BHK`,`3BHK`,`Villa`,`Studio`) | No | |
| `budgetRange` | object `{min: decimal, max: decimal}` | No | |
| `locationPreference` | string | No | Micro-market / area |
| `possessionTimeline` | string | No | Free text or enum bucket |
| `extractionConfidence` | object per-field confidence scores | No | FR-LEAD-004 |
| `customerState` | embedded object — see 4.2.1 | Yes | |
| `leadScore` | integer (0–100) | Yes | Default 0, recomputed per FR-LEAD-006 |
| `winProbability` | integer (0–100) | No | Recomputed per FR-LEAD-007 |
| `assignedAgentId` | ObjectId (ref: User) | No | |
| `referredByCpId` | ObjectId (ref: ChannelPartner) | No | Null for direct leads |
| `consent` | embedded object — see 4.2.2 | Yes | |
| `campaignId` | ObjectId (ref: Campaign, type=child) | Yes | FR-CAM-003 |
| `createdAt` / `updatedAt` | date | Yes | |
| `deletedAt` | date (nullable) | No | Soft-delete marker for DPDP erasure (Section 9) |

#### 4.2.1 `customerState` (embedded)

| Field | Type | Notes |
|---|---|---|
| `stage` | enum(`New`,`AttemptedContact`,`Connected`,`Qualified`,`SiteVisitScheduled`,`SiteVisitDone`,`Negotiation`,`Booked`,`Registered`,`Lost`) | |
| `intent` | string | AI-summarized stated intent |
| `objections` | array of `{ text, raisedAt, resolved: bool }` | |
| `pendingTasks` | array of string | e.g., "awaiting quotation" |
| `preferredChannel` | enum(`call`,`whatsapp`,`email`) | |
| `bestTimeToContact` | string | Free text |
| `lastInteractionAt` | date | Used for stall detection, FR-AGT-005 |
| `memorySummary` | string | AI-generated running summary (VD V1 §8.2 concept, retained) |
| `lostReason` | string | Set only if `stage=Lost` |

#### 4.2.2 `consent` (embedded)

| Field | Type | Notes |
|---|---|---|
| `call` | object `{granted: bool, capturedAt: date, method: string}` | |
| `whatsapp` | object `{granted: bool, capturedAt: date, method: string}` | |
| `email` | object `{granted: bool, capturedAt: date, method: string}` | |
| `withdrawnChannels` | array of `{channel, withdrawnAt}` | FR-GOV-013 |

### 4.3 Pre-Lead

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `channel` | enum(`portal`,`webform`,`call`,`whatsapp`,`walkin`,`cp_referral`) | Yes | |
| `campaignId` | ObjectId (ref: Campaign, type=child) | Yes | |
| `contactedAt` | date | Yes | |
| `rawInquiry` | string | No | Original message/content |
| `disposition` | enum(`first_contact`,`repeat_contact`,`reengagement`) | Yes | |
| `createdAt` | date | Yes | |

### 4.4 Deal

Created when a Lead reaches "Qualified" (per VD V2 §5.3).

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `unitsOfInterest` | array of ObjectId (ref: PropertyUnit) | No | |
| `dealValue` | decimal | No | Used for FR-GOV-008 ₹1 Cr gate |
| `stage` | enum (mirrors Lead.customerState.stage from Qualified onward) | Yes | |
| `winProbability` | integer (0–100) | No | |
| `stalledSince` | date (nullable) | No | Set when FR-AGT-005 condition is detected |
| `createdAt` / `updatedAt` | date | Yes | |

### 4.5 PropertyProject / PropertyUnit

**PropertyProject**

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `name` | string | Yes | |
| `location` | string | Yes | |
| `reraRegistrationNumber` | string | Yes | Required for RERA disclosure content (FR-GOV-004) |
| `possessionDate` | date | No | |

**PropertyUnit**

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `projectId` | ObjectId (ref: PropertyProject) | Yes | |
| `tower` | string | No | |
| `floor` | integer | No | |
| `unitNumber` | string | Yes | |
| `carpetArea` | decimal | Yes | sq. ft. |
| `facing` | string | No | |
| `configuration` | enum(`1BHK`,`2BHK`,`3BHK`,`Villa`,`Studio`) | Yes | |
| `basePrice` | decimal | Yes | Current effective price |
| `priceHistory` | array of `{price, effectiveFrom, effectiveTo}` | Yes | FR-INV-004 |
| `availabilityStatus` | enum(`Available`,`Booked`,`Reserved`,`OnHold`) | Yes | FR-INV-002 |
| `amenities` | array of string | No | |
| `vectorId` | string | No | Reference to the Qdrant point ID (Section 6) |
| `updatedAt` | date | Yes | |

### 4.6 SiteVisit

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `dealId` | ObjectId (ref: Deal) | Yes | |
| `unitId` | ObjectId (ref: PropertyUnit) | No | |
| `scheduledAt` | date | Yes | |
| `assignedAgentId` | ObjectId (ref: User) | Yes | |
| `attended` | boolean (nullable until visit time passes) | Yes | |
| `feedback` | object `{sentiment, objectionsRaised, interestLevel}` | No | Captured post-visit |
| `followUpActionTriggered` | string | No | |
| `createdAt` / `updatedAt` | date | Yes | |

### 4.7 Quotation

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `dealId` | ObjectId (ref: Deal) | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `unitId` | ObjectId (ref: PropertyUnit) | Yes | |
| `basePrice` | decimal | Yes | |
| `charges` | object `{gst, registration, parking, amenity}` | Yes | |
| `discountApplied` | decimal (default 0) | No | |
| `approvalRef` | ObjectId (ref: GovernanceAuditLog), nullable | No | Set if discount required approval |
| `version` | integer | Yes | Incremented per re-quote (FR-QUO-002) |
| `status` | enum(`Draft`,`Sent`,`Accepted`,`Expired`) | Yes | |
| `sentAt` | date | No | |
| `buyerResponse` | string | No | |

### 4.8 Booking / PaymentInstallment

**Booking**

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `dealId` | ObjectId (ref: Deal) | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `unitId` | ObjectId (ref: PropertyUnit) | Yes | |
| `kycDocuments` | array of ObjectId (ref: DocumentRecord) | No | |
| `paymentPlanType` | enum(`CLP`,`DownPayment`,`Flexi`) | Yes | |
| `bookingAmountPaid` | decimal | Yes | |
| `dispatchConfirmedBy` | ObjectId (ref: User), nullable | Yes | HITL gate, FR-PAY-007 |
| `createdAt` | date | Yes | |

**PaymentInstallment**

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `bookingId` | ObjectId (ref: Booking) | Yes | |
| `installmentNumber` | integer | Yes | |
| `dueDate` | date | Yes | |
| `amountDue` | decimal | Yes | |
| `triggerEvent` | string (nullable) | No | For CLP milestone-linked installments |
| `status` | enum(`Upcoming`,`Due`,`Paid`,`Overdue`) | Yes | |
| `paidAt` | date (nullable) | No | |
| `receiptRef` | string (nullable) | No | |

### 4.9 ChannelPartner / Commission

**ChannelPartner**

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `name` | string | Yes | |
| `company` | string | No | |
| `reraRegistrationNumber` | string | Yes | |
| `contact` | object `{phone, email}` | Yes | |
| `bankDetails` | object (encrypted at rest) | Yes | NFR-SEC-001 |
| `pan` | string (encrypted at rest) | Yes | |
| `status` | enum(`Pending`,`Registered`,`Active`,`Inactive`,`Blacklisted`) | Yes | |
| `commissionRate` | decimal (percentage or flat) | No | |
| `createdAt` | date | Yes | |

**Commission**

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `cpId` | ObjectId (ref: ChannelPartner) | Yes | |
| `dealId` | ObjectId (ref: Deal) | Yes | |
| `amount` | decimal | Yes | |
| `status` | enum(`Calculated`,`PendingApproval`,`Approved`,`Disbursed`) | Yes | |
| `approvedBy` | ObjectId (ref: User), nullable | No | |
| `fraudFlag` | boolean (default false) | No | FR-CP-003 |

### 4.10 SupportTicket

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `bookingId` | ObjectId (ref: Booking), nullable | No | |
| `queryType` | enum(`Construction`,`Possession`,`Documentation`,`Payment`,`Complaint`,`General`) | Yes | |
| `description` | string | Yes | |
| `priority` | enum(`Low`,`Medium`,`High`,`Urgent`) | Yes | |
| `assignedAgentId` | ObjectId (ref: User) | No | |
| `status` | enum(`Open`,`InProgress`,`Resolved`,`Escalated`) | Yes | |
| `slaDueDate` | date | Yes | |
| `resolvedAt` | date (nullable) | No | |
| `resolutionNotes` | string | No | |

### 4.11 GovernanceAuditLog

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `actionType` | string | Yes | e.g., "outbound_call", "quotation_dispatch" |
| `proposedBy` | string | Yes | Agent name or "system" |
| `subjectLeadId` | ObjectId (ref: Lead), nullable | No | |
| `subjectDealId` | ObjectId (ref: Deal), nullable | No | |
| `rulesChecked` | array of `{rule, result, reason}` | Yes | |
| `decision` | enum(`Allowed`,`Blocked`,`Escalated`) | Yes | |
| `humanApprovalRequired` | boolean | Yes | |
| `approverId` | ObjectId (ref: User), nullable | No | |
| `approvalDecision` | string, nullable | No | |
| `timestamp` | date | Yes | Immutable — no update path (FR-GOV-010) |

**Immutability note:** this collection has no application-layer update or delete endpoint. If a correction is ever needed, a new compensating entry is written, never an edit to history — this is what makes NFR-SEC/FR-GOV-010 enforceable at the data-access layer, not just by convention.

### 4.12 CallRecord

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `leadId` | ObjectId (ref: Lead) | Yes | |
| `direction` | enum(`outbound`,`inbound`) | Yes | |
| `startedAt` / `endedAt` | date | Yes | |
| `recordingRef` | string | No | Object storage pointer; 90-day retention (NFR-SEC-004) |
| `transcript` | string | No | |
| `disclosureConfirmed` | boolean | Yes | Automated transcript scan result, FR-GOV-003 |
| `reraDisclosureConfirmed` | boolean | Yes | |
| `extractedFields` | object | No | Budget, config, timeline, etc. |
| `sentiment` | string | No | |
| `outcome` | string | No | e.g., "site_visit_agreed", "no_answer" |
| `qaSampled` | boolean (default false) | No | FR-GOV-011 |
| `qaResult` | object `{pass: bool, reviewedBy, notes}` | No | |

### 4.13 User

| Field | Type | Required | Notes |
|---|---|---|---|
| `_id` | ObjectId | Yes | |
| `name` | string | Yes | |
| `email` | string | Yes | Unique |
| `role` | enum(`SalesAgent`,`SalesManager`,`ComplianceOfficer`,`Admin`) | Yes | NFR-SEC-003 |
| `passwordHash` | string | Yes | |
| `createdAt` | date | Yes | |

---

## 5. Embedding vs. Referencing Decisions

| Relationship | Decision | Rationale |
|---|---|---|
| Lead ↔ Customer State | **Embed** | Read-heavy, always accessed together, no independent lifecycle |
| Lead ↔ Consent | **Embed** | Same as above; small, bounded size |
| Lead ↔ Pre-Lead | **Reference** | Pre-Leads have independent creation timestamps and unbounded growth (one Lead can accumulate many); embedding would violate MongoDB's document size practicality and make de-dup queries awkward |
| Deal ↔ Site Visit / Quotation | **Reference** | Both have independent lifecycles, are queried directly (e.g., "all site visits today"), and can be numerous per Deal |
| PropertyUnit ↔ Price History | **Embed (bounded array)** | Small, always read together with the unit; not independently queried across units at scale for this project |
| Booking ↔ Payment Installments | **Reference** | Independently queried by the Scheduler Service per due date across all bookings — embedding would prevent efficient cross-booking queries |
| GovernanceAuditLog ↔ Lead/Deal | **Reference** | Audit log is written far more often than Lead/Deal documents and must never risk bloating or being edited as a side effect of updating its parent |

---

## 6. Vector Database Collection Design (Qdrant)

| Collection | Vector Source | Payload Fields | Used By |
|---|---|---|---|
| `property_units` | Embedding of unit's structured attributes (configuration, price, location, amenities) + free-text description | `unitId`, `projectId`, `availabilityStatus`, `basePrice`, `configuration` | Property Matching Agent (FR-INV-006) |
| `buyer_preferences` | Embedding of a Lead's stated preferences (budget, config, location, timeline, free-text objections) | `leadId`, `lastUpdatedAt` | Proactive match alerting (FR-INV-007) |
| `objection_scripts` | Embedding of RAG-ingested objection-handling scripts | `objectionCategory`, `sourceDocId` | Qualification Agent (RAG retrieval during live call) |
| `rera_compliance_docs` | Embedding of RERA-compliant template clauses | `projectId`, `clauseType` | Document Intelligence (P2), Governance Service (RERA disclosure content lookup) |
| `faqs` | Embedding of FAQ entries | `category` | Qualification Agent, Support Portal (P2) |

**Payload filtering:** every retrieval query applies a payload filter (e.g., `availabilityStatus = "Available"`) *before* similarity ranking, so the top-3 result set (FR-INV-006) never surfaces a Booked or Reserved unit even if it is semantically closer.

**Re-embedding trigger:** `property_units` vectors are regenerated whenever a unit's structured attributes change (price revision, availability change); `buyer_preferences` vectors are regenerated after any Lead field update that touches budget/config/location/timeline.

---

## 7. Indexing Strategy

| Collection | Index | Purpose |
|---|---|---|
| Lead | `{phone: 1}` (unique-ish, application-enforced dedup) | FR-LEAD-001 de-dup lookup |
| Lead | `{email: 1}` | Secondary de-dup lookup |
| Lead | `{"customerState.lastInteractionAt": 1}` | Stall detection sweep (FR-AGT-005) |
| Lead | `{campaignId: 1}` | Campaign analytics aggregation (FR-CAM-006) |
| Pre-Lead | `{leadId: 1, contactedAt: -1}` | Fetch a Lead's contact history in order |
| Deal | `{stage: 1}` | Pipeline dashboard grouping (FR-DASH-001) |
| Deal | `{dealValue: -1, stage: 1}` | High-value gate query (FR-GOV-008) |
| SiteVisit | `{scheduledAt: 1, assignedAgentId: 1}` | Calendar conflict checks, daily agent schedule |
| PaymentInstallment | `{dueDate: 1, status: 1}` | Scheduler's reminder sweep (FR-PAY-002–006) |
| GovernanceAuditLog | `{timestamp: -1}` | Chronological audit review (UC-15) |
| GovernanceAuditLog | `{subjectLeadId: 1}` | Per-lead audit trail lookup |
| CallRecord | `{leadId: 1, startedAt: -1}` | Call history per lead |
| CallRecord | `{qaSampled: 1, startedAt: -1}` | Weekly QA sampling query (FR-GOV-011) |

---

## 8. Caching Strategy

| What | Cache Location | TTL | Rationale |
|---|---|---|---|
| Active call session state | Redis | Duration of call | Voice Service needs sub-second read/write during a live call; MongoDB round-trip latency is not acceptable mid-conversation |
| DNC registry lookup result | Redis | 24 hours | DNC status changes infrequently; avoids re-hitting an external/mock registry on every call attempt |
| Campaign attribution mapping (source → child campaign) | Redis | 1 hour, invalidated on campaign edit | Read on every inbound lead; rarely changes |
| Dashboard aggregate stats (pipeline counts, campaign ROI) | Redis | 15 minutes | Matches FR-CAM-006's "refreshed at least every 15 minutes" requirement — avoids recomputing aggregates on every dashboard load |
| DLT template registry | Redis | 1 hour | Checked on every outbound WhatsApp/SMS send (FR-GOV-012) |

No business entity is cache-only; Redis never becomes the system of record for anything in Sections 4–6.

---

## 9. Data Retention & Deletion

Directly implements DPDP Act requirements from Vision Document V2 Section 14.4 and SRS NFR-COMP-003/004:

| Data | Retention | Deletion Mechanism |
|---|---|---|
| Lead PII | 3 years post-lead-closure (`stage = Lost` or `Registered` + 3 years) | Scheduled job soft-deletes (`deletedAt` set) then hard-anonymizes name/phone/email fields, retaining only aggregate/statistical fields |
| Right-to-erasure request | Fulfilled within 30 days | Sets `deletedAt` immediately, anonymization job runs within the 30-day window |
| KYC documents | Per legal/regulatory requirement (longer than general PII) | Stored in a separate encrypted document store, not deleted on the same schedule as Lead PII |
| Call recordings | 90 days, then archived | Moved from hot object storage to archival tier; not deleted (compliance retention per VD §16.3) |
| GovernanceAuditLog | Never deleted | Audit integrity requires permanent retention regardless of the associated Lead's erasure — the log entry is anonymized (Lead reference nulled) rather than removed, preserving the compliance record |

---

*NEXUS Database Design Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
