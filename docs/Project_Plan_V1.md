# NEXUS — Project Plan & Sprint Roadmap

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-13
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Project Rulebook V1.0, PRD V1.0, all design documents (D-04 through D-12)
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
2. [Sprint Cadence](#2-sprint-cadence)
3. [Phase 1 Remainder — Design Closeout (Sprints 1–2)](#3-phase-1-remainder--design-closeout-sprints-12)
4. [Phase 2 — Core Development (Sprints 3–8)](#4-phase-2--core-development-sprints-38)
5. [Phase 3 — Integration & Testing (Sprints 9–12)](#5-phase-3--integration--testing-sprints-912)
6. [Phase 4 — Research Paper & Submission (Sprints 13–16)](#6-phase-4--research-paper--submission-sprints-1316)
7. [Milestone Summary](#7-milestone-summary)
8. [Buffer & Contingency](#8-buffer--contingency)

---

## 1. Purpose & Scope

Breaks the Project Rulebook's 10-month, 4-phase timeline (July 2025 – April 2026) into 2-week sprints, per Rulebook Section 4.5 (D-13). Each sprint has a goal, key tasks mapped to PRD features/FR IDs, and a deliverable. This plan assumes the documentation phase (D-00 through D-12, produced in this same working session) is now complete, so sprints begin at the point the Rulebook calls "Phase 1 complete" and carry through to submission.

**Note on dates:** the Rulebook's original phase boundaries (Jul–Sep 2025 for Phase 1, etc.) reflect the project's originally planned start; this document is authored in September 2026 per the Vision Document V2 revision date, indicating the documentation cycle itself extended past the original Phase 1 window. This plan reschedules remaining sprints forward from the current date rather than pretending the original calendar was met — an honest project plan reflects actual timing, not the original aspirational one.

---

## 2. Sprint Cadence

- **Sprint length:** 2 weeks, per Rulebook Section 4.5.
- **Sprint ceremonies:** Sprint planning (start), Weekly sync ×2 (Rulebook §5.6), Sprint review/demo (end).
- **Sprint goal format:** one sentence stating the demonstrable outcome, not a task list — tasks live in the task board (Rulebook §5.6).

---

## 3. Phase 1 Remainder — Design Closeout (Sprints 1–2)

| Sprint | Goal | Key Tasks | Deliverable |
|---|---|---|---|
| **Sprint 1** | Finalize open technical decisions blocking Phase 2 start | Resolve PRD Open Questions Q-1 (telephony provider selection — trial sandbox signup and evaluation), Q-2/Q-3 (confirm mock DNC/DLT approach is acceptable to guide), Q-4 (finalize seed dataset size with Data & Intelligence owner), Q-5 (confirm final domain assignment per Rulebook §2) | Domain assignment table filled in Project Rulebook §2; telephony provider locked in HLD (D-04 addendum) |
| **Sprint 2** | Development environment ready for all team members | Docker Compose stack running locally for every team member (Rulebook Phase 1 exit criterion); Git repo branch protection configured (`main`/`develop`, per Rulebook §5.1); CI pipeline skeleton (lint + unit test stage) live | Every team member can run the project locally — Rulebook Phase 1 completion checkbox satisfied |

---

## 4. Phase 2 — Core Development (Sprints 3–8)

Maps to PRD Section 4's MVP scope; sequencing follows the Feature Dependency Map (PRD Section 7).

| Sprint | Goal | Key Features (PRD IDs) | Owning Domain (per Rulebook §2) |
|---|---|---|---|
| **Sprint 3** | Lead ingestion pipeline functional | F-2.1–2.4 (Lead/Pre-Lead CRUD, de-dup, extraction), F-1.1–1.2 (Campaign tagging) | Data & Intelligence + Frontend & API Design (API contract) |
| **Sprint 4** | Governance Engine hard rules operational, independent of any agent that will use it | F-11.1–11.6 (DNC, hours, disclosure, RERA, consent, human opt-out), audit log (F-11.9–11.10) | Agent Runtime & System Architecture |
| **Sprint 5** | Agent Runtime + event bus wired; first end-to-end mocked qualification flow | F-3.1, F-3.3 (event bus, Qualification Agent skeleton against mocked telephony), F-3.8 (NBA closed-set logic) | Agent Runtime & System Architecture |
| **Sprint 6** | First real voice pipeline demo call | Voice Service integration (Pipecat/Deepgram/ElevenLabs per HLD §6), F-3.2 full Qualification Agent, mandatory disclosure hard-coded per Agent Architecture §5.2 | Voice Pipeline & External Integrations |
| **Sprint 7** | Property matching live; site visit booking functional | F-4.5–4.7 (embeddings, matching), F-5.1–5.2 (Site Visit Agent, Calendar MCP) | Data & Intelligence + Voice Pipeline & External Integrations |
| **Sprint 8** | Dashboard shows live pipeline; follow-up sequences run | F-12.1–12.2 (Pipeline Kanban, live call status), F-3.5 (Follow-Up Agent), basic CP portal (F-8.1–8.2) | Frontend & API Design |

**Phase 2 exit criterion (per Rulebook §3.2):** a new lead arrives → AI qualification call is placed → transcript stored → lead record updated — fully automated, plus a working demo video of this flow.

---

## 5. Phase 3 — Integration & Testing (Sprints 9–12)

| Sprint | Goal | Key Tasks |
|---|---|---|
| **Sprint 9** | Full module integration | All services communicating per System Architecture §3; Quotation Agent (F-3.6, F-6.1–6.3) wired into the NBA loop; external integrations (Section 2 of Integration Spec) connected to sandbox/mock endpoints |
| **Sprint 10** | Testing sweep — governance and agent evaluation | Execute Testing Strategy §6 (AI Agent Evaluation) and §8 (Governance Compliance Testing) in full; zero-tolerance governance test failures fixed before proceeding |
| **Sprint 11** | Load testing, bug fixes, performance optimization | Execute Testing Strategy §9 (Load Testing); address latency regressions against NFR-PERF-001/002/003 |
| **Sprint 12** | Demo preparation | Restore-from-backup DR drill (Infra & DevOps §7); demo script finalized; demo video recorded (5–10 min, per Rulebook §4.6) |

**Phase 3 exit criterion (per Rulebook §3.3):** complete lead-to-site-visit flow working end-to-end, voice AI demo reliable, all critical (governance-category) bugs fixed, demo video recorded.

---

## 6. Phase 4 — Research Paper & Submission (Sprints 13–16)

| Sprint | Goal | Key Tasks |
|---|---|---|
| **Sprint 13** | Literature review and experimental design finalized | Related work section drafted; experiment plan finalized against Testing Strategy §6/§8 results already collected |
| **Sprint 14** | Experimental results collected and analyzed | Run the full evaluation suite (qualification accuracy, match precision, latency, governance compliance) at final-build quality; tabulate against Vision Document V2 §17/§19 targets |
| **Sprint 15** | Research paper and final report drafted | D-16 (Research Paper, IEEE/Springer format) and D-17 (Final Project Report, institute format) drafted, consolidating all design documents per Rulebook §4.6 |
| **Sprint 16** | Final submission | Presentation slides, final demo video version, repository cleanup and README, final submission of D-16/D-17 |

**Phase 4 exit criterion (per Rulebook §3.4):** research paper and final report submitted, presentation delivered, final demo delivered, repository clean and documented.

---

## 7. Milestone Summary

| Milestone | Sprint | Gate |
|---|---|---|
| M1 — Design Locked | End of Sprint 1 | All D-01–D-12 documents at v1.0+, open questions resolved or explicitly deferred with an owner |
| M2 — Dev Environment Ready | End of Sprint 2 | Rulebook Phase 1 exit criteria met |
| M3 — Governed Core Working | End of Sprint 5 | Lead ingestion + Governance Engine + Agent Runtime skeleton functioning together, even with mocked telephony |
| M4 — First Live Voice Demo | End of Sprint 6 | A real (not mocked) end-to-end voice call with disclosure, qualification, and transcript capture |
| M5 — MVP Feature-Complete | End of Sprint 8 | All P0 features from PRD Section 4 functional (not yet fully tested/hardened) |
| M6 — Governance & Agent Evaluation Passed | End of Sprint 10 | 100% pass on Governance Compliance Tests (Testing Strategy §8); qualification accuracy and match precision targets met or gap documented |
| M7 — Demo-Ready Prototype | End of Sprint 12 | Rulebook Phase 3 exit criteria met |
| M8 — Final Submission | End of Sprint 16 | Rulebook Phase 4 exit criteria met |

---

## 8. Buffer & Contingency

Per Rulebook §4.5's requirement that the plan include buffer, not just an optimistic critical path:

| Risk to Schedule | Buffer Strategy |
|---|---|
| Telephony provider selection (Sprint 1) takes longer than one sprint due to sandbox account approval delays | Sprint 5–6 can proceed with a fully mocked telephony layer (per Integration Spec §4's provider-agnostic seam) without blocking on the final provider decision — the seam was deliberately designed this way |
| Voice pipeline latency target (<800ms) not met on first integration attempt (Sprint 6) | One additional sprint of tuning is absorbed into Sprint 7's buffer before matching work if needed — matching (F-4.x) has no hard dependency on voice latency being finalized, so the two can proceed in parallel if Sprint 6 slips |
| Governance test failures found late (Sprint 10) | Per Security & Compliance §7.2, a governance bug is treated as the team's highest priority — Sprint 11's load-testing work can be delayed in favor of fixing a governance regression, since a passing Governance Compliance Test suite is a harder gate than a load-testing target for this project's core claim |
| A team member becomes unavailable for a sprint (illness, exams, etc.) | Rulebook §2's "no knowledge silos — every module must be understood by at least one person besides the owner" is the primary mitigation; no single sprint should have all its key tasks owned by one person alone |

This buffer strategy is deliberately qualitative rather than a padded date range on every sprint — for a 4-person academic team, the more useful contingency is "what do we deprioritize if we slip" (governance and core agent loop are never deprioritized; analytics depth and CP portal polish are the first things cut) rather than a numeric schedule cushion. This prioritization directly follows the MVP-vs-P1/P2 split already established in PRD Section 4.

---

*NEXUS Project Plan & Sprint Roadmap v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
