# NEXUS — Security & Compliance Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-10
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

1. [Purpose & Scope](#1-purpose--scope)
2. [Authentication & Authorization](#2-authentication--authorization)
3. [Role-Based Access Control (RBAC)](#3-role-based-access-control-rbac)
4. [Data Encryption](#4-data-encryption)
5. [PII Handling](#5-pii-handling)
6. [Regulatory Compliance Rules](#6-regulatory-compliance-rules)
7. [Incident Response Plan](#7-incident-response-plan)
8. [Security Testing Scope](#8-security-testing-scope)

---

## 1. Purpose & Scope

This document defines how NEXUS protects data and enforces regulatory rules at a security-architecture level. It formalizes security requirements already implied across the SRS (NFR-SEC-*, NFR-COMP-*) and the Vision Document's Governance Engine (§8.11) and DPDP Act sections (§14.4) into a single reference a developer can implement against without re-deriving intent from multiple documents.

A single compliance violation — a call to a DNC-listed number, a missing RERA disclosure — is called out in the Vision Document (§2.7) as a regulatory risk; this document exists so that risk is addressed by design, not left to individual developer discretion during implementation (matching the Rulebook D-10 rationale verbatim).

---

## 2. Authentication & Authorization

| Mechanism | Detail |
|---|---|
| Staff authentication | Email + password, JWT bearer token issued on login (API Spec §2–3) |
| CP authentication | Separate JWT issuance and token scope — a CP token is structurally rejected by staff-only endpoints, not merely policy-restricted | 
| Password storage | Hashed (bcrypt or equivalent), never stored or logged in plaintext |
| Token expiry | Short-lived access token; re-authentication required after expiry (exact TTL to be finalized during implementation — a security decision, not a business one, so it does not block this document) |
| Webhook authentication | HMAC signature verification (shared secret per source), not JWT — inbound webhooks are a different trust boundary than user sessions (API Spec §16) |

---

## 3. Role-Based Access Control (RBAC)

Directly implements NFR-SEC-003 and the Database Design's `User.role` enum.

| Role | Access |
|---|---|
| **Sales Agent** | Read/write only on Leads/Deals/Site Visits assigned to them; cannot approve discounts, cannot access Governance Audit Log, cannot view other agents' leads |
| **Sales Manager** | Read access to all leads/deals; write access to approvals (`/governance/pending-approvals`), Call QA review, CP commission approval; cannot edit Governance Audit Log entries (no one can — Section 6.4) |
| **Compliance Officer** | Read-only access to Governance Audit Log and consent records across all leads; no write access to CRM data — a compliance role should never be able to alter the record it audits |
| **Admin** | User management, campaign/inventory CRUD, system configuration; does **not** get implicit override of Governance hard rules — even an Admin role cannot bypass DNC/TRAI-hours/disclosure checks (Section 6.1), since these are architectural invariants, not permission-gated features |
| **Channel Partner** | Access restricted entirely to their own referred leads, visits, and commission records (enforced server-side at the query layer, not just hidden in the UI — per UI/UX Design §5.1's "defense in depth" principle) |

**Design rule:** RBAC controls *what a human can see and do in the system*. It does not and must not become a channel for bypassing the Governance Layer's hard rules — those are enforced independent of role, including for Admin, because the risk they protect against (regulatory penalty, buyer harm) does not become acceptable just because a high-privilege user requested it.

---

## 4. Data Encryption

| Layer | Requirement | Reference |
|---|---|---|
| At rest | AES-256 for all PII fields (Lead contact details, CP bank details/PAN, KYC documents) | NFR-SEC-001, Database Design §4.9 |
| In transit | TLS 1.2+ for all client-server and inter-service traffic | NFR-SEC-002 |
| Call recordings | Encrypted in object storage; access requires the same RBAC checks as the associated Lead record | Extends NFR-SEC-004 |
| Secrets (API keys, DB credentials) | Never committed to source control; environment-variable-injected per Infrastructure & DevOps §3 | Rulebook §5.5 |

**Field-level vs. database-level encryption:** PII fields specifically called out in Section 5 use field-level encryption (so a database-level breach alone does not expose plaintext PII); non-sensitive operational fields (e.g., campaign names, unit configuration) do not require this overhead.

---

## 5. PII Handling

| Data Category | Examples | Handling Rule |
|---|---|---|
| Direct identifiers | Name, phone, email | Field-level encrypted at rest; used only for the sales process (purpose limitation, DPDP requirement per VD §14.4) |
| Financial/KYC | PAN, bank details, Aadhaar (future scope, not implemented this year per Scope Boundaries) | Stored in a separately access-controlled document store; never included in analytics aggregation exports |
| Behavioral/inferred | Lead score, sentiment, objections | Treated as PII-adjacent — accessible only under the same RBAC rules as the underlying Lead, not exposed in anonymized-analytics form without aggregation |
| Voice recordings/transcripts | Call audio and text | Subject to consent (Section 6.3) before capture; retained per Database Design §9 |

**Data minimization (DPDP requirement):** the system collects only fields required for the sales process — this document explicitly notes that no field should be added to the Lead schema "in case it's useful later" without a stated purpose, per the Vision Document's data minimization principle (§14.4) and the project's own engineering value of not building for hypothetical future requirements.

---

## 6. Regulatory Compliance Rules

This section is the security document's restatement of the Governance Engine's hard rules (Vision Document V2 §8.11, §14) specifically from a compliance-architecture lens — cross-referencing rather than duplicating the Agent Architecture Document's (D-07) behavioral description.

### 6.1 RERA

- Every buyer communication referencing a project includes that project's RERA-mandated disclosure content (FR-GOV-004).
- Sale agreement templates are checked against RERA-compliant reference templates (Document Intelligence, VD §8.9 — P2 depth, flagged not built to full depth this year).
- Legal deadlines (agreement execution, registration) are tracked per booking (P2 depth, FR-PAY not fully built this year — see PRD Section 4).

### 6.2 DNC (Do Not Call)

- Every outbound call number is checked against the DNC registry before dialing (FR-GOV-001).
- **Academic project caveat:** no live production DNC registry access exists for a student project (PRD Open Question Q-2). A mock/synthetic DNC list is used for development and demo purposes. This document explicitly states that **this is a demonstrated architectural pattern, not a claim of live regulatory registry integration** — important for the Research Paper (D-16) and Final Report (D-17) to state accurately rather than overclaim compliance the prototype cannot actually verify against a real registry.

### 6.3 TRAI (Calling Hours, DLT, AI Disclosure)

- Calling hours: 09:00–21:00 IST hard-enforced, no configuration override (FR-GOV-002).
- DLT: WhatsApp/SMS templates validated against a DLT-registered template list before dispatch (FR-GOV-012). Same academic caveat as DNC above applies if a real DLT account is not obtained — to be confirmed per PRD Q-3.
- AI Disclosure: mandatory opening statement, hard-coded (not LLM-generated) per Agent Architecture §5.2, verified via automated transcript scan (FR-GOV-003, NFR-COMP-002).

### 6.4 DPDP Act, 2023

| Requirement | Implementation |
|---|---|
| Consent | Per-channel, granular, timestamped (Database Design §4.2.2) |
| Purpose limitation | Data used only for the sales process; no secondary use (e.g., no reselling lead data, no unrelated marketing) |
| Data minimization | Section 5 above |
| Storage limitation | 3 years post-lead-closure, then anonymized (Database Design §9) |
| Right to erasure | Fulfilled within 30 days of request (NFR-COMP-004) |
| Breach notification | Internal team within 24 hours, affected individuals within 72 hours (NFR-COMP-005) — see Incident Response Plan, Section 7 |
| Access control | RBAC, Section 3 above |

---

## 7. Incident Response Plan

Scoped to what a student-team project can realistically execute — not a claim of a full enterprise SOC/CSIRT process.

### 7.1 Data Breach Response

```
1. Detection — via monitoring alert (Infra & DevOps §5) or manual discovery
2. Containment — revoke affected credentials/tokens immediately; isolate
   the affected service if the breach vector is a specific component
3. Internal notification — team notified within 24 hours (DPDP requirement)
4. Assessment — determine scope: which Leads/records were exposed
5. External notification — affected individuals notified within 72 hours
   if PII was exposed (DPDP requirement, NFR-COMP-005)
6. Remediation — patch the vulnerability, document root cause
7. Post-incident review — logged as a Risk Register (D-14) update if the
   risk was not already identified there
```

### 7.2 Governance Bypass Incident

Distinct from a data breach: this is the scenario where a hard rule (DNC, calling hours, disclosure) is violated due to a bug rather than an external attack.

```
1. Detection — automated transcript scan flags a disclosure miss (FR-GOV-003
   audit) or a DNC-listed number was called (should be structurally
   impossible, but treated as a Sev-1 bug if it occurs)
2. Immediate halt — the specific code path is disabled (Safe Mode for that
   action type, or full Safe Mode if the root cause is unclear) until fixed
3. Root cause analysis — this is a bug in a hard-rule-enforcing code path,
   treated with the highest engineering priority the team has, above any
   feature work in progress
4. Fix + regression test — a test case is added specifically covering the
   failure scenario before the fix is considered complete
5. Audit log review — confirm no other instances of the same failure
   occurred undetected
```

**Why this is separated from the generic breach process:** a governance bypass is a correctness failure in the system's core value proposition (VD §3: "Govern Every Action") — treating it identically to a generic security incident would under-prioritize it relative to how central it is to the project's actual claims.

---

## 8. Security Testing Scope

Sets expectations for the Testing Strategy Document (D-11) rather than duplicating its content:

| Test Type | In Scope This Year | Rationale |
|---|---|---|
| RBAC boundary tests (role X cannot access role Y's data) | Yes | Directly testable, core to NFR-SEC-003 |
| Governance hard-rule bypass attempts (can an agent be prompted around DNC/hours/disclosure) | Yes, lightweight | Central to the project's research claim; testable via crafted test conversations |
| Encryption-at-rest verification | Yes | Configuration check, low effort, high importance |
| Full penetration test / adversarial red-teaming | No | Out of scope for team size and timeline — stated honestly here rather than left as an implicit gap discovered later |
| Third-party dependency vulnerability scanning | Yes, via CI (e.g., `pip-audit`/`npm audit`) | Low-effort, automatable, standard practice worth including |

---

*NEXUS Security & Compliance Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
