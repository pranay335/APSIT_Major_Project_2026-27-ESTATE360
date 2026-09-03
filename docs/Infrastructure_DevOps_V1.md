# NEXUS — Infrastructure & DevOps Document

### Intelligent Automated CRM System for Real Estate

**Document ID:** D-09
**Version:** 1.0
**Status:** Draft
**Date:** September 2026
**Based On:** Vision Document V2.0 (Rev 2), System Architecture V1.0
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
2. [Deployment Model](#2-deployment-model)
3. [Environment Management](#3-environment-management)
4. [CI/CD Pipeline](#4-cicd-pipeline)
5. [Monitoring & Alerting](#5-monitoring--alerting)
6. [Logging Strategy](#6-logging-strategy)
7. [Backup & Disaster Recovery](#7-backup--disaster-recovery)
8. [Cost Estimation](#8-cost-estimation)

---

## 1. Purpose & Scope

Defines how NEXUS is deployed, operated, and monitored. Scoped to an academic-project deployment (single shared staging/demo environment, per HLD Section 8) — this is not a production SRE runbook for a commercial launch, and is written at a level of rigor appropriate to a 4-person student team without dedicated DevOps staff.

---

## 2. Deployment Model

Per System Architecture V1.0 Section 8, all services are containerized via Docker Compose. No Kubernetes/orchestration platform is used — justified by team size and the absence of a genuine multi-node scaling need at academic-project scale.

```
docker-compose.yml
├── api-gateway
├── lead-service
├── agent-runtime
├── voice-service
├── governance-service
├── knowledge-service
├── crm-service
├── cp-service
├── analytics-service
├── scheduler (celery worker + beat)
├── mongodb          (or MongoDB Atlas — managed, see below)
├── qdrant
├── redis
└── frontend
```

**Managed vs. self-hosted:** MongoDB is used via Atlas (managed) rather than a self-hosted container, per the HLD's stated rationale — reduces operational burden for a team without dedicated DevOps capacity. Qdrant and Redis are self-hosted containers since they require no ongoing operational tuning at this scale.

---

## 3. Environment Management

| Environment | Purpose | Notes |
|---|---|---|
| `dev` | Per-developer local environment, run via `docker-compose up` | Uses seed/synthetic data (PRD Open Question Q-4); mocked telephony and DNC registry (PRD Open Question Q-2) |
| `staging` | Shared environment used for integration testing, demo rehearsal, and the guide/panel demo itself | Serves as the de facto "production" for this project — no separate prod environment is provisioned, since there is no live customer base |

**Configuration:** environment variables follow the `NEXUS_<SERVICE>_<VARIABLE>` convention (Project Rulebook §5.5). `.env.example` is committed to the repository with placeholder values; actual `.env` files are never committed (Rulebook §5.5 rule, enforced via `.gitignore` and a pre-commit secret scan).

---

## 4. CI/CD Pipeline (GitHub Actions)

```
On every PR to develop:
  1. Lint (per-service, e.g., ruff/flake8 for Python, ESLint for frontend)
  2. Unit tests (per-service)
  3. Build Docker images (validate Dockerfiles build cleanly)

On merge to develop:
  4. Integration test suite (spins up docker-compose stack in CI runner)
  5. Push images to container registry (tagged with commit SHA)

On merge to main (per Rulebook §5.1 merge-commit strategy):
  6. Deploy to staging (docker-compose pull + up on the staging host)
  7. Smoke test (health-check endpoints on all services)
```

**Gate:** per Definition of Done (Rulebook §6), no PR merges without CI passing — this pipeline is what "CI checks must pass" (Rulebook §5.4, rule 4) refers to operationally.

---

## 5. Monitoring & Alerting

| What | Tool | Alert Condition |
|---|---|---|
| Service health (up/down) | Docker Compose healthchecks + a lightweight status endpoint per service | Any service down >2 minutes → notify team (e.g., a Slack/Discord webhook, TBD by team preference at implementation time) |
| LLM call tracing, cost, latency | Langfuse (per HLD stack choice) | Cost or latency anomaly review is manual (weekly), not automated paging — appropriate for project scale, not a 24/7 on-call system |
| Voice round-trip latency | Logged per call, aggregated | Reviewed against the <800ms target (NFR-PERF-001) during test cycles, not real-time paged |
| Governance Engine availability | Health endpoint, checked by Agent Runtime before dispatch | On failure, system enters Safe Mode (HLD §10) — this is an architectural response, not just a monitoring alert |
| Redis / event bus lag | Consumer group lag metric | Reviewed manually during load testing (D-11); no automated alert threshold defined for this academic scale |

**What this section deliberately does not include:** a 24/7 on-call rotation, PagerDuty-style paging, or SLA-backed incident response — none of these are appropriate or feasible for a student project with no live users depending on uptime outside of demo windows. Monitoring exists to catch problems during development and before/during the demo, not to run a production service.

---

## 6. Logging Strategy

| Log Type | Content | Retention |
|---|---|---|
| Application logs (per service) | Request/response metadata, errors, structured event emissions | 30 days (rotated) |
| Governance decision logs | Not a log file — this is the `GovernanceAuditLog` collection (Database Design §4.11), permanent, immutable, queried via the API (not grepped from files) | Permanent |
| Call transcripts | Stored in `CallRecord.transcript` (MongoDB), not in application log files | Per Database Design §9 retention rules |
| Voice pipeline debug logs (STT/TTS/LLM turn timing) | Used for latency debugging during development | 7 days — high volume, low long-term value |

**Distinction maintained:** compliance-relevant records (governance decisions, call transcripts) live in the application's data model with proper access control and retention rules, never as plain-text application logs — this avoids accidentally under-protecting PII by treating it as ephemeral log output.

---

## 7. Backup & Disaster Recovery

Directly implements Vision Document V2 Section 16.3:

| Data | Backup Method | Retention |
|---|---|---|
| MongoDB (CRM data) | Automated daily backup (Atlas built-in) | 30 days |
| Qdrant (vector embeddings) | Snapshot every 6 hours | Rolling — sufficient to recover from a bad re-embedding run, not a long-term archive |
| Call recordings | Object storage backup | 90 days active, then archived (per VD §16.3) |

**Disaster recovery test:** at least one restore-from-backup drill will be performed before the final demo (Phase 3, per Project Rulebook timeline) to confirm backups are actually restorable, not just written — this is called out explicitly because an untested backup is not a real backup.

**Safe Mode as DR mechanism:** per HLD Section 10 and Vision Document V2 Section 16.2, the primary "disaster recovery" posture for the *agent* (as opposed to the data layer) is Safe Mode — on any critical layer failure, autonomous action halts and staff take over manually. This is cheaper and more appropriate for a student project than building automated failover for the agent runtime itself.

---

## 8. Cost Estimation

Extends the per-interaction cost model already established in Vision Document V2 Section 15 with project-level infrastructure cost context (not a full commercial P&L — this project has no revenue side).

| Component | Estimated Monthly Cost (development + testing phase) | Notes |
|---|---|---|
| LLM API (Claude Sonnet / GPT-4o) | Variable — pay-per-use, budgeted per VD §15's per-call estimate (~₹3–8 per call in LLM reasoning cost) × expected test call volume | Primary variable cost driver |
| Deepgram (STT) | Pay-per-minute, per VD §15 estimate | |
| ElevenLabs (TTS) | Pay-per-character/minute, per VD §15 estimate | |
| Telephony (provider TBD, PRD Q-1) | Sandbox/trial tier expected to cover development and demo call volume | Confirm trial credit limits before committing to a provider |
| MongoDB Atlas | Free/shared tier (M0) sufficient for prototype data volume | Upgrade only if data volume from synthetic testing exceeds free tier limits |
| Qdrant | Self-hosted (free, container only costs compute) | |
| Hosting (staging environment compute) | Low-cost VPS or institute-provided infrastructure, if available | To be confirmed with the guide/institute — an academic project should not assume a commercial cloud budget without confirming what's actually available |
| Langfuse | Free/open-source self-hosted tier | Avoids a paid observability cost line for a project of this scale |

**Note:** this is a rough planning estimate, not a locked budget — actual costs depend on test call volume, which is not yet known (depends on synthetic dataset size, PRD Open Question Q-4) and will be tracked and reconciled during Phase 2–3 of the project timeline.

---

*NEXUS Infrastructure & DevOps Document v1.0 — Group 14 — A. P. Shah Institute of Technology — 2025–2026*
