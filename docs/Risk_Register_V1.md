# NEXUS — Risk Register

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-14
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** All prior design documents (D-00 through D-13)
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
2. [Risk Rating Method](#2-risk-rating-method)
3. [Technical Risks](#3-technical-risks)
4. [Integration & External Dependency Risks](#4-integration--external-dependency-risks)
5. [Compliance & Governance Risks](#5-compliance--governance-risks)
6. [Team & Schedule Risks](#6-team--schedule-risks)
7. [Academic/Evaluation Risks](#7-academicevaluation-risks)
8. [Risk Review Cadence](#8-risk-review-cadence)

---

## 1. Purpose & Scope

Per the Project Rulebook (D-14 rationale): "If you identify risks early, you can mitigate them. If you discover them late, they become crises." This document consolidates risks that have already surfaced implicitly across every prior design document — this section's job is to make them explicit, assign an owner, and state a mitigation, rather than leave them scattered as footnotes.

---

## 2. Risk Rating Method

| Probability | Impact | Priority = Probability × Impact |
|---|---|---|
| Low (1) / Medium (2) / High (3) | Low (1) / Medium (2) / High (3) | 1–3: Monitor · 4–6: Active mitigation · 7–9: Immediate action required |

---

## 3. Technical Risks

| ID | Risk | Probability | Impact | Priority | Mitigation | Owner |
|---|---|---|---|---|---|---|
| R-T1 | Voice round-trip latency exceeds the 800ms target (NFR-PERF-001) once real telephony + STT + LLM + TTS are chained together, rather than tested in isolation | Medium (2) | High (3) | 6 | Tune the pipeline incrementally starting Sprint 6; if the target proves unreachable with the chosen providers, document the achieved latency honestly in the Research Paper (D-16) rather than silently lowering the stated target after the fact | Voice Pipeline & External Integrations domain owner |
| R-T2 | LangGraph agent reasoning graph becomes difficult to debug as the NBA decision logic grows (Agent Architecture §3.3) | Medium (2) | Medium (2) | 4 | Langfuse tracing (HLD §6) from day one of Agent Runtime development, not retrofitted after bugs appear; keep the closed-action-set small and resist adding ad-hoc NBA outputs without updating Agent Architecture §3.3 | Agent Runtime & System Architecture domain owner |
| R-T3 | Vector embedding quality for property matching is poor with a small synthetic inventory (PRD Open Question Q-4), making the >90% top-3 precision target (VD §17) unachievable simply due to insufficient data variety, not a flawed matching algorithm | Medium (2) | Medium (2) | 4 | Deliberately construct the synthetic inventory (Testing Strategy §10) to include enough variety across configuration/price/location to make ranking meaningful, before blaming the algorithm for a data problem | Data & Intelligence domain owner |
| R-T4 | Redis as a single point of failure for the event bus (HLD §10) causes a demo-day outage | Low (1) | High (3) | 3 | Accepted risk at prototype scale per HLD §10's explicit decision not to add broker redundancy this year; mitigation is operational — restart procedure documented and rehearsed before the live demo, not architectural redundancy | Agent Runtime & System Architecture domain owner |

---

## 4. Integration & External Dependency Risks

| ID | Risk | Probability | Impact | Priority | Mitigation | Owner |
|---|---|---|---|---|---|---|
| R-I1 | Telephony provider sandbox account approval is delayed or a chosen provider's trial tier is insufficient for demo-day call volume (PRD Q-1) | Medium (2) | High (3) | 6 | Evaluate all three candidates (Twilio/Exotel/Plivo) in parallel during Sprint 1, not sequentially; provider-agnostic MCP seam (Integration Spec §4) means a late provider swap does not require redesigning the Agent Architecture | Voice Pipeline & External Integrations domain owner |
| R-I2 | No real WhatsApp Business API / DLT access is obtainable for a student project (PRD Q-3), risking the demo appearing to fake compliance it can't actually enforce | Low (1) — this is an accepted, expected constraint, not an uncertain future event | Medium (2) | 2 | Document the mock/simulated approach transparently in every relevant document (already done consistently across Security & Compliance §6, Integration Spec §3, Testing Strategy §10) — the risk being mitigated is *misrepresentation*, not the technical gap itself, which is unavoidable | Full team, reviewed by guide |
| R-I3 | LLM API costs exceed the student project's available budget if test call volume during Phase 3 evaluation (Testing Strategy §6, 100+ test calls) is higher than estimated | Medium (2) | Medium (2) | 4 | Langfuse cost tracking from the start (HLD §6); dual-provider strategy (Claude/GPT-4o) allows shifting volume to whichever is cheaper at the time; cap synthetic test-call counts to what's needed for statistical meaningfulness, not maximal volume | Agent Runtime & System Architecture domain owner |
| R-I4 | Property portal webhook simulation (Integration Spec §2) doesn't adequately represent real-world payload messiness, causing the Lead Service's parsing/extraction logic to be under-tested | Low (1) | Medium (2) | 2 | Deliberately inject malformed/incomplete synthetic payloads into the simulated webhook sender, not only clean happy-path examples | Data & Intelligence domain owner |

---

## 5. Compliance & Governance Risks

Given that Governance is the project's core research claim (VD §3), these risks are rated with extra weight on impact even at low probability, consistent with Security & Compliance §7.2's prioritization stance.

| ID | Risk | Probability | Impact | Priority | Mitigation | Owner |
|---|---|---|---|---|---|---|
| R-C1 | A governance hard rule is bypassable due to a code path that doesn't route through the Governance Service (e.g., a developer adds a new agent action and forgets to wire the `GOVERNANCE_CHECK` node) | Medium (2) | High (3) | 6 | Test-first requirement for governance rule functions (Testing Strategy §3); code review checklist item specifically asking "does this new action route through Governance before Tool Execution?" for every PR touching Agent Runtime or Tool Execution code | Agent Runtime & System Architecture domain owner, enforced by all reviewers |
| R-C2 | AI disclosure statement is accidentally paraphrased or omitted due to a prompt change that touches the wrong prompt block | Low (1) — mitigated by design (Agent Architecture §5.2's hard-coded, non-LLM-generated disclosure) | High (3) | 3 | The architectural decision itself (hard-coding, not prompting) is the primary mitigation; automated transcript scan (FR-GOV-003) is the backstop, not the primary control | Voice Pipeline & External Integrations domain owner |
| R-C3 | The mock DNC/DLT/consent infrastructure used for the prototype gets mistaken (by evaluators, or worse, by the team itself over time) for a claim of live regulatory integration | Medium (2) | Medium (2) — reputational/academic-integrity impact, not a real-world compliance failure since no real customers exist | 4 | Explicit, repeated, consistent documentation of the mock/simulated status across every relevant document (already the pattern established throughout this document set); the Research Paper (D-16) must state this limitation clearly in its own scope section | Full team |
| R-C4 | DPDP erasure/anonymization job (Database Design §9) is never actually implemented because it has no visible demo value, leaving a stated compliance capability unbuilt | Medium (2) | Medium (2) | 4 | Include the erasure flow explicitly in the Phase 2/3 sprint plan (not left implicit) even though it won't be demoed live — a written test case (Testing Strategy) proving it works is sufficient evidence for the Final Report even without a demo moment | Data & Intelligence domain owner |

---

## 6. Team & Schedule Risks

| ID | Risk | Probability | Impact | Priority | Mitigation | Owner |
|---|---|---|---|---|---|---|
| R-S1 | A team member becomes unavailable during a critical sprint (illness, exams, personal circumstances) | Medium (2) | Medium (2) | 4 | Rulebook §2's "no knowledge silos" rule; Project Plan §8's buffer strategy of never single-threading a sprint's key tasks through one person | Full team |
| R-S2 | Domain assignment (Rulebook §2, currently TBD) is delayed past Sprint 1, blocking clear ownership for design document review and Phase 2 kickoff | Low (1) | Medium (2) | 2 | Project Plan Sprint 1 explicitly tasks this as a first-week action item (PRD Open Question Q-5) | Full team, guide-facilitated if needed |
| R-S3 | Scope creep — a P1/P2 feature (e.g., full Booking flow, Document Intelligence) gets built before P0 features are stable, because it's more novel/interesting to work on | Medium (2) | High (3) | 6 | PRD's explicit priority tiers (Section 3–4) and the Rulebook's conflict resolution process (§5.8: "new feature requests go through the PRD — propose → team vote → guide approval → update PRD") — no feature jumps the priority queue informally | Full team |
| R-S4 | Phase 3 (Integration & Testing) is compressed to 2 months per the original Rulebook timeline, and Phase 2 slippage eats into it, leaving inadequate time for the Governance Compliance Testing that this project treats as non-negotiable | Medium (2) | High (3) | 6 | Project Plan §8 explicitly states governance testing is never deprioritized in favor of other work if the schedule tightens; if Phase 3 time is short, CP portal/analytics polish (P1/P2) is cut first, not testing rigor | Full team |

---

## 7. Academic/Evaluation Risks

| ID | Risk | Probability | Impact | Priority | Mitigation | Owner |
|---|---|---|---|---|---|---|
| R-A1 | Experimental results (qualification accuracy, match precision) fall short of the targets stated in Vision Document V2 §17/§19, and the team is tempted to adjust the stated targets retroactively to match results rather than report the gap honestly | Low (1) | High (3) — an academic integrity concern, not just a project-quality one | 3 | Report actual results against the originally-stated targets in the Research Paper and Final Report, with honest discussion of why a target was or wasn't met — this is explicitly the intended posture of this entire document set, which has consistently avoided fabricating certainty throughout D-01–D-13 | Full team |
| R-A2 | The Research Paper's claimed contribution (governed agentic architecture, per VD §20) is not clearly distinguishable from a generic CRM-plus-chatbot description if the Governance Layer's actual test evidence (Testing Strategy §8) is thin | Medium (2) | Medium (2) | 4 | Ensure Governance Compliance Testing (Testing Strategy §8) produces concrete, citable evidence (pass rates, specific blocked-action examples) well before paper-writing begins (Sprint 13–14), not assembled retroactively from incomplete logs | Full team |

---

## 8. Risk Review Cadence

- Reviewed at every Weekly Sync (Rulebook §5.6) as a standing agenda item: "any new or changed risk?"
- Formally re-scored at each Milestone (Project Plan §7) — a risk's probability/impact can change materially once, e.g., a telephony provider is actually selected (R-I1 should drop in priority once resolved).
- A risk that materializes becomes an incident (Security & Compliance §7 process, if compliance-related) or a Sprint Plan adjustment (Project Plan §8), and this register is updated to reflect the outcome rather than left stale.

---

*NEXUS Risk Register v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
