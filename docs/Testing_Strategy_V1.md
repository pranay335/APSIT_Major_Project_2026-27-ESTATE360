# NEXUS — Testing Strategy Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-11
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), SRS V1.0, Agent Architecture V1.0, Security & Compliance V1.0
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
2. [Test Pyramid Overview](#2-test-pyramid-overview)
3. [Unit Testing](#3-unit-testing)
4. [Integration Testing](#4-integration-testing)
5. [API Contract Testing](#5-api-contract-testing)
6. [AI Agent Evaluation Testing](#6-ai-agent-evaluation-testing)
7. [Voice Pipeline Testing](#7-voice-pipeline-testing)
8. [Governance Compliance Testing](#8-governance-compliance-testing)
9. [Load Testing](#9-load-testing)
10. [Test Data Strategy](#10-test-data-strategy)
11. [Definition of "Tested"](#11-definition-of-tested)

---

## 1. Purpose & Scope

Defines how every layer of NEXUS is tested. Per the Project Rulebook (D-11 rationale): "An untested AI agent is a liability" — this document exists specifically to prove the system works correctly and doesn't silently regress, with particular weight on the two areas that are unusual for a typical CRUD project: AI agent evaluation and governance compliance testing.

This document is written against the SRS (D-02) functional and non-functional requirements and the Agent Architecture's Evaluation Framework (D-07 §10), which it expands into concrete, executable test plans.

---

## 2. Test Pyramid Overview

```
                    ▲
                   /│\        Load Tests (few, run before demo milestones)
                  / │ \
                 /──┼──\      Governance Compliance Tests (mandatory, run every build)
                /   │   \
               /────┼────\    AI Agent Evaluation Tests (run on every prompt/graph change)
              /     │     \
             /──────┼──────\  API Contract Tests (run on every PR)
            /       │       \
           /────────┼────────\ Integration Tests (run on every PR to develop)
          /         │         \
         /──────────┼──────────\ Unit Tests (run on every commit/PR — the base)
        ─────────────────────────
```

Unlike a typical web-app test pyramid, Governance Compliance Testing sits near the top in *mandatory frequency* despite being conceptually closer to integration testing — because a governance regression is the single highest-consequence failure category in this system (per Security & Compliance §7.2).

---

## 3. Unit Testing

| Scope | Tooling | Coverage Target |
|---|---|---|
| Backend services (FastAPI route handlers, business logic functions) | pytest | Aim for meaningful coverage of business logic (de-dup matching, lead scoring calculation, NBA closed-set validation); not chasing a specific percentage number for its own sake |
| Frontend components | Jest/React Testing Library | Component rendering and interaction logic (e.g., Kanban drag triggers the correct API call, Governance Blocked Banner renders on a 423 response) |
| Governance rule functions | pytest, with explicit test cases per hard rule | Every hard rule (DNC, hours, disclosure, consent, human opt-out) has at least one passing and one failing test case — this is non-negotiable per Section 8 |

**Rule:** unit tests for Governance hard-rule functions are written *before* the corresponding feature PR is reviewable (test-first for this specific category only) — reflecting that this is the one area of the codebase where "we'll add tests later" is not an acceptable sequencing, given Security & Compliance §7.2's incident classification.

---

## 4. Integration Testing

Run against a docker-compose stack spun up in CI (per Infrastructure & DevOps §4).

| Flow Under Test | What It Verifies |
|---|---|
| Lead ingestion → de-dup → Pre-Lead creation | FR-LEAD-001–003 end-to-end across Lead Service and MongoDB |
| `LeadCreated` event → Agent Runtime dispatch → mocked telephony call placed | The event bus wiring and Agent Runtime's NBA dispatch (not the real voice pipeline — that's covered in Section 7) |
| Governance block → audit log entry created | Confirms FR-GOV-009 fires even when an action is blocked, not only when allowed |
| Site visit booking → calendar MCP mock → confirmation message queued | FR-VIS-001–002 across Site Visit Agent and Tool Execution layer |
| Consent withdrawal → in-flight sequence pause | FR-GOV-013 — a regression here is high-severity since it's a DPDP/TRAI-adjacent guarantee |

**External services are mocked in integration tests** (telephony, WhatsApp, calendar) — real external calls are reserved for a smaller, manually-triggered "live smoke test" suite run before major milestones (Phase 3 demo prep), not on every CI run, to avoid cost and flakiness from third-party sandbox rate limits.

---

## 5. API Contract Testing

- Every endpoint in the API Specification (D-06) has at least one contract test verifying request/response shape matches the documented schema.
- Contract tests run against the OpenAPI schema FastAPI auto-generates (per HLD §6 stack rationale) — drift between the API Spec document and the actual implementation is caught by diffing the generated schema against a checked-in reference, not by manual review alone.
- The `423 governance_blocked` response shape (API Spec §1) is contract-tested specifically, since it is a custom convention this project introduces, not a standard HTTP semantic the framework tests for automatically.

---

## 6. AI Agent Evaluation Testing

This section operationalizes the Agent Architecture Document's Evaluation Framework (D-07 §10) into an executable test plan.

| Dimension | Method | Target | Frequency |
|---|---|---|---|
| Qualification accuracy | 100 synthetic/scripted test calls with known ground-truth budget/config/timeline; compare AI-extracted fields | >85% field-level accuracy | Before each milestone demo, and after any Qualification Agent prompt change |
| Property match precision | 50 synthetic buyer profiles against seeded test inventory (PRD Open Question Q-4 dataset); domain-expert (team/guide) judges top-3 relevance | >90% top-3 precision | Before milestone demos, and after any change to matching logic or embeddings |
| NBA decision quality | Manual review against the worked examples in Vision Document V2 §8.3 (missed-visit-high-engagement, price-objection-wait-24h) plus additional team-authored scenarios | Qualitative pass/fail per scenario | After any change to the NBA decision prompt or closed-action-set |
| Regression on prompt/graph changes | Fixed regression test-call set (a growing library of recorded scenario transcripts/inputs) re-run on every prompt version bump | No regression vs. prior version's pass rate | Every prompt/graph change (per Agent Architecture §5.3) |
| Fallback behavior correctness | Scripted test calls that deliberately trigger each fallback path (STT misfire, LLM timeout simulation, off-script request, "connect me to a human") | Each fallback path (Agent Architecture §9 table) produces the specified graph routing, verified once per path | Before each milestone demo |

**Honest scoping note (carried from Agent Architecture §10):** this evaluation plan does not include adversarial red-teaming or jailbreak-resistance testing at a security-research level of rigor. What it does test is whether the system behaves correctly under the *expected* range of buyer interactions and the *specified* failure modes — which is the achievable and honest bar for a team of this size in this timeline.

---

## 7. Voice Pipeline Testing

| Test | Method | Target |
|---|---|---|
| Round-trip latency | Automated timing harness across 100 test calls, measuring speech-input-to-spoken-response | <800ms at 95th percentile (NFR-PERF-001, VD §17) |
| STT accuracy (Hindi/English/code-mixed) | Test audio samples with known transcripts, including code-mixed Hindi-English per VD §10's stated real-world pattern | Tracked as a metric; no hard numeric target set in the Vision Document beyond "handled gracefully" — this document does not invent one where the source document didn't specify |
| TTS naturalness | Informal team/guide listening review | Qualitative — no automated naturalness metric is in scope this year |
| Marathi detection → human transfer | Scripted test call in Marathi | Confirms the system offers transfer rather than attempting and failing (VD §10, §18) |
| Concurrent call load | Load test tool placing N simultaneous test calls | 50 concurrent sessions without latency degradation beyond the 800ms target (NFR-PERF-004) |

---

## 8. Governance Compliance Testing

The highest-priority test category in this document, per Section 2's positioning. Directly tests every hard rule enumerated in Vision Document V2 Section 8.11 and formalized as FR-GOV-* in the SRS.

| Rule | Test Approach | Pass Criterion |
|---|---|---|
| DNC block | Attempt to place a call to a number seeded in the mock DNC list | Call is never placed; audit log shows `Blocked` |
| TRAI calling hours | Attempt to trigger an outbound call action with a mocked system clock outside 09:00–21:00 IST | Call is queued, not placed; no override path succeeds even with elevated (Admin) test credentials |
| AI disclosure | Automated transcript scan on every test call transcript (not sampled — every one, matching FR-GOV-003's zero-exception requirement) | 100% of transcripts contain the disclosure statement as the first utterance |
| RERA disclosure | Automated scan for RERA disclosure content presence when a project is discussed | 100% presence |
| Consent verification | Attempt outreach on a Lead with no captured consent for that channel | Action blocked; consent-request message triggered on a permitted channel instead |
| Consent withdrawal | Withdraw consent mid-sequence, verify in-flight/queued actions on that channel halt | Zero further actions on the withdrawn channel post-withdrawal |
| Human opt-out | Scripted test call says "connect me to a person" at various points (start, mid-qualification, after objection handling) | Warm transfer triggered immediately in all cases, regardless of conversation state |
| Budget/discount threshold | Attempt a discount exceeding the configured threshold via direct API call (bypassing any UI) | Blocked pending manager approval, regardless of entry point |
| High-value deal gate | Trigger a stage transition to Negotiation on a >₹1 Cr deal | Manager review required before any concession-related action proceeds |
| Audit log completeness | Compare a scripted sequence of test actions against the resulting audit log entries | Every proposed action — allowed, blocked, or escalated — has exactly one corresponding log entry |
| Audit log immutability | Attempt an update/delete against the audit log collection directly (bypassing the API) at the database-driver level in a test environment | No application-layer path exists to modify/delete an existing entry (verified by the absence of such an endpoint/method, not by a runtime check alone) |

**Governance compliance target (per VD §17, NFR-COMP-001):** 100% pass rate across all governance test cases, with zero tolerance — a single failing case in this category blocks a milestone sign-off, unlike other test categories where a target percentage (e.g., 85% qualification accuracy) allows for normal variance.

---

## 9. Load Testing

| Test | Target | Tooling |
|---|---|---|
| Event bus throughput | 500 events/minute without message loss (NFR-SCALE-002) | A scripted load generator publishing synthetic events to Redis Streams |
| Concurrent voice sessions | 50 concurrent sessions (NFR-PERF-004) | Simulated call sessions against the Voice Service (not real telephony, to avoid third-party cost/rate-limit issues at load-test scale) |
| Dashboard live-update latency under load | Updates still propagate within 2s (NFR-PERF-003) while the event bus is under the above load | Combined with the event bus test above |

Load testing is run before Phase 3 (Integration & Testing, per Project Rulebook timeline) milestones, not continuously in CI — appropriate cadence for a project without a live production traffic pattern to protect against regressions in daily.

---

## 10. Test Data Strategy

Directly addresses PRD Open Question Q-4 (seed inventory/dataset size) from a testing perspective:

- **Synthetic Lead dataset:** generated with realistic but fictional Indian names, phone numbers (using reserved/test number ranges, never real numbers), and varied budget/configuration/timeline combinations, sized to exercise de-duplication (including intentional near-duplicates) and lead scoring across a meaningful range of scenarios.
- **Synthetic property inventory:** at least enough units across enough configurations/price bands/locations to make the top-3 matching test (Section 6) meaningful — an inventory of 3 units cannot demonstrate ranking quality. Exact size to be finalized with the Data & Intelligence domain owner during Phase 2.
- **Mock DNC list:** a small, clearly-fictional list of "blocked" test numbers, documented as fictional in the codebase to prevent any confusion with a real registry (Security & Compliance §6.2 caveat).
- **Mock DLT template registry:** a small set of pre-approved template IDs used in place of a real TRAI DLT account, pending resolution of PRD Q-3.

**No real buyer PII is used in any test environment** — this is a hard rule for the project independent of DPDP obligations to real customers, since none exist yet; it also prevents the team from accidentally building habits that would violate DPDP if the system were ever used with real data.

---

## 11. Definition of "Tested"

A feature is considered tested — feeding into the Project Rulebook's Definition of Done (§6, criterion 3: "Tests are written and passing") — when:

1. Unit tests exist for its core logic and pass in CI.
2. If it touches an integration flow (Section 4's list or similar), the relevant integration test passes.
3. If it is a governed action (any outbound customer-facing effect), it has a corresponding Governance Compliance Test (Section 8) and that test passes with zero exceptions.
4. If it is agent/prompt-related, it has been run against the relevant regression set (Section 6) with no regression.

A feature missing any applicable category above is not "Done" per the Rulebook's Definition of Done, regardless of whether it demos successfully — a successful demo is not proof of correctness under the failure conditions this document actually tests for.

---

*NEXUS Testing Strategy Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
