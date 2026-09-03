# NEXUS — API Specification

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-06
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), SRS V1.0, System Architecture V1.0, Database Design V1.0
**Project:** NEXUS — Autonomous AI-Powered Real Estate CRM
**Group No.** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Academic Year:** 2025–2026
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

1. [Conventions](#1-conventions)
2. [Authentication](#2-authentication)
3. [Auth Endpoints](#3-auth-endpoints)
4. [Lead & Pre-Lead Endpoints](#4-lead--pre-lead-endpoints)
5. [Campaign Endpoints](#5-campaign-endpoints)
6. [Deal Endpoints](#6-deal-endpoints)
7. [Property Inventory Endpoints](#7-property-inventory-endpoints)
8. [Site Visit Endpoints](#8-site-visit-endpoints)
9. [Quotation Endpoints](#9-quotation-endpoints)
10. [Booking & Payment Endpoints](#10-booking--payment-endpoints)
11. [Channel Partner Endpoints](#11-channel-partner-endpoints)
12. [Support Ticket Endpoints](#12-support-ticket-endpoints)
13. [Analytics Endpoints](#13-analytics-endpoints)
14. [Governance Endpoints](#14-governance-endpoints)
15. [WebSocket / Real-Time Events](#15-websocket--real-time-events)
16. [Inbound Webhooks](#16-inbound-webhooks)

---

## 1. Conventions

- Base path: `/api/v1/` (per Project Rulebook §5.5)
- Resources are plural nouns, kebab-case: `/site-visits`, `/channel-partners`
- HTTP methods carry the verb, never the URL: `POST /leads`, not `/create-lead`
- All request/response bodies are JSON
- All timestamps are ISO-8601 UTC
- Standard error shape:
```json
{ "error": { "code": "string", "message": "human-readable reason", "details": {} } }
```
- Every list endpoint supports `?page=`, `?pageSize=` (default 20, max 100), and returns `{ "items": [...], "total": N, "page": N }`
- A `governance_blocked` (HTTP 423 Locked) response is used specifically when an action was intercepted by the Governance Layer (Section 14) rather than a generic 4xx, so the frontend can render a distinct "blocked by policy" state per NFR-USE-002.

---

## 2. Authentication

- **Staff users** (Sales Agent, Sales Manager, Compliance Officer, Admin): JWT bearer token, issued via `/auth/login`, role embedded in claims for RBAC (NFR-SEC-003).
- **Channel Partners**: separate JWT issuance scoped to CP-only endpoints; a CP token cannot access staff endpoints and vice versa.
- **Inbound webhooks** (Section 16): authenticated via a shared secret/HMAC signature header, not JWT.
- All endpoints require `Authorization: Bearer <token>` unless explicitly marked **Public** or **Webhook**.

---

## 3. Auth Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/login` | Public | Body: `{email, password}` → `{token, role, expiresAt}` |
| POST | `/auth/logout` | Bearer | Invalidates the current token (server-side denylist) |
| GET | `/auth/me` | Bearer | Returns current user's profile and role |
| POST | `/auth/cp/register` | Public | CP self-registration (FR-CP-001); creates CP in `Pending` status |
| POST | `/auth/cp/login` | Public | Body: `{email, password}` → CP-scoped token |

---

## 4. Lead & Pre-Lead Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/leads` | Bearer (Agent/Admin) or Webhook | Creates a Lead + initial Pre-Lead, running de-dup (FR-LEAD-001/002). If a match is found, creates only a Pre-Lead against the existing Lead and returns `{ leadId, deduplicated: true }`. |
| GET | `/leads` | Bearer | List leads. Filters: `?stage=`, `?campaignId=`, `?assignedAgentId=` |
| GET | `/leads/{leadId}` | Bearer | Full Lead record including embedded `customerState` and `consent` |
| PATCH | `/leads/{leadId}` | Bearer | Partial update (e.g., manual field correction after low-confidence extraction) |
| GET | `/leads/{leadId}/pre-leads` | Bearer | List all Pre-Lead touchpoints for a Lead, ordered by `contactedAt desc` |
| POST | `/leads/{leadId}/pre-leads` | Bearer | Manually log an additional touchpoint (e.g., walk-in logged by staff) |
| PATCH | `/leads/{leadId}/consent` | Bearer | Update per-channel consent; a `withdraw` action here triggers `consent.withdrawn` event (FR-GOV-013) |
| GET | `/leads/{leadId}/calls` | Bearer | List CallRecords for a Lead |
| GET | `/leads/{leadId}/audit-log` | Bearer (Compliance/Manager) | Governance decisions concerning this Lead |

**Sample — `GET /leads/{leadId}` response (abridged):**
```json
{
  "id": "665f...",
  "name": "Ravi Sharma",
  "phone": "+91987...",
  "customerState": {
    "stage": "Qualified",
    "intent": "Looking for 2BHK, ready to move within 6 months",
    "objections": [{"text": "price slightly above budget", "raisedAt": "2026-08-20T10:00:00Z", "resolved": false}],
    "leadScore": 78,
    "winProbability": 55
  },
  "consent": { "call": {"granted": true}, "whatsapp": {"granted": true}, "email": {"granted": false} }
}
```

---

## 5. Campaign Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/campaigns` | Bearer (Admin) | Create Parent or Child campaign (FR-CAM-001/002) |
| GET | `/campaigns` | Bearer | List campaigns; `?type=parent\|child`, `?parentId=` |
| GET | `/campaigns/{id}` | Bearer | Campaign detail |
| PATCH | `/campaigns/{id}` | Bearer (Admin) | Update campaign fields |
| GET | `/campaigns/{id}/performance` | Bearer | Leads generated, qualification rate, site visits, bookings, CPL (FR-CAM-006) |
| POST | `/campaigns/utm-mapping` | Bearer (Admin) | Configure UTM parameter → Child Campaign mapping (FR-CAM-005) |

---

## 6. Deal Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/deals` | Bearer | List deals; `?stage=`, `?minValue=` |
| GET | `/deals/{dealId}` | Bearer | Deal detail including linked Site Visits, Quotations |
| PATCH | `/deals/{dealId}/stage` | Bearer or Agent Runtime (internal) | Stage transition; triggers `deal.stage_changed` event; a transition into `Negotiation` with `dealValue > 1,00,00,000` triggers the Governance high-value gate (FR-GOV-008) and the response will be `423 governance_blocked` pending manager review if a concession action was bundled in the same request |
| GET | `/deals/stalled` | Bearer (Manager) | List deals flagged `stalledSince != null` (FR-AGT-005) |

---

## 7. Property Inventory Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/property-projects` | Bearer (Admin) | Create a project (with RERA number, per FR-GOV-004 dependency) |
| POST | `/property-units` | Bearer (Admin) | Create a unit (FR-INV-001) |
| GET | `/property-units` | Bearer | List/filter units; `?availabilityStatus=`, `?configuration=`, `?projectId=` |
| PATCH | `/property-units/{unitId}` | Bearer (Admin) | Update unit; price changes append to `priceHistory` (FR-INV-004), not overwrite |
| PATCH | `/property-units/{unitId}/availability` | Bearer or CRM Service (internal) | Set status; auto-invoked on `deal.stage_changed → Booked` (FR-INV-003) |
| POST | `/property-units/match` | Bearer or Agent Runtime (internal) | Body: `{leadId}` or `{preferences: {...}}` → top-3 matching Available units (FR-INV-006), backed by Qdrant query |

---

## 8. Site Visit Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/site-visits` | Bearer or Agent Runtime (internal) | Book a visit (FR-VIS-001); internally invokes Calendar MCP via the Governance-gated Tool Execution layer |
| GET | `/site-visits` | Bearer | List; `?date=`, `?assignedAgentId=`, `?leadId=` |
| GET | `/site-visits/{visitId}` | Bearer | Detail |
| PATCH | `/site-visits/{visitId}/attendance` | Bearer (Agent) | Mark attended/not-attended; not-attended by end of day auto-triggers re-scheduling outreach (FR-VIS-005) |
| PATCH | `/site-visits/{visitId}/feedback` | Bearer (Agent) or Agent Runtime | Log feedback fields |
| POST | `/site-visits/{visitId}/reschedule` | Bearer or Agent Runtime | Cancels old calendar entry, books new slot |

---

## 9. Quotation Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/quotations` | Bearer or Quotation Agent (internal) | Auto-generate from Deal/unit data (FR-QUO-001). If `discountApplied > 0`, response is `423 governance_blocked` and a `PendingApproval` entry is created instead of `status=Sent` |
| GET | `/quotations` | Bearer | List; `?dealId=`, `?status=` |
| GET | `/quotations/{id}` | Bearer | Detail, includes `version` history via `?includeHistory=true` |
| POST | `/quotations/{id}/approve` | Bearer (Manager) | Approves a discounted quotation, unblocking dispatch (FR-QUO-003) |
| POST | `/quotations/{id}/dispatch` | Bearer or Governance-approved automation | Sends via email + WhatsApp PDF |

---

## 10. Booking & Payment Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/bookings` | Bearer (Agent) | Create Booking Form (auto-populated fields); `dispatchConfirmedBy` remains null until explicit HITL confirmation (FR-PAY-007) |
| POST | `/bookings/{id}/confirm-dispatch` | Bearer (Manager/Agent) | Sets `dispatchConfirmedBy`; only after this does the booking confirmation get sent |
| GET | `/bookings/{id}/payment-schedule` | Bearer | Full installment list |
| PATCH | `/bookings/{id}/payments/{installmentId}` | Bearer (Agent) | Record a payment receipt manually (no live gateway integration, per Scope Boundaries) |
| GET | `/payments/overdue` | Bearer (Manager) | List all `Overdue` installments across bookings |

---

## 11. Channel Partner Endpoints

CP-scoped endpoints require a CP token (Section 2) and are automatically restricted to the authenticated CP's own data (NFR-SEC-003).

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/cp/me` | CP Bearer | Own profile and status |
| POST | `/cp/referrals` | CP Bearer | Submit a referral (FR-CP-002); creates a Lead tagged with the CP's ID |
| GET | `/cp/referrals` | CP Bearer | List own referred leads with current stage |
| GET | `/cp/site-visits` | CP Bearer | Site visits arranged for own referrals |
| GET | `/cp/commissions` | CP Bearer | Own commission earned/disbursed status |
| GET | `/channel-partners` | Bearer (Admin/Manager) | Staff-side list of all CPs |
| PATCH | `/channel-partners/{id}/status` | Bearer (Admin) | Approve/blacklist a CP |
| POST | `/channel-partners/{id}/commissions/{commissionId}/approve` | Bearer (Manager) | Approve commission release (FR-CP-005) |

---

## 12. Support Ticket Endpoints

*(P2 depth — included for schema completeness; not required for MVP build.)*

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/support-tickets` | Bearer or Public (buyer portal) | Buyer logs a query; auto-categorized on creation |
| GET | `/support-tickets` | Bearer | List; `?status=`, `?priority=` |
| PATCH | `/support-tickets/{id}` | Bearer (Agent) | Update status, add resolution notes |

---

## 13. Analytics Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/analytics/pipeline` | Bearer | Deals by stage, count/value, weighted forecast (FR-DASH-001) |
| GET | `/analytics/campaigns` | Bearer | Per-campaign leads, CPL, conversion (FR-DASH-003) |
| GET | `/analytics/outreach` | Bearer | Connect rate, disclosure compliance % (FR-DASH-004) |
| GET | `/analytics/call-qa` | Bearer (Manager) | Weekly QA pass/fail rate (FR-DASH-005) |
| GET | `/analytics/agents` | Bearer (Manager) | Per-agent calls/visits/deals |
| GET | `/analytics/cp` | Bearer (Manager) | Per-CP referral and conversion stats |

---

## 14. Governance Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/governance/audit-log` | Bearer (Compliance/Manager) | Full audit trail; `?decision=`, `?actionType=`, `?leadId=`, `?dateFrom=`, `?dateTo=` (UC-15) |
| GET | `/governance/pending-approvals` | Bearer (Manager) | Actions awaiting HITL decision (discounts, high-value deals, legal document dispatch) |
| POST | `/governance/pending-approvals/{id}/decide` | Bearer (Manager) | Body: `{decision: "approve"|"reject", notes}` |
| GET | `/governance/dnc-check` | Bearer or Agent Runtime (internal) | Query param `?phone=`; returns `{listed: bool}` — read-only check against the (mock, per PRD Q-2) DNC source |

---

## 15. WebSocket / Real-Time Events

Namespace: `/ws/dashboard` (Socket.IO). Client authenticates on connect with the same JWT used for REST.

| Event (server → client) | Payload | Triggers Dashboard Update |
|---|---|---|
| `deal.stage_changed` | `{dealId, fromStage, toStage}` | Pipeline Kanban view (FR-DASH-001) |
| `call.status_changed` | `{callId, leadId, status: "ringing"\|"connected"\|"qualifying"\|"wrapping_up"\|"ended"}` | Live call status widget (FR-DASH-002) |
| `governance.action_blocked` | `{actionType, leadId, reason}` | Pending approvals badge |
| `sitevisit.scheduled` \| `sitevisit.noshow` | Visit payload | Site visit calendar view |
| `payment.overdue` | `{bookingId, installmentId}` | Payments alert panel |

Reconnection: client falls back to a 30-second REST poll of `/analytics/pipeline` if the WebSocket drops, per Use Case UC-05 Exception E1.

---

## 16. Inbound Webhooks

Authenticated via `X-NEXUS-Signature` HMAC header (shared secret per source), not JWT.

| Method | Path | Source | Description |
|---|---|---|---|
| POST | `/webhooks/portal/{portalName}` | 99acres / MagicBricks / Housing.com | Inbound lead payload → mapped to `POST /leads` internally with `channel=portal` (FR-CAM-004) |
| POST | `/webhooks/whatsapp` | Meta Cloud API | Inbound WhatsApp message → either a new inquiry (creates Pre-Lead) or a reply to an in-flight sequence |
| POST | `/webhooks/telephony/call-status` | Telephony provider (Twilio/Exotel/Plivo — TBD per HLD Q-1) | Call status callbacks (ringing, answered, completed, failed) consumed by the Voice Service |
| POST | `/webhooks/webform` | Company website form | Inbound inquiry with UTM params (FR-CAM-005) |

**Validation rule:** any webhook payload failing signature verification is rejected with `401` and is never passed into the Lead ingestion pipeline — this is a security boundary, not a business rule, and is intentionally not governed by the Governance Layer (which governs outbound customer-facing actions, not inbound data validation).

---

*NEXUS API Specification v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
