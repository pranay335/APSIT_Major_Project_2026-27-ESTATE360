# NEXUS — UI/UX Design Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-08
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), Use Cases V1.0, API Specification V1.0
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
2. [Site Maps](#2-site-maps)
3. [Design System](#3-design-system)
4. [Wireframes by Screen](#4-wireframes-by-screen)
5. [User Flow Diagrams](#5-user-flow-diagrams)
6. [Responsive Design Rules](#6-responsive-design-rules)
7. [Real-Time Update Design](#7-real-time-update-design)

---

## 1. Purpose & Scope

This document defines every screen and interaction surface a human user of NEXUS touches, so that frontend implementation does not require ad-hoc design decisions mid-sprint. It covers the two portals required for the MVP (CRM Dashboard, CP Portal); the Buyer Support Portal is deferred (P2, per PRD Section 4) and is scoped only as a placeholder site map entry.

Wireframes are described structurally (layout, components, states) rather than as pixel-precise mockups, consistent with an academic-project-scale UI/UX document; visual mockups (Figma or equivalent) are a downstream design artifact this document sets requirements for, not a substitute for it.

---

## 2. Site Maps

### 2.1 CRM Dashboard (Staff — Agent/Manager/Compliance)

```
/login
/dashboard                      — Pipeline Kanban (default landing)
/leads                          — Lead list (table view, filterable)
/leads/:id                      — Lead detail (customer state, calls, timeline)
/deals/:id                      — Deal detail (linked site visits, quotations)
/site-visits                    — Calendar view of all scheduled visits
/campaigns                      — Campaign list + performance
/campaigns/:id                  — Campaign detail
/inventory                      — Property unit list/CRUD (Admin)
/quotations                     — Quotation list, pending approvals highlighted
/bookings                       — Booking list (P2 depth)
/channel-partners               — CP list (Admin/Manager)
/channel-partners/:id           — CP detail
/analytics                      — Analytics & Intelligence Dashboard (tabs per §8.12 view)
/governance/audit-log           — Governance Audit Log (Compliance/Manager)
/governance/approvals           — Pending HITL approvals queue
/call-qa                        — Call QA review queue (Manager)
/settings/users                 — User/role management (Admin)
```

### 2.2 CP Portal (Channel Partner — separate auth context)

```
/cp/login
/cp/register
/cp/dashboard                   — Own referrals summary
/cp/referrals                   — Own referral list
/cp/referrals/new               — Submit new referral form
/cp/site-visits                 — Own referred leads' scheduled visits
/cp/commissions                 — Commission earned/disbursed status
/cp/profile                     — Own profile, bank details (edit)
```

### 2.3 Buyer Support Portal (P2 — placeholder only)

```
/support/new-ticket             — [Deferred] Buyer submits a query
/support/tickets                — [Deferred] Buyer's own ticket status
```

Not designed to wireframe depth in this version; will be added in a UI/UX Design v2.0 if/when the Customer Support Portal (VD §8.10) is promoted from P2.

---

## 3. Design System

### 3.1 Color Palette (semantic, not decorative)

| Token | Use |
|---|---|
| `primary` | Navigation, primary actions (e.g., "Approve") |
| `success` | Booked/Won states, positive sentiment indicators |
| `warning` | Stalled deals, pending approvals, low-confidence extraction flags |
| `danger` | Governance-blocked actions, DNC/compliance failures, overdue payments |
| `neutral` | Default text, borders, disabled states |
| `info` | AI-generated content indicators (summaries, extracted fields) — visually distinct from human-entered data so a user always knows what the AI inferred vs. what a person typed |

**Rule:** any field or summary populated by AI extraction or generation is visually marked (e.g., a subtle icon or left-border accent using the `info` token), not presented identically to human-entered data — this is a usability implementation of the Vision Document's transparency principle (VD V2 §3, Principle 3: "Be Transparent — Always") extended from the buyer-facing voice disclosure to the staff-facing dashboard.

### 3.2 Typography

- One typeface family, two weights (regular, semibold) — sufficient for a dashboard-density UI without introducing a decorative type system.
- Type scale: display (page titles) → heading (section titles) → body (default) → caption (metadata, timestamps).

### 3.3 Spacing & Layout

- 8px base spacing unit, consistent with Tailwind CSS's default scale (per HLD stack choice) — avoids inventing a custom scale that fights the chosen CSS framework.
- Standard content max-width for detail pages (Lead detail, Deal detail) to prevent unreadable full-width text blocks on wide monitors.

### 3.4 Component Definitions

| Component | States | Used On |
|---|---|---|
| **Status Badge** | New, Attempted, Connected, Qualified, SiteVisitScheduled, SiteVisitDone, Negotiation, Booked, Registered, Lost — one color-coded badge style, label text changes | Lead list, Lead detail, Deal detail, Kanban cards |
| **Kanban Card** | Default, stalled (visually flagged per FR-AGT-005), governance-blocked-pending | `/dashboard` |
| **Governance Blocked Banner** | Shown inline wherever an action returns `423 governance_blocked` (API Spec §1) — always includes the human-readable reason, never just "action failed" | Any action-triggering UI (quotation dispatch, call trigger, stage change) |
| **Live Call Status Widget** | Ringing → Connected → Qualifying → Wrapping Up → Ended (mirrors WebSocket event states, API Spec §15) | `/dashboard`, `/leads/:id` |
| **Consent Toggle Group** | Per-channel (call/WhatsApp/email) toggle with granted/withdrawn/never-asked states | `/leads/:id` |
| **AI-Generated Content Marker** | Icon + tooltip ("AI-generated summary, last updated {timestamp}") | Customer State summary, call summaries, lead score explanation |
| **Approval Queue Item** | Pending, Approved, Rejected — with reviewer and timestamp once resolved | `/governance/approvals`, `/quotations` |
| **Table** | Default, loading (skeleton), empty state (with guidance text, not just a blank table) | All list views |
| **Modal / Drawer** | Used for quick actions (e.g., manually logging a Pre-Lead) without a full page navigation | Lead detail, Site Visit list |

---

## 4. Wireframes by Screen

Described structurally: region → contents → behavior.

### 4.1 `/dashboard` — Pipeline Kanban (Primary Landing Screen)

```
┌─────────────────────────────────────────────────────────────────┐
│ Top bar: Logo | Search leads | Notifications (approvals pending) │
├─────────┬─────────────────────────────────────────────┬─────────┤
│ Sidebar │  Kanban columns (one per customerState.stage) │ Live   │
│ Nav     │  New | Attempted | Connected | Qualified |    │ Call   │
│         │  SiteVisitScheduled | SiteVisitDone |         │ Status │
│         │  Negotiation | Booked                         │ Widget │
│         │                                                │ (§3.4) │
│         │  Each column: draggable Kanban cards           │        │
│         │  (React Flow, per HLD stack choice)             │        │
└─────────┴─────────────────────────────────────────────┴─────────┘
```

- Dragging a card across columns triggers `PATCH /deals/{id}/stage` (API Spec §6); if the transition is governance-blocked (e.g., moving into Negotiation on a >₹1 Cr deal without prior approval context), the card animates back to its origin column and the Governance Blocked Banner appears.
- Cards update live via the `deal.stage_changed` WebSocket event (API Spec §15) — a card moved by the AI agent (not by the viewing user) animates into its new column without a page reload, since this is the direct UI expression of "the AI acts, not just records" (VD §3, Principle 1).

### 4.2 `/leads/:id` — Lead Detail

```
┌─────────────────────────────────────────────────────────────────┐
│ Header: Name, phone, Lead Score badge, Win Probability badge     │
├───────────────────────────────┬───────────────────────────────────┤
│ Left: Customer State panel     │ Right: Timeline (chronological)   │
│  - Stage (Status Badge)        │  - Pre-Lead touchpoints           │
│  - AI memory summary           │  - Calls (expandable transcript)  │
│    (AI-Generated Content       │  - Site visits                    │
│     Marker)                    │  - Quotations sent                │
│  - Objections list             │  - Governance events concerning   │
│  - Consent Toggle Group        │    this lead                      │
│  - Pending tasks                │                                   │
└───────────────────────────────┴───────────────────────────────────┘
```

- Every call entry in the timeline shows `disclosureConfirmed` and `reraDisclosureConfirmed` as small check/cross indicators — this makes governance compliance visible to a staff user without requiring a separate audit-log lookup for routine review.

### 4.3 `/site-visits` — Calendar View

```
┌─────────────────────────────────────────────────────────────────┐
│ Filters: Agent | Date range | Attended/Not attended               │
├─────────────────────────────────────────────────────────────────┤
│  Day/Week calendar grid, one lane per agent                       │
│  Each slot: Lead name, unit, status color (scheduled/attended/    │
│  no-show — no-show slots visually flagged for the auto-triggered  │
│  re-scheduling outreach state, per FR-VIS-005)                    │
└─────────────────────────────────────────────────────────────────┘
```

### 4.4 `/governance/audit-log` — Compliance View

```
┌─────────────────────────────────────────────────────────────────┐
│ Filters: Date range | Action type | Decision (Allowed/Blocked/   │
│          Escalated) | Lead search                                 │
├─────────────────────────────────────────────────────────────────┤
│ Table: Timestamp | Action | Proposed By | Decision | Rules Checked│
│        (expandable row → full rule trace, per Database Design     │
│         §4.11 rulesChecked field)                                  │
└─────────────────────────────────────────────────────────────────┘
```

- This view is intentionally dense/table-first rather than chart-first — a compliance officer needs to find *a specific decision* quickly (UC-15), not a visual summary; summary charts live on `/analytics` instead.

### 4.5 `/governance/approvals` — HITL Approval Queue

```
┌─────────────────────────────────────────────────────────────────┐
│ Queue list: each item shows action type, lead/deal context,      │
│ proposed value (e.g., discount %), age of request                 │
├─────────────────────────────────────────────────────────────────┤
│ Detail panel (on select): full context + Approve/Reject buttons   │
│ Note field (optional, stored with the decision per Database       │
│ Design GovernanceAuditLog.approvalDecision)                       │
└─────────────────────────────────────────────────────────────────┘
```

- No auto-timeout/auto-approve — matches Use Case UC-08's explicit rule that approval must be a deliberate action, never a default.

### 4.6 `/analytics` (Tabbed)

Tabs: Pipeline Health | Campaign & Lead Source | Outreach | Agent Performance | Call QA | CP Analytics | Revenue Forecast — one tab per Vision Document V2 §8.12 dashboard view, each backed by its corresponding `/analytics/*` endpoint (API Spec §13).

### 4.7 `/cp/dashboard` (Channel Partner Portal)

```
┌─────────────────────────────────────────────────────────────────┐
│ Header: CP name, status badge (Registered/Active/etc.)            │
├─────────────────────────────────────────────────────────────────┤
│ Summary cards: Referrals submitted | In progress | Booked |        │
│                Commission earned | Commission pending              │
├─────────────────────────────────────────────────────────────────┤
│ Recent referrals table (own data only, enforced server-side)      │
└─────────────────────────────────────────────────────────────────┘
```

- CP portal deliberately uses a lighter visual density than the staff CRM Dashboard — CPs are external users checking status periodically, not power users managing a live pipeline all day.

---

## 5. User Flow Diagrams

### 5.1 Sales Agent: Handle a Governance-Escalated Discount Request

```
Agent sees Deal card flagged "pending approval" on /dashboard
    → clicks card → Deal detail shows "Discount requested, awaiting manager"
    → Agent has no action available here (by design — this is a Manager-only decision)
    → Agent can add a note/context for the Manager via a comment field
    → [Manager, separately, resolves via /governance/approvals]
    → Agent sees Deal card update live once resolved
```

This flow deliberately shows the Agent what they *cannot* do — the UI must not offer an "approve" action to a Sales Agent role, enforced both by RBAC (API-level, NFR-SEC-003) and by simply not rendering the control for that role (defense in depth, not reliance on the user not clicking a hidden button).

### 5.2 Manager: Review a Stalled Deal

```
/dashboard → Kanban card shown with a "stalled" visual flag
    → click card → Deal detail shows stalledSince date + last interaction
    → Manager can trigger a manual re-engagement note or wait for the
      automated re-engagement attempt (FR-AGT-005) to complete
    → If automated re-engagement also fails, Manager receives a
      notification (bell icon, top bar) and the flag persists until action
```

### 5.3 CP: Submit and Track a Referral

```
/cp/login → /cp/referrals/new → fill buyer contact + notes → submit
    → POST /cp/referrals (API Spec §11) → confirmation screen with
      generated Lead reference
    → /cp/referrals → status column updates live as the Lead progresses
      (poll or WebSocket-lite for the CP portal — see Section 7)
```

---

## 6. Responsive Design Rules

| Breakpoint | Behavior |
|---|---|
| ≥1280px (primary target, per NFR-USE-001) | Full multi-column layouts (Kanban, split-panel Lead detail) |
| 768–1279px (tablet) | Kanban becomes horizontally scrollable within its own container (not the page, per artifact/responsive convention: page never scrolls horizontally); Lead detail collapses to single column, Timeline below Customer State panel |
| <768px (mobile) | CRM Dashboard is **not a primary target** for this academic year (staff are expected to use desktop/laptop during work); CP Portal, being a lighter external-facing surface, does support a functional single-column mobile layout since CPs may check status from a phone |

This asymmetry (CRM desktop-first, CP portal mobile-friendly) is a deliberate scope decision reflecting actual usage patterns, not an oversight — it is documented here so it isn't mistaken for missing responsive work during review.

---

## 7. Real-Time Update Design

| Surface | Update Mechanism | Fallback |
|---|---|---|
| `/dashboard` Kanban | WebSocket (`deal.stage_changed`) | 30s poll of `/analytics/pipeline` (per API Spec §15, UC-05 E1) |
| Live Call Status Widget | WebSocket (`call.status_changed`) | Widget shows "status unavailable" rather than a stale state if the socket is down for >10s |
| `/governance/approvals` badge count | WebSocket (`governance.action_blocked`) | 60s poll |
| CP Portal referral status | Poll every 60s (WebSocket not implemented for CP portal in MVP — lower interaction frequency does not justify the added complexity for a P1-priority portal) | N/A — poll is the primary mechanism here, not a fallback |
| Analytics tabs | Refresh on tab focus + manual refresh button; not live-streamed (matches the 15-minute cache TTL on dashboard aggregates per Database Design §8 — no point streaming updates faster than the underlying data refreshes) | N/A |

**Design principle applied throughout:** every live-updating surface has an explicit, visible fallback/degraded state (per NFR-USE-002's spirit extended to connectivity, not just governance blocks) — a dashboard should never silently show stale data without indicating it might be stale.

---

*NEXUS UI/UX Design Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
