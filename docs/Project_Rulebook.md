# NEXUS — Project Rulebook & Document Roadmap

### Intelligent Automated CRM System for Real Estate

**Version:** 1.0
**Last Updated:** 18 August 2026
**Group No:** 14
**Institute:** A. P. Shah Institute of Technology
**Department:** Computer Science & Engineering (AI & ML)
**Guide:** Prof. VijayaBharathi Jagan
**Team:** Umesh Phulare | Ved Sawant | Pranay Bhere | Vinay Patil

---

## Table of Contents

| # | Section |
|---|---|
| **1** | [What Is This Document?](#1-what-is-this-document) |
| **2** | [Team Structure & Ownership](#2-team-structure--ownership) |
| **3** | [Year-Long Timeline (4 Quarters)](#3-year-long-timelVine-4-quarters) |
| 3.1 | [Q1 — Research & Design (Months 1–3)](#31-q1--research--design-months-13) |
| 3.2 | [Q2 — Core Development (Months 4–6)](#32-q2--core-development-months-46) |
| 3.3 | [Q3 — Integration & Testing (Months 7–9)](#33-q3--integration--testing-months-79) |
| 3.4 | [Q4 — Research Paper & Final Submission (Months 10–12)](#34-q4--research-paper--final-submission-months-1012) |
| **4** | [Document Roadmap — What We Create Before Code](#4-document-roadmap--what-we-create-before-code) |
| 4.1 | [Master Document List](#41-master-document-list) |
| 4.2 | [Phase 1 — Requirements Documents (What are we building?)](#42-phase-1--requirements-documents-what-are-we-building) |
| 4.3 | [Phase 2 — Architecture & Design Documents (How are we building it?)](#43-phase-2--architecture--design-documents-how-are-we-building-it) |
| 4.4 | [Phase 3 — Engineering Readiness Documents (How do we ship safely?)](#44-phase-3--engineering-readiness-documents-how-do-we-ship-safely) |
| 4.5 | [Phase 4 — Project Management Documents (How do we execute?)](#45-phase-4--project-management-documents-how-do-we-execute) |
| 4.6 | [Phase 5 — Academic Deliverables (Q4)](#46-phase-5--academic-deliverables-q4) |
| 4.7 | [Document Dependency Order](#47-document-dependency-order) |
| 4.8 | [Document Ownership](#48-document-ownership) |
| **5** | [How We Work as a Team](#5-how-we-work-as-a-team) |
| 5.1 | [Git Workflow](#51-git-workflow) |
| 5.2 | [Branch Naming](#52-branch-naming) |
| 5.3 | [Commit Message Format](#53-commit-message-format) |
| 5.4 | [Pull Request Rules](#54-pull-request-rules) |
| 5.5 | [Naming Conventions](#55-naming-conventions) |
| 5.6 | [Weekly Sync Meeting](#56-weekly-sync-meeting) |
| 5.7 | [Code Review Protocol](#57-code-review-protocol) |
| 5.8 | [Conflict Resolution](#58-conflict-resolution) |
| **6** | [Definition of Done](#6-definition-of-done) |
| **7** | [Summary — The Big Picture](#7-summary--the-big-picture) |

---

## 1. What Is This Document?

This is the **rulebook** for the NEXUS project. Every team member reads this before doing anything else.

It answers three questions:

1. **What documents do we create before writing code?** — And why each one matters.
2. **How do we work together?** — Git rules, naming conventions, reviews, meetings.
3. **What does our timeline look like?** — 4 phases across 10 months, clear deliverables per phase.

**Rule:** If something is not defined in this document or in the documents listed here, it is not agreed upon. Don't assume — define it, write it down, get it reviewed.

**What this document does NOT contain:**
- Technology stack decisions (those come from research, finalized in the System Architecture document)
- Coding standards (those are defined after we know what languages and tools we are using)
- Detailed folder structure (that is defined in the System Architecture document)

We do not lock technology choices before completing our research and requirements analysis. The Vision Document provides a direction — the Architecture Document locks the decisions.

---

## 2. Team Structure & Ownership

The following domains need to be divided among team members. Each member should own **one or two primary domains**. Assignment will be finalized after the team discusses strengths and preferences.

**Domains to divide:**

| # | Domain | What It Covers |
|---|---|---|
| 1 | Agent Runtime & System Architecture | AI agent reasoning, governance engine, overall system design, DevOps |
| 2 | Voice Pipeline & External Integrations | Real-time voice processing, telephony, third-party API integrations |
| 3 | Frontend & API Design | User-facing dashboard, portals, UI/UX design, API contract design |
| 4 | Data & Intelligence | Database design, vector search, RAG pipeline, document processing, analytics |

**Assignment table** *(to be filled by the team):*

| Domain | Assigned To |
|---|---|
| Agent Runtime & System Architecture | *TBD* |
| Voice Pipeline & External Integrations | *TBD* |
| Frontend & API Design | *TBD* |
| Data & Intelligence | *TBD* |

**Ownership rules (apply once assigned):**
- Every module, file, and document has **one primary owner** — the person accountable for its quality.
- Any team member can contribute to any part of the project via a Pull Request.
- The **owner** of the affected area must **review and approve** before merge.
- No knowledge silos — every module must be understood by at least one person besides the owner.

---

## 3. Project Timeline (July 2025 → April 2026)

**Duration:** 10 months
**Start:** July 2025
**Submission Deadline:** March / April 2026

```
         Jul     Aug     Sep     Oct     Nov     Dec     Jan     Feb     Mar     Apr
  2025:  ├───────────────────┼───────────────────┼─────────────┼─────────────┤  2026
          Phase 1: RESEARCH    Phase 2: CORE       Phase 3:      Phase 4:
          & DESIGN             DEVELOPMENT         INTEGRATE     PAPER &
          (3 months)           (3 months)           & TEST       SUBMIT
                                                   (2 months)   (2 months)
```

---

### 3.1 Phase 1 — Research & Design (July – September 2025)

**Duration:** 3 months
**Goal:** Understand the problem, research solutions, create all design documents, set up the development environment. **No code until the design is locked.**

| Month | What Gets Done |
|---|---|
| **July 2025** | Vision Document ✅, Project Rulebook ✅, PRD, SRS |
| **August 2025** | Use Cases, System Architecture (HLD), Database Design, Agent Architecture |
| **September 2025** | API Specification, UI/UX Wireframes, Remaining readiness documents, Infrastructure setup, Dev environment ready |

**Phase 1 is complete when:**
- [ ] All documents from the roadmap (Section 4) are created (at least v1.0)
- [ ] Technology stack is researched, evaluated, and locked in the System Architecture document
- [ ] Git repository is set up with branch protection
- [ ] Every team member can run the project locally

---

### 3.2 Phase 2 — Core Development (October – December 2025)

**Duration:** 3 months
**Goal:** Build the core system — working backend, working frontend, working AI agent, working voice pipeline. Not polished, but functional end-to-end.

| Month | What Gets Done |
|---|---|
| **October 2025** | Backend API (Lead CRUD, Campaign CRUD), database live, frontend scaffolded, authentication |
| **November 2025** | Agent runtime (qualification flow), voice pipeline (first working demo call), property matching with sample data |
| **December 2025** | Dashboard (pipeline view, lead detail, analytics stubs), governance engine, follow-up automation, CP portal (basic) |

**Phase 2 is complete when:**
- [ ] A new lead arrives → AI qualification call is placed → transcript stored → lead record updated — fully automated
- [ ] Frontend dashboard shows live pipeline data
- [ ] At least one demo video showing end-to-end flow

---

### 3.3 Phase 3 — Integration & Testing (January – February 2026)

**Duration:** 2 months (compressed — requires disciplined execution in Phase 2)
**Goal:** Connect all modules, test everything, fix bugs, handle edge cases, optimize performance.

| Month | What Gets Done |
|---|---|
| **January 2026** | Full module integration (all modules communicating), external integrations live, complete lead-to-booking flow, testing begins (unit, integration, agent evaluation) |
| **February 2026** | Bug fixes, performance optimization, final polish, demo preparation, complete working prototype, demo video recorded |

**Phase 3 is complete when:**
- [ ] Complete lead-to-booking flow working end-to-end
- [ ] Voice AI demo call working reliably
- [ ] All critical bugs fixed
- [ ] Demo video recorded (5–10 min walkthrough)

---

### 3.4 Phase 4 — Research Paper & Final Submission (March – April 2026)

**Duration:** 2 months
**Goal:** Write the research paper, prepare all academic deliverables, submit everything.

| Month | What Gets Done |
|---|---|
| **March 2026** | Research paper draft, literature review complete, experimental results collected (benchmarks, accuracy metrics), final project report writing begins |
| **April 2026** | Research paper finalized and submitted, final project report submitted, presentation delivered, final demo to guide/panel, code repository cleaned and documented |

**Phase 4 is complete when:**
- [ ] Research paper submitted (IEEE/Springer format)
- [ ] Final project report submitted (institute format)
- [ ] Presentation delivered
- [ ] Demo video final version ready
- [ ] Repository is clean, documented, and has a complete README

---

## 4. Document Roadmap — What We Create Before Code

This is the core of this document. Every document listed below must be created **before** the team starts writing production code. Each document serves a specific purpose — skip one and you create gaps that cause confusion during development.

---

### 4.1 Master Document List

| ID | Document | Purpose (one line) | Phase | Status |
|---|---|---|---|---|
| D-00 | Vision Document | What problem we solve and what the product looks like | Requirements | ✅ Done |
| D-01 | Product Requirements Document (PRD) | What features we build, in what priority | Requirements | ✅ Done |
| D-02 | Software Requirements Specification (SRS) | Formal, testable requirements — the engineering contract | Requirements | ✅ Done |
| D-03 | Use Case & User Story Document | Every user interaction, step by step | Requirements | ✅ Done |
| D-04 | System Architecture Document (HLD) | Technical blueprint — services, data flows, tech stack decisions | Design | ✅ Done |
| D-05 | Database Design Document | Every entity, field, relationship, and index | Design | ✅ Done |
| D-06 | API Specification | Every API endpoint — the frontend-backend contract | Design | ✅ Done |
| D-07 | Agent Architecture Document | How the AI agent thinks, acts, remembers, and is governed | Design | ✅ Done |
| D-08 | UI/UX Design Document | Every screen, every user flow, every component | Design | ✅ Done |
| D-09 | Infrastructure & DevOps Document | How we deploy, monitor, and operate the system | Readiness | ✅ Done |
| D-10 | Security & Compliance Document | Authentication, authorization, data protection, regulatory compliance | Readiness | ✅ Done |
| D-11 | Testing Strategy Document | How every layer of the system is tested | Readiness | ✅ Done |
| D-12 | Integration Specification | Every external system integration in full detail | Readiness | ✅ Done |
| D-13 | Project Plan & Sprint Roadmap | Sprint-by-sprint breakdown with milestones | Management | ✅ Done |
| D-14 | Risk Register | Everything that could go wrong and how we mitigate it | Management | ✅ Done |
| D-15 | Project Rulebook | How the team works (this document) | Management | ✅ Done |
| D-16 | Research Paper | Academic paper for conference submission | Academic (Q4) | ⬜ (deferred — written after system is built and tested) |
| D-17 | Final Project Report | Complete project documentation for institute submission | Academic (Q4) | ⬜ (deferred — written after system is built and tested) |

**All documents are stored in:** `docs/` folder at the project root.
**Naming format:** `<Title>_V<version>.md` — e.g., `SRS_V1.md`, `Database_Design_V2.md`

**v1.0 filenames actually used:** `PRD_V1.md`, `SRS_V1.md`, `Use_Cases_V1.md`, `System_Architecture_V1.md`, `Database_Design_V1.md`, `API_Specification_V1.md`, `Agent_Architecture_V1.md`, `UIUX_Design_V1.md`, `Infrastructure_DevOps_V1.md`, `Security_Compliance_V1.md`, `Testing_Strategy_V1.md`, `Integration_Specification_V1.md`, `Project_Plan_V1.md`, `Risk_Register_V1.md`.

---

### 4.2 Phase 1 — Requirements Documents (What are we building?)

These documents translate the vision into concrete, testable requirements that every team member can work from.

---

#### D-01: Product Requirements Document (PRD)

**Why this matters:** The Vision Document says *what the product looks like*. The PRD says *what features are we actually building, and which ones come first*. Without this, the team will argue about scope during development.

**What it contains:**
- Feature list for every module, each labeled with priority:
  - **P0** = Must have for MVP (without this, the project doesn't work)
  - **P1** = Should have (important but the demo works without it)
  - **P2** = Nice to have (if time permits)
- User stories in the format: *"As a [role], I want [action], so that [outcome]"*
- Acceptance criteria for every feature — measurable conditions that define "this feature is done"
- **MVP scope** — the exact set of features that ship by end of Q3
- Feature dependency map — which features need to be built before others
- What is explicitly out of scope

**Why you can't skip this:** Without a PRD, every developer has a different idea of what "done" looks like. The PRD is the agreement.

---

#### D-02: Software Requirements Specification (SRS)

**Why this matters:** The PRD speaks in user-facing language ("the system qualifies leads automatically"). The SRS speaks in engineering language ("the system shall extract budget, configuration, location, and timeline from a voice transcript and store them as structured fields in the Lead record within 5 seconds of call completion"). This is the contract between what the product team wants and what the engineering team builds.

**What it contains:**
- **Functional Requirements** — Numbered, testable statements for every system behavior (FR-001, FR-002, ... potentially hundreds)
- **Non-Functional Requirements** — Performance targets, scalability limits, availability, latency thresholds, security requirements
- **Constraints** — Regulatory (RERA, DNC, TRAI, DPDP Act), business, technical
- **Assumptions and dependencies**

**Why you can't skip this:** Without an SRS, there is no way to test whether the system is correct. The SRS is what your test cases are written against.

---

#### D-03: Use Case & User Story Document

**Why this matters:** The PRD lists features. The Use Case document shows *how those features work in practice* — step by step, for every actor, including what happens when things go wrong.

**What it contains:**
- **Use Case Diagrams** — Visual diagrams showing all actors (Buyer, Sales Agent, Manager, Channel Partner, AI Agent) and their interactions with the system
- **Detailed Use Cases** — For every major flow:
  - Preconditions (what must be true before this flow starts)
  - Main flow (happy path, step by step)
  - Alternate flows (what if the buyer doesn't answer? what if the lead is a duplicate?)
  - Exception flows (what if the AI fails mid-call? what if an external API is down?)
  - Postconditions (what is true after this flow completes)
- **User Journey Maps** — End-to-end journeys for each persona:
  - Buyer: Inquiry → Call → Site visit → Quotation → Booking → Support
  - Sales Agent: Login → View leads → Handle escalation → Close deal
  - Channel Partner: Register → Submit referral → Track lead → View commission
  - Manager: View pipeline → Approve discount → Review analytics

**Why you can't skip this:** Features don't exist in isolation — they exist in flows. This document catches the edge cases and failure scenarios that the PRD misses.

---

### 4.3 Phase 2 — Architecture & Design Documents (How are we building it?)

These documents define the technical design. After these are complete, a developer should be able to pick up any module and start coding without asking "how should I build this?"

---

#### D-04: System Architecture Document (HLD)

**Why this matters:** This is the technical blueprint of the entire system. It answers: What services exist? How do they talk to each other? What technology do we use and why? How does data flow from one end to the other? **This is where the technology stack gets finalized** — after research and evaluation, not before.

**What it contains:**
- Architecture overview diagram — all services, databases, queues, external APIs
- Service decomposition — what services exist, what each one owns, how they communicate
- Data flow diagrams — lead ingestion flow, voice call flow, follow-up flow, booking flow
- Event architecture — what events are published, who subscribes (e.g., `lead.created`, `call.completed`)
- **Technology stack decisions with justification** — for every technology choice, document what alternatives were evaluated and why this one was selected
- External integration points — telephony, messaging, calendar, portals
- Deployment architecture — containerization, orchestration, environments
- Scalability design — how the system handles peak load

**Why you can't skip this:** Without an HLD, each team member makes their own architectural decisions in isolation. The result is a system that doesn't fit together.

---

#### D-05: Database Design Document

**Why this matters:** Every module reads and writes data. If the data model is wrong or ambiguous, every module is broken. This document is the single source of truth for what data exists, how it is structured, and how entities relate to each other.

**What it contains:**
- Entity-Relationship Diagram (ERD) — visual diagram of all entities and relationships
- Full schema for every entity:
  - Lead, Pre-Lead, Deal, Contact, Campaign, Child Campaign
  - Property Project, Property Listing (Unit), Inventory
  - Site Visit, Quotation, Booking, Payment Plan, Payment Record
  - Channel Partner, Commission
  - Support Ticket, Governance Audit Log
  - User, Role, Permission
  - Call Record, Conversation Memory
- For each entity: all fields, data types, required/optional, relationships, indexes
- Embedding vs. referencing decisions (for document databases)
- Vector database collection designs (for semantic search)
- Caching strategy — what is cached, for how long

**Why you can't skip this:** A wrong data model means rewriting code. Getting the schema right before writing code saves weeks of rework.

---

#### D-06: API Specification

**Why this matters:** The frontend team and the backend team need a contract — "I will send you this request, you will return this response." Without this contract, the frontend and backend are built against different assumptions and break when connected.

**What it contains:**
- Every REST API endpoint:
  - HTTP method, URL path, request body, response body, error responses
  - Authentication requirements
  - Input validation rules
- Endpoints grouped by domain: Auth, Leads, Campaigns, Calls, Site Visits, Quotations, Bookings, Channel Partners, Support, Analytics, Governance
- WebSocket / real-time event definitions (for live dashboard updates)
- Inbound webhook payload schemas (from property portals, messaging APIs)

**Why you can't skip this:** Frontend and backend development can happen in parallel only if the API contract is agreed upon upfront. Without it, integration becomes a nightmare.

---

#### D-07: Agent Architecture Document

**Why this matters:** NEXUS is not a regular CRUD application — its core value is the autonomous AI agent. This document defines how the agent thinks, plans, acts, remembers, and is governed. This is the most unique and critical design document for this project.

**What it contains:**
- Agent taxonomy — what distinct agents exist, what each one does, how they relate
- State machine designs — the reasoning graphs (nodes, edges, conditional routing)
- Tool registry — every tool the agent can invoke (CRM read/write, calendar, email, search, etc.), with input/output schemas and permission levels
- Prompt architecture — system prompts, dynamic context injection, how prompts are versioned and tested
- Memory architecture — what the agent remembers within a session vs. across sessions, how old memories are summarized
- RAG pipeline design — what documents are ingested, how they are chunked, embedded, retrieved, and ranked
- Governance integration — at which points in the reasoning flow does the compliance engine check the agent's proposed action
- Fallback and error handling — what happens when the AI fails, hallucinates, or times out
- Evaluation framework — how agent quality is measured and tested

**Why you can't skip this:** Without this document, the agent implementation will be ad-hoc, impossible to debug, and impossible to evaluate. This is the difference between a demo that works sometimes and a system that works reliably.

---

#### D-08: UI/UX Design Document

**Why this matters:** The frontend is what users actually see and interact with. If the screens, flows, and interactions are not designed before coding, the frontend will be built by trial and error — slow and inconsistent.

**What it contains:**
- Site maps — page hierarchy for each portal (CRM Dashboard, CP Portal, Buyer Support Portal)
- Wireframes — layout for every screen
- User flow diagrams — step-by-step flows for key tasks (create lead, schedule visit, approve quotation)
- Design system — colors, typography, spacing, component definitions (buttons, forms, cards, tables, modals, status badges)
- Responsive design — how layouts adapt to different screen sizes
- Real-time update design — what updates live on the dashboard vs. what requires a refresh

**Why you can't skip this:** Building UI without wireframes means rebuilding it 3 times. Designing first, building once.

---

### 4.4 Phase 3 — Engineering Readiness Documents (How do we ship safely?)

---

#### D-09: Infrastructure & DevOps Document

**What it contains:** How the system is deployed (containers, orchestration), CI/CD pipeline design (automated lint, test, build, deploy), environment management (dev/staging/production), monitoring and alerting, logging strategy, backup and disaster recovery, cost estimation.

**Why it matters:** Without this, deployment is manual, inconsistent, and unreliable. CI/CD catches bugs before they reach production.

---

#### D-10: Security & Compliance Document

**What it contains:** Authentication and authorization design, role-based access control (who can do what), data encryption (at rest and in transit), PII handling, regulatory compliance rules (RERA, DNC, TRAI calling hours, DPDP Act 2023), incident response plan.

**Why it matters:** A single compliance violation (calling a DNC number, missing a RERA disclosure) can result in regulatory penalties. Security must be designed in, not bolted on.

---

#### D-11: Testing Strategy Document

**What it contains:** How every layer is tested — unit tests, integration tests, API contract tests, AI agent evaluation tests (synthetic test calls, adversarial scenarios), voice pipeline tests (latency, accuracy), load tests, governance compliance tests.

**Why it matters:** An untested AI agent is a liability. This document defines how you prove the system works correctly and doesn't break when you change something.

---

#### D-12: Integration Specification

**What it contains:** For every external system (property portals, messaging APIs, telephony, calendar, email, voice services) — the exact API contracts, authentication methods, payload schemas, rate limits, error handling, and data field mappings.

**Why it matters:** External integrations are where most bugs and delays happen. Documenting them upfront prevents "it worked in testing but breaks in production" surprises.

---

### 4.5 Phase 4 — Project Management Documents (How do we execute?)

---

#### D-13: Project Plan & Sprint Roadmap

**What it contains:** Sprint-by-sprint breakdown (2-week sprints), each with a goal, tasks, dependencies, and deliverables. Milestone dates. Task assignment per sprint. Buffer and contingency built in.

**Why it matters:** Without a sprint plan, work is uncoordinated and deadlines sneak up. The plan turns a 12-month project into manageable 2-week chunks.

---

#### D-14: Risk Register

**What it contains:** Every identified risk — probability, impact, mitigation strategy, and owner. Common risks: API rate limits during demo, voice latency issues, integration delays, scope creep, team availability.

**Why it matters:** If you identify risks early, you can mitigate them. If you discover them late, they become crises.

---

### 4.6 Phase 5 — Academic Deliverables (Q4)

These are created in Q4 after the system is built and tested.

| Document | Format | What It Contains |
|---|---|---|
| **D-16: Research Paper** | IEEE / Springer conference format | Problem statement, related work, system architecture, methodology, experiments, results, conclusion |
| **D-17: Final Project Report** | Institute format (80–120 pages) | All design documents consolidated, implementation details, screenshots, test results, future scope |
| **Presentation Slides** | 15–20 slides | Problem → Solution → Architecture → Demo → Results → Future Work |
| **Demo Video** | MP4 (5–10 minutes) | Narrated walkthrough of the complete system |
| **User Manual** | PDF / Markdown | Installation, configuration, and usage guide |
| **README.md** | Markdown (repo root) | Project overview, setup instructions, architecture diagram, team credits |

---

### 4.7 Document Dependency Order

Create documents in this order. A document lower in the tree depends on documents above it.

```
D-00 Vision Document ✅
 │
 ├──► D-01 PRD (prioritize features, define MVP)
 │     │
 │     ├──► D-02 SRS (formalize requirements)
 │     │     │
 │     │     ├──► D-04 System Architecture / HLD (research tech, design system)
 │     │     │     │
 │     │     │     ├──► D-05 Database Design
 │     │     │     ├──► D-06 API Specification
 │     │     │     ├──► D-07 Agent Architecture
 │     │     │     ├──► D-09 Infrastructure & DevOps
 │     │     │     └──► D-10 Security & Compliance
 │     │     │
 │     │     └──► D-13 Project Plan & Sprint Roadmap
 │     │
 │     └──► D-03 Use Cases & User Stories
 │           │
 │           └──► D-08 UI/UX Design
 │
 ├──► D-11 Testing Strategy (after all Phase 2 docs)
 ├──► D-12 Integration Specification (after HLD + Agent Architecture)
 └──► D-14 Risk Register (after Project Plan)

 D-15 Project Rulebook ✅ (this document — created at the start)
```

**Parallelism:** Once D-04 (HLD) is complete, documents D-05, D-06, D-07, D-09, D-10 can be worked on **in parallel** by different team members.

---

### 4.8 Document Ownership

Each document should be owned by the member(s) whose domain it falls under. The table below shows which domain each document relates to — **assign names once domains are divided** (see Section 2).

| Document | Related Domain | Primary Author | Reviewer(s) |
|---|---|---|---|
| D-01 PRD | All domains | Full Team | Guide |
| D-02 SRS | All domains (split by module) | Full Team | Cross-review |
| D-03 Use Cases | All domains (split by persona) | Full Team | Cross-review |
| D-04 System Architecture (HLD) | Agent Runtime & System Architecture | *TBD* | Full Team |
| D-05 Database Design | Data & Intelligence | *TBD* | *TBD* |
| D-06 API Specification | Frontend & API Design + System Architecture | *TBD* | *TBD* |
| D-07 Agent Architecture | Agent Runtime & System Architecture | *TBD* | *TBD* |
| D-08 UI/UX Design | Frontend & API Design | *TBD* | Full Team |
| D-09 Infrastructure & DevOps | Agent Runtime & System Architecture | *TBD* | Full Team |
| D-10 Security & Compliance | Agent Runtime & System Architecture | *TBD* | *TBD* |
| D-11 Testing Strategy | All domains (split by layer) | Full Team | Cross-review |
| D-12 Integration Spec | Voice Pipeline & Data & Intelligence | *TBD* | *TBD* |
| D-13 Project Plan | All domains | Full Team | Guide |
| D-14 Risk Register | All domains | Full Team | Guide |
| D-16 Research Paper | All domains | Full Team | Guide |
| D-17 Final Project Report | All domains | Full Team | Guide |

---

## 5. How We Work as a Team

### 5.1 Git Workflow

- **Single monorepo** for the entire project (code + documents, everything in one repository).
- **Two protected branches:**
  - `main` — Production-ready code. Never commit directly. Only receives merges from `develop`.
  - `develop` — Integration branch. All feature branches merge here first.
- **All work happens on feature branches** created from `develop`.
- **Every change goes through a Pull Request.** No direct commits to `main` or `develop`.

---

### 5.2 Branch Naming

**Format:** `<type>/<short-description>` — lowercase, hyphens, 3–5 words max.

| Type | When to Use | Example |
|---|---|---|
| `feature/` | New feature | `feature/lead-crud-api` |
| `fix/` | Bug fix | `fix/duplicate-lead-detection` |
| `docs/` | Documentation | `docs/srs-v1-draft` |
| `refactor/` | Code restructuring | `refactor/memory-schema` |
| `hotfix/` | Urgent production fix | `hotfix/dnc-check-bypass` |
| `experiment/` | Research / spike (may be discarded) | `experiment/voice-provider-comparison` |

---

### 5.3 Commit Message Format

```
<type>(<scope>): <short description>
```

| Type | Meaning | Example |
|---|---|---|
| `feat` | New feature | `feat(backend): add lead creation endpoint` |
| `fix` | Bug fix | `fix(agent): handle timeout during call` |
| `docs` | Documentation | `docs(srs): add site visit requirements` |
| `test` | Adding tests | `test(backend): add lead dedup tests` |
| `refactor` | Restructuring | `refactor(db): normalize campaign schema` |
| `chore` | Build, CI, deps | `chore(infra): add linting to CI pipeline` |

**Rules:**
- Imperative mood: "add", not "added" or "adds"
- Max 72 characters in the subject line
- No period at the end

---

### 5.4 Pull Request Rules

1. **Every change goes through a PR** — no exceptions.
2. **PR description must include:**
   - What this PR does (2–3 sentences)
   - Related document or issue reference (e.g., "Implements FR-023 from SRS")
   - Screenshots (if UI change)
   - How to test it
3. **Minimum 1 reviewer** — the owner of the affected area.
4. **All CI checks must pass** before merge.
5. **The reviewer merges**, not the author.
6. **Keep PRs small** — max ~400 lines changed. If larger, split into smaller PRs.

**Merge strategy:**
- Feature → `develop`: **Squash and merge** (clean history)
- `develop` → `main`: **Merge commit** (preserve milestone boundary)

---

### 5.5 Naming Conventions

These are the rules for naming things consistently across the project. Language-specific conventions (Python, JavaScript, database fields) will be defined in the System Architecture document (D-04) after the tech stack is finalized.

**Files & Folders:**

| What | Convention | Example |
|---|---|---|
| Documents | `Title_Case_VN.md` | `SRS_V1.md`, `Database_Design_V2.md` |
| Diagrams | `Title_Case_Diagram_Description.png` | `System_Architecture_Diagram_Overview.png` |
| Config files | lowercase, dotfiles | `.env`, `.gitignore` |
| Folders | lowercase, underscores if needed | `docs/`, `diagrams/` |

**Environment Variables:**

| Format | Example |
|---|---|
| `NEXUS_<SERVICE>_<VARIABLE>` | `NEXUS_MONGO_URI`, `NEXUS_APP_PORT`, `NEXUS_JWT_SECRET` |

**Rules:**
- Never commit `.env` files to Git. Use `.env.example` with placeholder values.
- Every environment variable used in code must be listed in `.env.example`.

**API Endpoints:**

| Rule | Example |
|---|---|
| Base path: `/api/v1/` | `/api/v1/leads` |
| Plural nouns, kebab-case | `/api/v1/site-visits`, `/api/v1/channel-partners` |
| Use HTTP methods, not verbs in URL | ✅ `POST /api/v1/leads` · ❌ `/api/v1/create-lead` |
| Nested resources | `/api/v1/leads/{lead_id}/site-visits` |

---

### 5.6 Weekly Sync Meeting

**When:** Once per week (agree on a fixed day/time)
**Duration:** 30–45 minutes

**Each member answers:**
1. What did I complete this week? (with PR links or document drafts)
2. What am I working on next week?
3. What is blocking me?

**After the sync:**
- Update the task board
- Prioritize blockers
- Update document status in Section 4.1 if any document was completed

---

### 5.7 Code Review Protocol

| Rule | Details |
|---|---|
| Response time | Review PRs within 24 hours |
| Tone | Constructive. Suggest improvements, don't criticize. |
| What to check | Logic, naming conventions, error handling, security (no secrets), tests |
| Approval | Use GitHub's "Approve" button — don't just comment "LGTM" |
| Blocking | If something is wrong, use "Request Changes" with a clear explanation |

---

### 5.8 Conflict Resolution

- **Code conflict:** Communicate before both editing the same file. One finishes first, the other rebases.
- **Design disagreement:** Each person writes 3–5 bullets on their approach. Discuss in weekly sync. Module owner makes the final call. Decision is documented.
- **Scope disagreement:** New feature requests go through the PRD — propose → team vote → guide approval → update PRD.

---

## 6. Definition of Done

A task is **"Done"** only when ALL of the following are true:

| # | Criterion |
|---|---|
| 1 | Code is written and follows the agreed naming conventions |
| 2 | Code passes lint and format checks |
| 3 | Tests are written and passing |
| 4 | Code is committed with a proper commit message |
| 5 | PR is created with description, test instructions, and screenshots (if UI) |
| 6 | PR is reviewed and approved by the module owner |
| 7 | PR is merged into `develop` |
| 8 | CI pipeline passes after merge |
| 9 | Relevant documentation is updated (if the change affects an API, schema, or architecture) |
| 10 | Task board is updated |

---

## 7. Summary — The Big Picture

### What is NEXUS?

NEXUS is an **Autonomous AI-Powered CRM for Real Estate**. It replaces manual, disconnected sales processes with an AI agent that autonomously handles the complete lead-to-deal lifecycle — from the moment a customer inquiry arrives, through qualification, site visit scheduling, quotation, booking, and post-booking support — with built-in governance, compliance, and full institutional memory.

### How are we building it?

**We do NOT start coding before we finish designing.** The project follows this flow:

```
UNDERSTAND → DESIGN → BUILD → TEST → PUBLISH
```

### What documents do we create?

| # | Document | One-Line Purpose |
|---|---|---|
| D-00 | Vision Document ✅ | The problem, the solution, the big picture |
| D-01 | PRD | What features we build, in what priority |
| D-02 | SRS | Formal, testable engineering requirements |
| D-03 | Use Cases | Every user interaction, step by step |
| D-04 | System Architecture (HLD) | Technical blueprint — services, tech stack, data flows |
| D-05 | Database Design | Every entity, field, and relationship |
| D-06 | API Specification | Every endpoint — the frontend-backend contract |
| D-07 | Agent Architecture | How the AI agent thinks, acts, remembers, and is governed |
| D-08 | UI/UX Design | Every screen and user flow |
| D-09 | Infrastructure & DevOps | Deployment, CI/CD, monitoring, backups |
| D-10 | Security & Compliance | Auth, data protection, regulatory rules |
| D-11 | Testing Strategy | How every layer is tested |
| D-12 | Integration Spec | Every external system integration in detail |
| D-13 | Project Plan | Sprint-by-sprint breakdown |
| D-14 | Risk Register | What could go wrong and how we handle it |
| D-15 | Project Rulebook ✅ | How the team works (this document) |
| D-16 | Research Paper | Academic paper (Q4) |
| D-17 | Final Project Report | Institute submission (Q4) |

### What does our timeline look like?

| Phase | When | Focus | Outcome |
|---|---|---|---|
| **Phase 1** | Jul – Sep 2025 | Research & Design | All documents complete, tech stack locked, dev environment ready |
| **Phase 2** | Oct – Dec 2025 | Core Development | Working backend, frontend, agent, and voice pipeline |
| **Phase 3** | Jan – Feb 2026 | Integration & Testing | Complete working prototype, all modules connected, demo-ready |
| **Phase 4** | Mar – Apr 2026 | Paper & Submission | Research paper submitted, project report submitted, final demo delivered |

### How do we work?

- **Git:** Feature branches → Pull Requests → Code review → Merge to `develop` → Release to `main`
- **Meetings:** Weekly sync (30–45 min) — what's done, what's next, what's blocking
- **Reviews:** Every PR reviewed within 24 hours by the module owner
- **Rule:** When in doubt, check this document. If it's not here, define it, write it down, get it reviewed.

---

*This is a living document. Changes require a PR to `docs/Project_Rulebook.md` with approval from at least 2 team members.*

---

**NEXUS Project Rulebook v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026**
