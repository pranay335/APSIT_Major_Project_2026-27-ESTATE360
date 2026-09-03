# NEXUS — Integration Specification

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-12
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), System Architecture V1.0, Agent Architecture V1.0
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
2. [Property Portal Webhooks](#2-property-portal-webhooks)
3. [WhatsApp Business API](#3-whatsapp-business-api)
4. [Telephony Provider](#4-telephony-provider)
5. [Calendar Integration](#5-calendar-integration)
6. [Email (SMTP/SendGrid)](#6-email-smtpsendgrid)
7. [Google Maps API](#7-google-maps-api)
8. [Payment Gateway (Read-Only)](#8-payment-gateway-read-only)
9. [LLM Providers](#9-llm-providers)
10. [Integration Risk Summary](#10-integration-risk-summary)

---

## 1. Purpose & Scope

For every external system NEXUS touches, this document specifies the exact API contract, authentication method, payload schema, rate limits, error handling, and field mappings — per the Project Rulebook's rationale that "external integrations are where most bugs and delays happen." Several integrations (telephony provider selection, WhatsApp production access, DLT registration) remain open per PRD Section 9's Open Questions; this document specifies the *pattern* each integration must follow so implementation can proceed with a mock/sandbox now and swap to a confirmed provider without redesigning the integration seam.

---

## 2. Property Portal Webhooks

**Sources:** 99acres, MagicBricks, Housing.com (Vision Document V2 §12 External Integrations)

| Aspect | Detail |
|---|---|
| Direction | Inbound only |
| Auth | HMAC signature in `X-NEXUS-Signature` header, shared secret configured per portal |
| Endpoint | `POST /webhooks/portal/{portalName}` (API Spec §16) |
| Payload (normalized expectation) | `{name, phone, email?, projectInterest, message, portalLeadId, receivedAt}` — actual per-portal payload shape varies; a per-portal adapter function maps raw payload → this normalized shape before it reaches Lead Service |
| Rate limits | Governed by the portal's own webhook delivery rate, not something NEXUS controls; NEXUS's endpoint must be idempotent (duplicate delivery of the same `portalLeadId` must not create duplicate Pre-Leads) |
| Error handling | Invalid signature → `401`, payload never processed. Malformed payload (missing required field) → `400`, logged for manual review, not silently dropped |
| Field mapping | `portalLeadId` → `Pre-Lead.rawInquiry` metadata; `projectInterest` free text → passed through the LLM extraction step (FR-LEAD-004) rather than assumed to match a `PropertyProject` name exactly |

**Academic project note:** actual portal webhook access requires a business relationship with each portal that a student project does not have. Development and demo will use a **simulated webhook sender** (a small script replaying realistic sample payloads) matching the documented schema above, so the ingestion pipeline is genuinely exercised even without live portal access. This is stated explicitly so the Final Report (D-17) does not misrepresent this as a live integration.

---

## 3. WhatsApp Business API

**Provider:** Meta Cloud API (Vision Document V2 §12)

| Aspect | Detail |
|---|---|
| Direction | Outbound (confirmations, reminders, follow-ups) + Inbound (buyer replies) |
| Auth | Meta Cloud API access token (sandbox tier for development) |
| Outbound endpoint | Meta's `POST /{phone-number-id}/messages` — invoked via the `whatsapp.send_template` MCP tool (Agent Architecture §4) |
| Payload | `{to, type: "template", template: {name, language, components}}` — template `name` must exist in the DLT-registered template list (FR-GOV-012) before this call is made; the Governance check (Section 8.11, VD) happens *before* this integration call, not as an error response from Meta |
| Inbound webhook | `POST /webhooks/whatsapp` (API Spec §16) — Meta delivers buyer replies here; mapped to either a new Pre-Lead (if unsolicited) or appended to the relevant in-flight sequence's Customer State |
| Rate limits | Meta enforces per-number messaging tier limits (varies by WhatsApp Business verification level); sandbox tier limits are lower and must be respected during load testing (Testing Strategy §9) — do not assume production-tier throughput |
| Error handling | Template not approved by Meta → `400` from Meta, logged, does not retry automatically (retrying a rejected template will fail identically); delivery failure (bad number) → marked on the Lead's consent/contact-quality record, not silently ignored |
| DLT dependency | Real DLT registration is a formal TRAI process requiring a registered business entity — **not available to a student project** (PRD Open Question Q-3). A mock DLT template registry (Testing Strategy §10) substitutes for demo purposes; this is documented the same way as the DNC caveat (Security & Compliance §6.2) — an honest statement of what's simulated vs. live. |

---

## 4. Telephony Provider

**Candidates:** Twilio, Exotel, Plivo (Vision Document V2 §12 — not yet locked, PRD Open Question Q-1)

| Aspect | Detail (provider-agnostic pattern) |
|---|---|
| Direction | Outbound (qualification, site visit feedback, payment escalation calls) |
| Auth | API key/secret per provider, injected via environment variables (`NEXUS_TELEPHONY_*`, per Rulebook §5.5 naming) |
| Outbound call trigger | `telephony.place_call` MCP tool (Agent Architecture §4) → provider's outbound call API, streaming audio to/from the Pipecat voice pipeline |
| Call status webhook | `POST /webhooks/telephony/call-status` (API Spec §16) — provider posts ringing/answered/completed/failed events here |
| Warm transfer | `telephony.warm_transfer` MCP tool → provider's call-transfer/conferencing API to bridge the buyer to a human agent's line |
| Rate limits | Provider-specific; to be documented precisely once a provider is selected — this document currently specifies the integration seam (the MCP tool contract from Agent Architecture §4), which does not change regardless of which of the three candidates is ultimately chosen |
| Error handling | Call setup failure → `call.failed` event emitted (System Architecture §5), Agent Runtime treats identically to an LLM-timeout failure (graceful conclude + human callback per Agent Architecture §9) |
| Selection criteria (for the pending decision) | Indian PSTN support, DLT/regulatory alignment for Indian telecom compliance, sandbox account availability at no/low cost for a student project, and streaming-audio API compatibility with Pipecat |

**This document does not lock the provider choice** — that decision belongs to whoever evaluates sandbox availability (a task, not a design decision, per PRD Q-1) — but every downstream design (Agent Architecture's tool registry, this integration seam) is written to be provider-agnostic so the choice can be made late without rework.

---

## 5. Calendar Integration

**Providers:** Google Calendar / Outlook (Vision Document V2 §12)

| Aspect | Detail |
|---|---|
| Direction | Outbound (write — book/cancel slots) |
| Auth | OAuth 2.0 (Google Calendar API) or equivalent for Outlook; per-agent calendar connection, not one shared service account, so bookings appear on the actual assigned agent's calendar |
| Booking call | `calendar.book_slot` MCP tool (Agent Architecture §4) → Calendar API's event-creation endpoint, with the buyer's Lead reference in the event description for traceability |
| Availability check | Before booking, query the agent's calendar for conflicts within office hours (FR-VIS-007) — this is a read call preceding the write, not assumed from an internal schedule cache alone, to avoid double-booking against events NEXUS didn't create |
| Rate limits | Google Calendar API has generous per-user quotas sufficient for this project's scale; not a practical constraint at prototype volume |
| Error handling | Booking conflict or API failure → does not silently fail; creates a human task for manual confirmation (Agent Architecture §9's tool-execution-failure fallback) |

---

## 6. Email (SMTP/SendGrid)

| Aspect | Detail |
|---|---|
| Direction | Outbound (follow-up sequences, quotations) |
| Auth | SendGrid API key or SMTP credentials |
| Send call | `email.send` MCP tool → SendGrid's `POST /mail/send` or direct SMTP |
| Payload | `{to, templateId, dynamicTemplateData}` — templates stored in SendGrid's template system or as local HTML templates, versioned alongside the prompt registry (Agent Architecture §5.3) for consistency of change management |
| Rate limits | SendGrid free tier limits (sufficient for development/demo volume); confirmed against expected test volume during Phase 2 |
| Error handling | Bounce/failure → logged against the Lead's contact-quality record; does not block other channels' delivery for the same Lead |

---

## 7. Google Maps API

| Aspect | Detail |
|---|---|
| Direction | Outbound (data enrichment, not a customer-facing action trigger — not Governance-gated per HLD §7) |
| Auth | Google Maps API key |
| Use | Embedding a static map link or map preview in site visit confirmation messages (FR-VIS-002) |
| Rate limits | Google's standard per-key quota; low-volume use case (one lookup per site visit booking), unlikely to approach limits at prototype scale |
| Error handling | Map link generation failure does not block the underlying confirmation message — the message is still sent with the text address if the map link enrichment fails, since the core information (address) must not be lost due to a secondary enrichment failure |

---

## 8. Payment Gateway (Read-Only)

Per Vision Document V2 Section 18 (Scope Boundaries): payment gateway integration is read-only; NEXUS does not process payments.

| Aspect | Detail |
|---|---|
| Direction | Inbound (read) only |
| Use | Reading payment/receipt status to update `PaymentInstallment.status` (Database Design §4.8) — the actual payment transaction happens entirely outside NEXUS |
| Auth | Read-only API credentials from whatever gateway the (hypothetical, for this academic project) developer uses |
| Academic project note | No live payment gateway account is integrated this year — Booking/Payment is P1/P2 depth (PRD Section 4); receipts are recorded manually via `PATCH /bookings/{id}/payments/{installmentId}` (API Spec §10) for demonstration purposes rather than via a live gateway webhook |

---

## 9. LLM Providers

| Aspect | Detail |
|---|---|
| Providers | Claude Sonnet, GPT-4o (dual-provider strategy per HLD §6) |
| Auth | API keys, environment-variable-injected |
| Use | Agent Runtime reasoning (LangGraph nodes), NBA decisioning, extraction (FR-LEAD-004), RAG-grounded objection responses |
| Rate limits | Provider-specific token-per-minute/request-per-minute limits; the dual-provider strategy also serves as a rate-limit mitigation, not only a resilience/cost-comparison mechanism as originally stated in the HLD |
| Error handling | Timeout/failure → Agent Architecture §9's `GRACEFUL_CONCLUDE` fallback path; a provider outage does not fail the whole system if the second provider is configured as a failover — this is a design opportunity noted here for the implementation team's Agent Runtime configuration, not yet a confirmed automatic-failover feature (would need to be explicitly built, tracked as a Risk Register item, D-14) |
| Observability | Every call traced via Langfuse (HLD §6), which is how prompt-version-to-outcome correlation (Agent Architecture §5.3) is actually measured |

---

## 10. Integration Risk Summary

Cross-references the Risk Register (D-14) rather than duplicating its full risk-management detail:

| Integration | Primary Risk | Mitigation Referenced |
|---|---|---|
| Property Portals | No real access for a student project | Simulated webhook sender (Section 2) |
| WhatsApp/DLT | No real DLT registration achievable | Mock template registry (Section 3, Testing Strategy §10) |
| Telephony | Provider not yet selected; sandbox limits unknown | Provider-agnostic MCP seam (Section 4); selection task tracked as PRD Open Question Q-1 |
| DNC Registry | No real registry access | Mock DNC list, explicitly documented as such (Security & Compliance §6.2) |
| LLM Providers | Cost overrun on a student budget if test call volume is high | Dual-provider cost comparison; Langfuse cost tracking (HLD §6) to catch overspend early |

These same items appear as first-class entries in the Risk Register (D-14) with likelihood/impact/owner — this table exists here only to keep the integration-specific mitigation visible alongside the technical contract it modifies.

---

*NEXUS Integration Specification v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
