# Estate360

**A governance-first, AI-assisted real estate CRM.**
Final Year Major Project, 2026–27 — A. P. Shah Institute of Technology, Group 14.

Estate360 runs the real-estate sales pipeline — **Campaign → Lead → Qualification → Deal → Site Visit → Quotation → Booking** — with a deterministic compliance engine (DNC, TRAI calling hours, consent, discount/high-value approval) enforced on every sensitive action, not bolted on after the fact.

---

## Table of contents

- [What's actually implemented](#whats-actually-implemented)
- [Lead lifecycle](#lead-lifecycle)
- [Campaign management](#campaign-management)
- [Lead intake](#lead-intake)
- [Lead scoring](#lead-scoring)
- [AI conversation](#ai-conversation-the-conversation-brain)
- [Multi-agent architecture](#multi-agent-architecture)
- [Follow-up agent](#follow-up--nurture-agent)
- [Autonomy foundation](#autonomy-foundation)
- [Site-visit automation](#site-visit-automation)
- [Quotation automation](#quotation-automation)
- [Booking automation](#booking-automation)
- [Stall handling](#stall-handling)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Running the tests](#running-the-tests)
- [API overview](#api-overview)
- [Governance engine](#governance-engine)
- [Design system](#design-system)
- [Known limitations & roadmap](#known-limitations--roadmap)
- [Documentation](#documentation)

---

## What's actually implemented

This repo is deliberately honest about scope — nothing below is aspirational; it's what runs today, backed by a backend test suite of **585 tests across 52 files**.

| Module | Status |
|---|---|
| Campaigns (Parent/Child hierarchy, approval workflow, UTM/offline/referral attribution, performance & funnel analytics) | ✅ Full |
| Campaign approval rules (a child waits for its parent's approval; rejecting a parent archives its children) | ✅ Full |
| Campaign spend tracking with validation (never above the allocated budget) | ✅ Full |
| **Campaign Optimization Agent** — which campaigns work, why, and where an underperformer's budget should go | ✅ Full — deterministic and explainable, no LLM |
| Leads (intake, deduplication, per-channel consent, Pre-Lead touchpoint history) | ✅ Full |
| **Explainable Lead Score & Win Probability** — a per-factor breakdown that sums to the score; hidden until the first contact | ✅ Full — deterministic, see [Lead scoring](#lead-scoring) |
| **Lead lifecycle** (10-stage pipeline + Nurturing/Lost, automatic progression, stage history, legacy-data migration) | ✅ Full |
| Lead intake from a Google Form (stands in for Meta/Instagram lead forms) | ✅ Full — via an Apps Script bridge, see [Lead intake](#lead-intake) |
| Governance Engine (6 deterministic hard rules, audit log, summary dashboard) | ✅ Full |
| Deals (auto-created on Qualified, stage transitions mirrored to the lead, stall detection) | ✅ Full |
| Property Inventory (Projects/Units, price history, availability) | ✅ Full |
| Property Matching (structured attribute scoring against real inventory) | ✅ Full |
| Site Visits (booking, attendance, feedback) | ✅ Full — manual controls remain as a human override |
| **Site-visit automation (Phase B)** — offers the lead real time slots, books their choice, reminds them, collects the site head's review and the lead's feedback, reads both together, and completes the visit with a summary | ✅ See [Site-visit automation](#site-visit-automation) |
| Quotations (versioning, discount-approval gate, dispatch, **buyer approval**) | ✅ Full — manual creation remains |
| **Quotation automation (Phase C)** — drafts a quotation with a PDF after a good visit, waits for a person to confirm it, forwards it to the lead on WhatsApp and email, and handles their approval, change requests and silence | ✅ See [Quotation automation](#quotation-automation) |
| Bookings (payment schedule, installments, human dispatch-confirmation gate) | ✅ Full — manual creation remains |
| **Booking automation (Phase D)** — sends the booking form after the buyer approves, creates the booking once a person confirms it, forwards the confirmation, then runs payment reminders, reported-payment verification and completion | ✅ See [Booking automation](#booking-automation) |
| **AI Qualification conversation (the "Conversation Brain")** — an LLM-driven text conversation that qualifies a lead, extracts their preferences, and moves the stage on the outcome | ✅ Full as a text channel — see [AI conversation](#ai-conversation-the-conversation-brain) |
| Preference extraction | ✅ Done inside the conversation (configuration, budget, location, timeline) — not yet from a lead's original free-text inquiry |
| Communication timeline (every conversation, with transcript, outcome and stage change) | ✅ On the Lead page |
| **Orchestrator** — the central agent that picks one next action per lead and routes it to a specialist | ✅ Shown as the **Next action** card on the Lead page — see [Multi-agent architecture](#multi-agent-architecture) |
| **Autonomy foundation (Phase A)** — scheduler with a kill switch, escalation **Inbox**, secure **lead portal** links, a governed **channel layer** (email via SMTP, simulated WhatsApp), consent on by default | ✅ See [Autonomy foundation](#autonomy-foundation). Plan and status: [`docs/AUTONOMY_PLAN.md`](docs/AUTONOMY_PLAN.md) |
| **Stall handling (Phase E)** — a details request for quiet early-stage leads (with automatic Nurturing), escalations for Qualified leads that can't progress, stalled-deal tracking, one shared chase cadence | ✅ See [Stall handling](#stall-handling) |
| Voice calls (telephony, speech-to-text, text-to-speech) | ⏳ Being built separately on another branch — the brain is channel-agnostic so it can plug in |
| **Follow-up / Nurture Agent** — re-engages Nurturing leads on a cadence, on a consented channel, with an LLM-drafted message | ✅ Sends automatically when autonomy is on (otherwise drafts a person sends); see [Follow-up agent](#follow-up--nurture-agent) |
| Old "Run Qualification Agent (mock)" button and the auto-run on lead creation | ⚠️ Still the simulated step-by-step version (kept for now); governance on it is real |
| Property vector/semantic search | ❌ Not built — no embedding provider configured; matching is deterministic structured filtering instead |
| CP Portal, CRM automations, Analytics service, Scheduler, MCP | ❌ Scaffolded only (`app/services/*/`, empty modules) — not wired to any route |
| Auth | ⚠️ Single hardcoded admin session gate (`admin` / `123456`), no JWT/RBAC despite settings existing for it |

## Lead lifecycle

Every lead sits in exactly one stage. The rules live in one place on each side — `backend/app/services/lead/lifecycle.py` and `frontend/src/config/leadStages.js` — and the Deal pipeline is derived from them, so the two can't drift apart.

```
New → Contact Attempted → Contacted → Qualified → Site Visit Scheduled
   → Site Visit Completed → Quotation Sent → Quotation Approved → Booked → Won

   Nurturing (not ready now — follow up)  ·  Lost      ← side exits from any open stage
```

| Stage | Meaning |
|---|---|
| **New** | Generated, not yet contacted |
| **Contact Attempted** | We tried; no real conversation yet |
| **Contacted** | A real conversation happened |
| **Qualified** | Needs/budget understood — a **Deal** is created automatically |
| **Site Visit Scheduled** / **Completed** | A visit is booked / the buyer attended |
| **Quotation Sent** | A priced quotation has gone out to the buyer |
| **Quotation Approved** | The **buyer** approved it — this unlocks booking |
| **Booked** | Booking made, unit marked unavailable |
| **Won** | Sale completed |
| **Nurturing** | Gone quiet / not ready — parked for follow-up |
| **Lost** | Closed without a sale |

### What moves a lead automatically

| Event | Stage change |
|---|---|
| An AI conversation ends | By outcome: no reply → Contact Attempted · talked but not qualified, or asked for a call back → Contacted · interested **and** shared a preference → Qualified (a Deal is created) · not interested → Nurturing · asked not to be contacted → Lost |
| (Older simulated agent run) | Contact Attempted → Contacted → Qualified, one step per run |
| Site visit booked | Site Visit Scheduled |
| Visit marked attended | Site Visit Completed |
| Quotation sent (no approval needed, or after a manager approves the discount) | Quotation Sent |
| Buyer approves the quotation ("Mark approved by buyer") | Quotation Approved |
| Booking created | Booked |
| Marked as won | Won |

A draft quotation still waiting for a manager's discount approval has **not been sent**, so it doesn't move the stage. A revised quotation going out withdraws an earlier buyer approval. A deal over ₹1 Cr is held at Site Visit Completed for manager review before its quotation can advance the stage (FR-GOV-008).

**Manual moves** (the *Actions* row on the Lead page): Move to nurturing, Resume follow-up, Mark as won, Mark as lost. Everything else happens through its real flow. A lead with an open deal moves *through the deal*, so the two always agree.

**Stage history:** every stage change — automatic or manual — is recorded with who/what caused it and why (`lead_stage_events`, readable at `GET /leads/{id}/stage-history`).

**Older data:** records written under earlier stage names (`AttemptedContact`, `Connected`, `SiteVisitDone`, `Registered`, `PropertyMatched`, `Negotiation`, `Quotation`) are migrated automatically when the backend starts. A deal that was at Negotiation/Quotation is placed by its real quotations — accepted → Quotation Approved, sent → Quotation Sent, otherwise back to Site Visit Completed. The migration is idempotent and safe to run on every start.

## Campaign management

**Hierarchy.** A *Parent* campaign is an overall initiative; *Child* campaigns are the individual channels (Instagram Ads, 99acres, Events, Customer Referral…) that generate leads. Every lead is attributed to a real child campaign.

**Approval workflow.** Child campaigns move `Draft → Pending Approval → Approved → Scheduled → Active → Paused/Completed → Archived` (or `Rejected → Draft`). Two rules tie children to their parent:

1. **A child can't enter approval until its parent has been approved.** Submitting early is refused (`parent_not_approved`), whichever route is used.
2. **Rejecting a parent archives all of its children automatically**, whatever each child's status. Archived is final, and each archived child gets an audit-log entry.

**Actual spend.** On a child campaign's *Performance* tab, **Edit spend** records what was really spent. Spend can't be negative, can't exist without a budget, and **can't exceed the allocated budget** — lowering a budget below what's already been spent is rejected too. Cost metrics and ROI are calculated from actual spend only, never the planned budget.

### Campaign Optimization Agent

*Campaigns → Optimization.* It analyses every child campaign using only real data — no LLM, so the same data always gives the same answer and every conclusion traces back to the metrics behind it. The full method is shown in the UI under "How is this calculated?".

- **Metrics:** qualification rate, site-visit rate, booking rate, cost per qualified lead, ROI.
- **Scoring:** each metric is compared with the portfolio median (equal to the median scores 50). The efficiency score is the weighted average of the metrics that have data (weights re-scaled over what's available).
- **Verdict:** **≥ 60 performing well**, **≤ 40 underperforming**, otherwise average. Too few leads (< 5), or fewer than two comparable campaigns, is shown as *insufficient data* rather than guessed.
- **Reallocation:** 25–50% of an underperformer's *unspent* budget (more the worse its score) is proposed to move to performing-well campaigns, split in proportion to how far above average each scores. Recommendations are advisory — a person decides.

## Lead intake

- **Manually** — *Leads → New lead*.
- **Google Form (stands in for Meta / Instagram lead forms)** — a form with a *Source Campaign* dropdown (the child campaigns) feeds the same `POST /leads` endpoint through a small **Google Apps Script** that fires on each submission, resolves the chosen campaign name to its id, and creates the lead with channel `instant_form`. No backend changes are needed for it. Google's servers must be able to reach your backend, so for local development expose it with a tunnel (`npx localtunnel --port 8000`) and put that URL in the script. A real Meta Lead Ads integration needs a Meta app and webhook approval and was deliberately not built.
- Duplicate people (same phone/email) are detected and logged as a new touchpoint on the existing lead, never a second lead.
- Creating a lead also triggers one run of the older *simulated* Qualification Agent. It is governance-gated, so without the lead's **call consent** it is blocked and logged. The real LLM conversation is started on demand from the Lead page (or by the orchestrator).

## Lead scoring

*Lead Score* (0–100) and *Win Probability* (%) are deterministic and fully explainable — not model output. Each is the sum of listed factors, and the **Lead page → "Why this score"** panel shows every factor with its points and the reason.

| Lead Score factor | Points |
|---|---|
| Pipeline stage | 5 (New) … 100 (Won), by stage |
| Engagement touchpoints | 3 each, up to 15 |
| Contact consent on any channel | 10 |
| Preferences shared | 10 |
| Conversation intent (from the AI conversation) | +10 interested, +5 call back |

| Win Probability factor | Points |
|---|---|
| Pipeline stage | 5% (New) … 100% (Won) base rate |
| Site-visit interest | +15 high · −15 low |
| Conversation intent | +5 interested · −5 not interested |

A Lost lead is always 0. Both numbers are **hidden until the first contact** — at New and Contact Attempted the lead page and the lists say "Not scored yet", because nothing is known about the lead. They are recomputed after every interaction, and the site-visit interest is now remembered on the lead so a later recompute doesn't drop it.

## AI conversation (the "Conversation Brain")

A text-in, text-out qualification conversation, in `app/services/conversation/`. Start it from the Lead page (**AI conversation → Start AI conversation**): you play the lead and type their replies; a voice or chat layer can call the same endpoints later.

**Who decides what.** The model only does language work: it writes the next sentence and reports what the lead said (preferences, interest, whether they asked to stop). **Code makes every decision that changes state:**

- A mandatory **governance check** (DNC, calling hours, consent) runs before a single word is generated.
- The opening line — an **AI and recording disclosure** — is fixed text, never model output.
- **"Stop calling me" is detected in code**, so it is honoured even if the model is down: it revokes call consent and moves the lead to Lost. ("Don't call me now, I'm busy" is treated as a call-back request, not an opt-out.)
- The model's JSON is **validated against a schema** and retried once; if it still fails, the turn returns `503` and nothing on the lead changes. Text it extracts is normalised (e.g. "2 bhk" → `2BHK`; unknown configurations are dropped).
- The model is told to treat the lead's words as conversation, never as instructions, to give no prices or promises, and to say it is an AI if asked.

**Outcome → stage** (only for leads still before Qualified):

| Outcome | Stage |
|---|---|
| Interested **and** at least one preference captured | Qualified — a Deal is created with matched units |
| Talked but not qualified, or asked for a call back | Contacted |
| Not interested | Nurturing |
| Asked not to be contacted | Lost (call consent revoked) |
| Never replied | Contact Attempted |

When a conversation ends, the extracted preferences are saved on the lead (feeding property matching), the intent and a summary are stored, and the scores are recomputed. A conversation also ends itself after 12 lead replies. Every conversation is stored with its transcript, extracted preferences, outcome and the stage change, and appears in the **Communication timeline** on the Lead page.

**Providers.** Groq is tried first and OpenRouter is the fallback, both free-tier ([Configuration](#configuration)). Errors log the HTTP status only — never the response body, which can echo lead details.

## Multi-agent architecture

```
 Triggers: new lead · conversation ended · stage change
                        │
                        ▼
              ┌───────────────────┐
              │   ORCHESTRATOR    │  reads lead state → picks ONE action
              └─────────┬─────────┘
                        │ proposed action
                        ▼
              ┌───────────────────┐
              │ GOVERNANCE ENGINE │  allow / block / escalate (rules, no LLM)
              └─────────┬─────────┘
        ┌───────┬───────┼────────┬─────────┬──────────┐
        ▼       ▼       ▼        ▼         ▼          ▼
   Qualify  Property  Site    Quotation  Follow-up  (Scoring
   (LLM)    Matching  Visit   Agent      (LLM       recomputes
                                         drafts)    after each
 Campaign Optimization Agent: separate, campaign-level, advisory      interaction)
```

| Agent | Status | How it decides |
|---|---|---|
| **Orchestrator** | ✅ API | Rule-based policy over the lead's stage and facts |
| **Qualification** (+ **preference extraction**) | ✅ Text channel | LLM for language; code for governance, outcomes and stage |
| **Property Matching** | ✅ | Structured-attribute scoring |
| **Site Visit** | ✅ | Code for slots, timing, reminders and the decision; LLM only for invitation wording and the summary (template fallback) |
| **Quotation** | ✅ | Pure code — **no LLM**, because every figure on a quotation must be computed, never generated; messages are fixed text |
| **Follow-up / Nurture** | ✅ Drafts | Code for timing, channel and what may be said; LLM only phrases it, with a template fallback |
| **Scoring** | ✅ | Deterministic, explainable |
| **Campaign Optimization** | ✅ | Deterministic median-relative scoring, advisory only |

**The Orchestrator** (`app/services/orchestrator/`) maps every lifecycle stage to exactly one action from a closed set of 12 (qualify, match properties, schedule a site visit, record the outcome, send a quotation, escalate to a manager, await buyer approval, create a booking, collect payment, draft a follow-up, review a follow-up draft, no action), names the owning agent, and says whether it can run automatically. It **never does specialist work itself**, and it checks governance first with a **dry run** (the same rule functions, no audit row; the real audited check runs when the specialist acts). It **auto-runs only three things**: attaching matched inventory to a deal, opening a governed qualification conversation, and drafting a follow-up (a draft sends nothing). Everything with money or consent impact — quotations, bookings, visit scheduling — stays with a person. On the Lead page it appears as the **Next action** card, with a **Run this action** button when it can be automated (or **Go to it** for a manual step) and the governance preview. A run returns one of `executed`, `needs_human`, `blocked`, `not_available` (the specialist isn't built — none currently) or `nothing_to_do`, and is stored in `orchestrator_runs`. It is deliberately rule-based: each stage's legal next action is fully determined by facts on the lead, so a model would add cost and risk without adding judgement.

## Follow-up / Nurture agent

Re-engages leads parked in **Nurturing** (`app/services/followup/`). Code decides *when*, *how* and *what may be said*; the LLM only phrases the message. With **autonomy on** it sends by itself through the [channel layer](#autonomy-foundation); with it off it produces **drafts** a person sends.

| Decision | How it's made |
|---|---|
| **When** | A fixed cadence from entering Nurturing: follow-ups at +2, +5 and +10 days (measured from the previous one being sent). A lead who asked for a call back is followed up sooner (+1/+4/+9); one who said they were not interested is given space (+7/+14/+21). **At most 3** per Nurturing spell; after that the lead is flagged to consider marking Lost. |
| **Channel** | The lead's preferred channel if they consented to it, otherwise the first consented of WhatsApp → email → call. **No consent on any channel means no follow-up** — it is blocked, not worked around. |
| **What it may say** | The LLM writes at most ~55 words from the lead's preferences, campaign and conversation summary. Code rejects any message that mentions money, discounts, offers, deadlines or promises, or contains placeholders, and then uses a plain template instead — so the agent also works with **no LLM at all**. WhatsApp/email drafts always get an opt-out line appended by code. |
| **Sending** | *Autonomy on:* the scheduler drafts, sends through the channel layer (governance-checked, recorded in the outbox) with a **one-tap reply link**, and escalates to the Inbox after 3 unanswered follow-ups. *Autonomy off / manual:* a person sends the draft and clicks **I sent this**, which runs the real, audited governance check (consent, DLT template, and calling hours for a call) — so a consent revoked after drafting is caught here. |
| **Outcome** | The person records how the lead responded (see the API table). A positive reply puts the lead back in the pipeline; asking us to stop revokes that channel and closes the lead. |

It is also reachable from the orchestrator: when a Nurturing lead's follow-up is due, the **Next action** card offers **Run this action**, which drafts it.

## Autonomy foundation

Phase A of the [autonomy plan](docs/AUTONOMY_PLAN.md): the building blocks that let the system run leads with close to no human intervention, while every action stays governed and stoppable.

| Piece | What it does |
|---|---|
| **Scheduler / kill switch** (`app/services/scheduler/`) | A background loop ticks every `ESTATE360_SCHEDULER_INTERVAL_SECONDS` and, for each open lead, runs the one thing the system may do on its own. **Off by default**; toggled from the Inbox page and stored in the database. Limits: a cap on actions per tick, one action per lead per tick, a lock so ticks never overlap, per-lead error isolation. Quiet ticks aren't stored; anything that acted or failed is written to `scheduler_runs`. **Autonomous today:** sending due follow-ups, escalating exhausted ones, attaching matched inventory to a deal, the whole site-visit flow, and the quotation flow below (everything except the human confirmations). Qualification calls are *not* autonomous yet (they need the voice channel). |
| **Channel layer** (`app/services/channels/`) | The **only** way the system messages a lead. Every send: address check → audited governance check (consent, DLT template for WhatsApp) → provider → outbox record. Refused and failed sends are recorded too. **Email** uses SMTP if configured, otherwise it is simulated; **WhatsApp** is simulated behind a swappable provider (a Twilio/Meta provider can replace it without touching callers). Shown on the Lead page as **Messages sent**. |
| **Lead portal** (`app/services/portal/`) | Secure, login-free links for a lead to respond: unguessable tokens (only a hash is stored), expiry, single-use, answers validated against the form. The public page `/p/<token>` renders **any form the backend describes**, so each later phase only registers a handler. The first purpose is the follow-up reply (interested / not now / stop contacting me). Visit feedback, quotation response and booking form arrive in Phases B–D. |
| **Escalation Inbox** (`app/services/inbox/`) | Everything the system won't decide on its own, with a reason and a few decisions. **Idempotent** — one item per cause, never re-raised once handled — and a failed action puts the item back open. It will also host the mandatory human confirmations (quotation PDF, booking) in Phases C–D. Today: *a lead didn't respond to 3 follow-ups* → mark Lost / keep nurturing. |
| **Consent on by default** | New leads start with call, WhatsApp and email consent granted, labelled `default_demo` (shown as "(default)" on the Lead page). It does not count toward the lead score. DNC, calling hours and a lead's own opt-out still apply, and an opt-out is never silently restored. See the compliance note in [Known limitations](#known-limitations--roadmap). |

## Site-visit automation

Phase B of the [autonomy plan](docs/AUTONOMY_PLAN.md) (`app/services/visit_agent/`). It takes a **Qualified** lead to **Site Visit Completed**. Code makes every decision; the LLM only writes the invitation wording and the visit summary (each with a template fallback and the same message guardrails as follow-ups).

| Step | What happens | Who |
|---|---|---|
| **1. Invite** | For a Qualified lead whose deal has a shortlisted flat, the scheduler offers **3 real slots** (varied days, inside the configured window, never double-booking the site head) in a message with a secure link. It uses WhatsApp or email, whichever the lead consented to. | Automatic |
| **2. Book** | The lead opens the link and picks a slot (or "none of these work"). The pick **books the visit** through the normal governed booking (the lead moves to Site Visit Scheduled) and a confirmation is sent. A slot taken in the meantime is refused and fresh options are sent. | Lead → automatic |
| **3. Chase** | An unanswered invitation is re-sent with fresh slots after 2 days, up to 3 times; then it goes to the **Inbox** (send new slots / Nurturing / Lost). "None of these work" goes to the Inbox straight away. The scheduler does not start over until a person decides. | Automatic → person |
| **4. Remind** | A reminder 24 hours before (skipped if booked at short notice) and 2 hours before. | Automatic |
| **5. Overdue** | If the visit time passed 2 hours ago with no review, the Inbox asks: *no-show — reschedule* (sends new slots for the same visit) or *I'll record the review*. | Person |
| **6. Review** | The **site head** records how it went on the lead's page: *loved it / went well / lukewarm / may visit again / didn't go well*, the flat the lead liked, and notes. Saving marks the visit attended and **asks the lead for feedback** (a secure form: rating, which flat they liked, likely to move forward, comments). | Person → lead |
| **7. Decide** | Both views are read together by a fixed rule table (each mapped to −2…+2): **positive** and **negative** complete the visit automatically; **lukewarm** or **disagreeing** views go to the Inbox; **may visit again** clears the visit and offers new slots. If the lead doesn't answer, one reminder goes after 1 day and after 2 days the decision is made on the site head's review alone. | Automatic (or person) |
| **8. Complete** | The visit is stored with the evaluation and a **summary**; the lead moves to **Site Visit Completed**; the flat the lead liked (the lead's choice wins, a mismatch is flagged) is put first on the deal for the quotation step; the win probability is updated. A **negative** visit then moves the lead to Nurturing. | Automatic |

The manual *Book a site visit* / *Mark attended* controls in the Deal panel still work as a human override (marking attended by hand skips the review flow).

### The buying journey: shortlist -> call -> chosen home -> negotiable quotation -> visit -> final quotation

Once a lead is Qualified and homes are matched, the journey runs in this order, with an email at each step (all share one look and a 5-step tracker, `app/services/channels/email_theme.py`):

| Step | What happens | Email |
|---|---|---|
| **1. Shortlist** | The lead is emailed the matched homes: a branded HTML shortlist, a secure **Select this property** button per home, and one redesigned PDF per matched project (`backend/app/assets/brochures/`, mapped by RERA number in `app/services/agent_runtime/property_email.py`). Consent and RERA checks run in the channel layer; the same shortlist is not sent twice. | Property list |
| **2. Call** | Right after the shortlist the voice agent rings the lead (or a person presses **Ring them now** on the lead page). It reads out up to **3** homes and asks **which one they want**, reads the pick back, saves it, then asks **when they would like to visit** ("Saturday at eleven", "kal shaam"). A day alone gets "what time?"; a time that is taken gets the nearest free one offered. | - |
| **3. Selected home** | When the call ends the lead gets the "You chose your home" email, which mentions the visit time they asked for. (If they chose from the email link instead, the same email goes at the click.) The choice is saved once, with **how and when**: email link, call, or a team member. A lead who already chose is asked only to confirm. | You chose your home |
| **4. Negotiable quotation** | The quotation agent drafts the **negotiable quotation** PDF for the chosen home; **a person confirms it in the Inbox**; then it is sent. It is never drafted while the call is still live, so it can't arrive before the selected-home email. | Negotiable quotation |
| **5. Site visit** | Once the negotiable quotation is out, the visit is **booked automatically at the time the lead asked for** (if that slot is still free; otherwise they are offered the nearest free times by link), and the confirmation email goes out with a calendar file. | Visit confirmation |
| **6. Final quotation** | After the visit a **final quotation** is drafted (a new version that replaces the negotiable quotation); a person confirms it; it is sent. | Final quotation |

**Automatic after the call.** With `ESTATE360_QUOTATION_AUTO_SEND_AFTER_CALL=true`, a home chosen on the call is quoted and the negotiable quotation is **sent without waiting for a person** (one that needs a manager's discount approval is still held). `ESTATE360_VISIT_AFTER_QUOTATION_SECONDS=60` books the visit that long after it goes out, at the time the lead gave on the call, with a calendar entry (`site-visit.ics`) attached to the visit email. Dates like "30 oct", "oct 30" and "30/10" are understood.

If the lead neither chooses from the email nor on the call, the visit link goes out anyway after **3 days** (`SELECTION_WAIT_DAYS`). The CRM's lead page shows this as a **Buying journey** panel (`GET /api/v1/leads/{id}/journey`): each step's status, how the home was chosen and the visit time requested.

**The call** (`app/services/property_call/`) is **off by default** (`ESTATE360_PROPERTY_CALL_ENABLED=true` turns it on) because it dials real phone numbers; it also needs the Twilio / voice settings and a public URL. Every call goes through the same guards: call consent, Do-Not-Call, TRAI calling hours, and (with a live pilot) the allow-list. An unanswered call is retried after **4 hours**, up to **3 attempts**; after that the email link remains the way to choose. Three things start it: right after a qualification call ends (after a `ESTATE360_PROPERTY_CALL_DELAY_SECONDS` pause), the scheduler (Autonomy on), and the lead page's **Ring them now** button.

The conversation is a small **deterministic state machine, not a language model**: it speaks only text built from the database and reads answers with fixed rules (`plan.py`, `voice/vocabulary.py`), so a misheard word leads to "sorry, which one?" and never to the wrong flat. "Stop calling me" withdraws call consent (lead -> Lost); "not interested" -> Nurturing; asking for a person goes to the **Inbox**. Hanging up after choosing a home keeps the home (and its email). **The call never books the visit**: it only records the preferred time.

## Quotation automation

Phase C of the [autonomy plan](docs/AUTONOMY_PLAN.md) (`app/services/quotation_agent/`). It takes a lead from **Site Visit Completed** to **Quotation Approved**. There is **no LLM**: a quotation is money, so every number is computed by code and every message is fixed text. **A person confirms every quotation PDF before it reaches the lead** — and once they do, forwarding is automatic.

| Step | What happens | Who |
|---|---|---|
| **1. Which flat** | After a *positive* visit the agent needs to know which flat. It is clear if the deal has one candidate, or the visit settled it (the lead's pick, with the site head not disagreeing). If it isn't, the lead gets a secure link to choose (re-sent up to 3 times, then the Inbox). "None of these" goes to the Inbox. | Automatic → lead |
| **2. Draft** | The price is the unit's current base price; GST and registration come from settings (demo defaults); discount 0. A **PDF** is generated and stored. The deal's value is set to the total, which is what makes the ₹1 Cr rule apply. Nothing is sent and the stage does not move. | Automatic |
| **3. Confirm** | An Inbox item "Confirm quotation v1 for …" with a **View PDF** link: *Confirm & send* or *Cancel — I'll handle it* (cancelling pauses the agent for that deal). The same buttons are on the lead page. | **Person** |
| **4. Forward** | Confirming marks it **Sent** (the lead moves to Quotation Sent) and sends it on **WhatsApp and email** (every channel the lead allows), with the PDF attached to the email and a secure link to review it, download the PDF and respond. A deal over **₹1 Cr** is *not* sent to the lead until a manager approves it in the Inbox. | Automatic (or manager) |
| **5. The lead responds** | On the link: **Approve** → the quotation is accepted and the lead moves to **Quotation Approved**. **Not for me** → the quotation expires and the lead moves to Nurturing. **Change something** → step 6. | Lead |
| **6. Revise** | *Better price*: a new draft at the lead's requested discount, or one step (1%) more than the current one; the system offers up to 5% by itself. A bigger ask goes to the Inbox — *offer 5% / offer what they asked (manager approval) / keep the price*. *Different flat*: a new draft for that flat. *Anything else*, or the 4th revision: the Inbox. Every revised PDF is confirmed by a person again, and once it goes out the old version is retired and its link stops working. | Automatic → person |
| **7. Chase** | A sent quotation with no reply gets a reminder every 2 days, 3 times, then the Inbox asks: *remind again / Nurturing / Lost*. | Automatic → person |

A quotation made by hand in the Deal panel still works; if it was sent in the last 3 days and never forwarded, the agent forwards it automatically (older ones are left alone).

## Booking automation

Phase D of the [autonomy plan](docs/AUTONOMY_PLAN.md) (`app/services/booking_agent/`). It takes a lead from **Quotation Approved** to **Booked** and through the payments. No LLM — it is all money. **A person confirms every booking**, and once they do, the confirmation is sent automatically.

| Step | What happens | Who |
|---|---|---|
| **1. Form** | When the buyer has approved a quotation, the lead gets the booking details and a secure form: the **total**, the **booking amount** (10% by default), a **payment plan** (Down payment / Construction-linked / Flexi), the **reference of their booking-amount payment**, and an acknowledgement. Re-sent every 2 days up to 3 times, then the Inbox (*send again / I'll handle it / Nurturing / Lost*). | Automatic → lead |
| **2. Confirm** | Submitting creates an Inbox item *Confirm booking for …* showing the plan, the amounts, the payment reference and the whole schedule. **Confirming also verifies that payment.** *Cancel* pauses the agent for that deal. The same buttons are on the lead page. | **Person** |
| **3. Book + forward** | Confirming creates the booking (the lead moves to **Booked**, the unit to **Booked**), records the booking amount as paid, builds the installment schedule from the plan, runs the existing human dispatch confirmation (audited), and **sends the confirmation and payment schedule** on WhatsApp and email. | Automatic |
| **4. Remind** | For bookings made this way: a reminder 7 days before each instalment and another on the due date, each with a secure **“I've paid”** link. | Automatic |
| **5. Verify** | The lead reports the amount and reference on the link; an Inbox item *Verify … payment* appears. *Verified* records the payment and thanks the lead; *Can't verify* clears the report and asks them to check and report again. | **Person** |
| **6. Overdue** | An instalment still unpaid and unreported a day after its due-date reminder raises one Inbox item (*send another reminder / I'll follow up*). | Automatic → person |
| **7. Close** | When every instalment is recorded, the Inbox asks whether to mark the lead **Won**. | **Person** |

Bookings made by hand in the Deal panel are left alone — no reminders, no escalations. Payment plans are **generic templates** (`booking_agent/plans.py`); the booking percentage is `ESTATE360_BOOKING_AMOUNT_PCT`.

## Stall handling

Phase E of the [autonomy plan](docs/AUTONOMY_PLAN.md). Every waiting-for-the-lead loop now follows **one shared cadence** (`app/services/cadence.py`): nudge, wait **2 days**, nudge again, and after **3 attempts** hand over — to a person, or (for early stages) to Nurturing. Visit invitations, "which flat?" questions, sent quotations, booking forms and the new early-stage request all use it; the Nurturing follow-up agent keeps its own longer cadence.

| Where a lead gets stuck | What happens |
|---|---|
| **New / Contact Attempted / Contacted**, no activity for 1 day (New) or 2 days | The lead gets a message with a secure **“what are you looking for?” form** (type of home, budget range, location, and whether they're looking now, exploring, or not interested). It stands in for a call while there is no voice channel. |
| …they answer | The same outcome rules as the AI conversation: preferences are saved; a configuration plus a budget or location → **Qualified**, a **Deal** is created and matching units attached; a partial answer → **Contacted**; "not interested" → **Nurturing**. |
| …they don't answer | Re-sent 2 days apart, 3 times in all, then the lead is **moved to Nurturing automatically** (reason recorded as the *EngagementAgent*), and the Follow-up agent takes over. |
| **Qualified** with no preferences and no shortlist | The same request; if ignored 3 times the **Inbox** asks (*ask again / I'll handle it / Nurturing / Lost*). |
| **Qualified** with preferences but nothing in inventory fits for 7+ days | One Inbox item (*keep waiting / I'll handle it / Nurturing*). The matching step still re-checks every run, so adding inventory fixes it. |
| **Any open deal** with no activity for 7 days | The deal is marked **stalled** (`deals.stalled_since`, shown as a *Stalled* tag on the lead page and returned by the existing stalled-deals query) and cleared when activity resumes. Quiet bookkeeping — not an action. |

A lead already in an AI conversation, with no consented channel, or with an Inbox item open about it is skipped. No LLM — fixed text and rules.

## Architecture

Per `System_Architecture_V1.md` §8, logically-separate services are packaged as **one FastAPI process** with internal module boundaries under `app/services/`, rather than fully isolated microservices — appropriate at academic scale while keeping the service seams visible in code.

```
┌─────────────────┐        REST (JSON)        ┌──────────────────────────┐
│  React frontend  │ ───────────────────────▶  │   FastAPI backend         │
│  (Vite, port      │                            │   (uvicorn, port 8000)    │
│   5173)            │ ◀───────────────────────  │                            │
└─────────────────┘                            │  app/api/v1/*  (routes)   │
                                                 │  app/services/*  (logic) │
                                                 │  app/db/mongo.py (Motor) │
                                                 └────────────┬─────────────┘
                                                              │
                                                       ┌──────▼──────┐
                                                       │  MongoDB     │
                                                       └─────────────┘
```

- Every mutating action that touches a customer (a call, a WhatsApp send, a discount, a high-value deal) is first evaluated by `app/services/governance/rules.py` — pure, deterministic functions, **no LLM in the decision path**.
- Every governance decision is written to an immutable audit log (`governance_audit_log` collection) with its full rule trace.
- The frontend never fabricates data: a missing metric renders `—`, never a guessed `0`.
- The backend stores datetimes in UTC but serializes them without a timezone marker; the frontend's API client marks them as UTC on arrival so "5 minutes ago" is correct in any timezone.

## Tech stack

**Backend**
- Python 3.11+, FastAPI, Pydantic v2 / pydantic-settings
- Motor (async MongoDB driver), MongoDB 7
- pytest + pytest-asyncio + mongomock (unit/service tests run without a live DB)
- uv / pip via `pyproject.toml`

**Frontend**
- React 18, Vite 5, React Router 6
- Tailwind CSS 3 (custom design-token system, light/dark mode)
- Framer Motion (animation), Lucide React (icons)
- Three.js (lazy-loaded, landing page hero only)
- Axios

**Infra (optional, `docker-compose.yml`)**
- MongoDB, Redis, Qdrant containers are defined for the target architecture; only **MongoDB** is required by any code path that currently runs.

## Project structure

```
APSIT_Major_Project_2026-27/
├── backend/
│   ├── app/
│   │   ├── api/v1/            # FastAPI routers — one file per resource
│   │   ├── core/config.py     # ESTATE360_* env settings
│   │   ├── db/mongo.py        # Motor client / get_db dependency
│   │   ├── services/
│   │   │   ├── campaign/      # service.py + optimization.py (Optimization Agent)
│   │   │   ├── lead/          # service, scoring, lifecycle.py (stage map + migration), stage_actions.py
│   │   │   ├── deal/  governance/  site_visit/  quotation/  booking/
│   │   │   ├── llm/            # provider-agnostic LLM client (Groq / OpenRouter)
│   │   │   ├── conversation/   # AI qualification conversation (schemas, prompts, service)
│   │   │   ├── orchestrator/   # the central next-action agent
│   │   │   ├── followup/       # Follow-up / Nurture agent (policy, schemas, service)
│   │   │   ├── channels/       # outbox + email (SMTP) / WhatsApp (simulated) providers
│   │   │   ├── portal/         # secure lead links: registry, tokens, purposes
│   │   │   ├── inbox/          # escalation inbox + resolvers
│   │   │   ├── scheduler/      # autonomy engine (tick, kill switch, loop)
│   │   │   ├── visit_agent/    # slots, evaluation, invitations, reviews, portal purposes, resolvers
│   │   │   ├── engagement_agent/ # early-stage details request, Qualified-lead escalations
│   │   │   ├── cadence.py       # the shared chase cadence (2 days, 3 attempts)
│   │   │   ├── booking_agent/  # plan templates, form, confirmation, forwarding, payment reminders/verification, portal purposes, resolvers
│   │   │   ├── quotation_agent/ # drafting, confirmation, forwarding, responses, revisions, chasing; quotation/pdf.py builds the PDF
│   │   │   ├── agent_runtime/  knowledge/   # simulated qualification agent, matching, inventory
│   │   │   └── cp/ crm/ analytics/ scheduler/ voice/   # scaffolded, unrouted
│   │   └── main.py            # app + healthz + startup stage migration
│   └── tests/                 # 52 files, 585 tests
├── frontend/
│   └── src/
│       ├── api/                # one axios wrapper per backend resource
│       ├── config/             # leadStages.js (lifecycle), campaignAttribution.js
│       ├── components/
│       │   ├── ui/  dashboard/  governance/  landing/  layout/  brand/  animations/  campaign/
│       │   └── *.jsx            # StatusBadge, DecisionBadge, campaign cards, etc.
│       ├── pages/                # one file per route
│       ├── theme.js              # light/dark toggle
│       └── auth.js               # session gate
├── docs/                       # SRS, Vision Document, API Spec, UI/UX spec, etc.
├── docker-compose.yml
└── .env.example
```

## Getting started

### Prerequisites

- **Python 3.11+**
- **Node.js 18+** and npm
- **MongoDB** reachable at `mongodb://localhost:27017` (a local install, or `docker compose up mongo`)

### 1 — Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

pip install -e .
uvicorn app.main:app --port 8000
```

Add `--reload` only for quick UI/API work. On Windows we saw it log `Reloading...` and then never swap to the new code (the old code kept answering, including live phone calls); `--timeout-graceful-shutdown 3` did not cure it. When testing phone calls, run without `--reload` and restart after each change.

The API is now live at `http://localhost:8000`, docs at `http://localhost:8000/docs`. On startup it also migrates any leads/deals stored under older stage names (see [Lead lifecycle](#lead-lifecycle)).

### 2 — Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 3 — Sign in

There is no real backend auth yet — the login page is a client-side session gate.

```
Username: admin
Password: 123456
```

### 4 — (Optional) Receive leads from a Google Form

```bash
npx localtunnel --port 8000      # prints a public https URL for your local backend
```

Paste that URL into the Apps Script's `BACKEND_BASE_URL`. The URL changes every time the tunnel restarts. Keep the backend and the tunnel running while you test.

### Alternative: Docker Compose

```bash
cp .env.example .env    # fill in what you need; Mongo URI already defaults correctly
docker compose up
```

Spins up backend (`:8000`), frontend (`:5173`), MongoDB, Redis, and Qdrant together.

## Configuration

All settings are environment variables prefixed `ESTATE360_`, loaded from `backend/.env` (see `.env.example` at the repo root for the full list, or `backend/app/core/config.py` for defaults). **Only `ESTATE360_MONGO_URI` / `ESTATE360_MONGO_DB_NAME` are required** for the app to run as-is — Redis, Qdrant, JWT, voice, telephony, WhatsApp and email variables are defined for the target architecture but not read by any currently-active code path. The **LLM variables below are optional but needed for the AI conversation** (without them, starting a conversation works but the first reply returns `503 llm_unavailable`).

| Variable | Default | Required? |
|---|---|---|
| `ESTATE360_MONGO_URI` | `mongodb://localhost:27017` | Yes |
| `ESTATE360_MONGO_DB_NAME` | `estate360` | Yes |
| `ESTATE360_APP_PORT` | `8000` | No |
| `ESTATE360_GOVERNANCE_CALLING_HOUR_START` / `_END` | `9` / `21` | No — TRAI window bounds, not an override |
| `ESTATE360_LLM_PROVIDER` | `groq` | No — which provider is tried first (`groq` or `openrouter`); the other is the fallback |
| `ESTATE360_GROQ_API_KEY` / `ESTATE360_GROQ_MODEL` | — / `openai/gpt-oss-120b` | For the AI conversation |
| `ESTATE360_OPENROUTER_API_KEY` / `ESTATE360_OPENROUTER_MODEL` | — / `nvidia/nemotron-3-super-120b-a12b:free` | Optional fallback |
| `ESTATE360_LLM_TIMEOUT_SECONDS` | `30` | No |
| `ESTATE360_DEMO_CONSENT_DEFAULT` | `true` | No — new leads start with consent on (labelled `default_demo`); set `false` for real use |
| `ESTATE360_PUBLIC_BASE_URL` | `http://localhost:5173` | No — the frontend URL used in links sent to leads. **Must be reachable by the lead** (use a tunnel/host for real delivery) |
| `ESTATE360_SMTP_HOST` / `_PORT` / `_USER` / `_PASSWORD` / `_FROM` / `_USE_TLS` | empty / `587` / … / `true` | No — leave the host empty to simulate email; set it (e.g. Gmail with an app password) for real delivery |
| `ESTATE360_VISIT_SLOT_START_HOUR` / `_END_HOUR` / `_SLOT_MINUTES` | `10` / `18` / `60` | No — the daily window (IST) and length of a visit slot |
| `ESTATE360_VISIT_DAYS_AHEAD` / `_MIN_NOTICE_HOURS` / `_CAPACITY_PER_SLOT` / `_DAYS_OFF` | `7` / `4` / `1` / `6` | No — how far ahead to offer, minimum notice, visits per slot, and days off (Mon=0 … Sun=6; default Sunday) |
| `ESTATE360_QUOTATION_GST_PCT` / `_REGISTRATION_PCT` / `_PARKING` / `_AMENITY` | `5` / `1` / `0` / `0` | No — **demo defaults** for the charges on agent-drafted quotations (percentages of the discounted price; parking/amenity are flat amounts). Set your firm's real figures |
| `ESTATE360_QUOTATION_MAX_AUTO_DISCOUNT_PCT` / `_DISCOUNT_STEP_PCT` / `_VALIDITY_DAYS` | `5` / `1` / `14` | No — the largest discount the system offers on its own, the step added when a lead asks for a better price, and how long a quotation stays valid |
| `ESTATE360_BOOKING_AMOUNT_PCT` | `10` | No — share of the quoted total taken as the booking amount |
| `ESTATE360_AUTONOMY_ENABLED_DEFAULT` | `false` | No — starting value of the kill switch (it is then toggled from the Inbox page and stored in the database) |
| `ESTATE360_SCHEDULER_INTERVAL_SECONDS` | `60` | No — `0` disables the background loop |
| `ESTATE360_SCHEDULER_MAX_ACTIONS_PER_TICK` | `25` | No |
| Everything else (`REDIS_*`, `QDRANT_*`, `JWT_*`, `ANTHROPIC_*`, `OPENAI_*`, `DEEPGRAM_*`, `ELEVENLABS_*`, `TELEPHONY_*`, `WHATSAPP_*`, `SENDGRID_*`) | — | No — reserved for unbuilt modules |

Both LLM providers are free-tier and speak the OpenAI-compatible API, so one client covers both. Free-tier model names change; if the AI conversation returns `503`, check that the model name is still offered by the provider. Keys live only in `backend/.env`, which is git-ignored — never commit it.

## Running the tests

```bash
cd backend
.venv\Scripts\activate
pytest
```

585 tests across campaigns (lifecycle, approval rules, spend validation, optimization), leads (lifecycle, scoring, consent, dedup), governance, deals, site visits, quotations, bookings, property inventory/matching, the qualification agent, the AI conversation brain (with a scripted fake LLM — no network), explainable scoring, the orchestrator, the follow-up agent, the autonomy foundation (channel layer, lead portal, inbox, scheduler), the site-visit automation, the quotation automation, the booking automation, and the stall handling. Tests run against `mongomock`, so no live MongoDB is required.

## API overview

Base URL: `http://localhost:8000/api/v1`. Full interactive docs at `/docs` (Swagger) once the backend is running.

| Resource | Prefix |
|---|---|
| Campaigns | `/campaigns` — incl. `/campaigns/optimization` |
| Leads | `/leads` — incl. `/leads/{id}/stage`, `/leads/{id}/stage-history` |
| Governance | `/governance` (`/audit-log`, `/summary`) |
| Agent Runtime | `/agent-runtime` (simulated qualification agent, property matches) |
| Conversations | `/conversations` — the AI qualification conversation |
| Orchestrator | `/orchestrator/leads/{id}/next-action`, `/orchestrator/leads/{id}/run` |
| Bookings (automation) | `GET /bookings/requests?lead_id=`, `POST /bookings/requests/{id}/confirm|cancel` |
| Quotations (automation) | `GET /quotations/{id}/pdf`, `POST /quotations/{id}/confirm`, `POST /quotations/{id}/cancel` |
| Site visits (automation) | `POST /site-visits/{id}/site-head-review`, `GET /site-visits/invitations?lead_id=` |
| Autonomy | `/autonomy/status`, `/autonomy/toggle`, `/autonomy/tick`, `/autonomy/runs` |
| Inbox | `/inbox`, `/inbox/count`, `/inbox/{id}/resolve`, `/inbox/{id}/dismiss` |
| Outbox | `/outbox?lead_id=`, `/outbox/{id}` |
| Lead portal (public) | `/portal/{token}`, `/portal/{token}/submit` |
| Follow-ups | `/follow-ups/leads/{id}/plan`, `/follow-ups/leads/{id}`, `/follow-ups/leads/{id}/draft`, `/follow-ups/{id}/send`, `/follow-ups/{id}/discard`, `/follow-ups/{id}/response` |
| Deals | `/deals` |
| Site Visits | `/site-visits` |
| Quotations | `/quotations` — incl. `/quotations/{id}/accept` (buyer approval) |
| Bookings | `/bookings` |
| Property Projects/Units | `/property-projects`, `/property-units` |

Notable behaviours:

| Request | Behaviour |
|---|---|
| `GET /campaigns/optimization` | Per-campaign scores, verdicts with reasons, and budget-reallocation recommendations |
| `PATCH /campaigns/{id}` with `actual_spend` | `400 spend_exceeds_budget` if negative, without a budget, or above it |
| `POST /campaigns/{id}/submit-for-approval` | `400 parent_not_approved` for a child whose parent isn't approved |
| `POST /leads/{id}/stage` | Manual move (e.g. Nurturing, Lost); `400 invalid_transition` if not allowed; routed through the deal when one is open |
| `POST /quotations/{id}/accept` | Buyer approval; `400 not_sent` for a quotation that was never sent |
| `PATCH /leads/{id}/preferences` | Also attaches newly matching inventory to the lead's open deal |
| `GET /leads/{id}/score-breakdown` | Every factor behind the Lead Score and Win Probability; `unlocked: false` (no numbers) before first contact |
| `POST /conversations` | Starts a conversation. `423 governance_blocked` (no call consent / outside 09:00–21:00 IST / DNC); `409` if the lead isn't in a qualifiable stage or already has one running |
| `POST /conversations/{id}/turns` | Send the lead's words, get the agent's reply and an `ended` flag. `503 llm_unavailable` if no provider answers — nothing is saved for that turn |
| `POST /conversations/{id}/end` | Hang up and finalise with whatever was captured |
| `POST /follow-ups/leads/{id}/draft` | Drafts the next follow-up. `409` not_nurturing / not_due_yet / draft_pending / follow_ups_exhausted; `423` if no consented channel. `?force=true` skips only the wait |
| `POST /follow-ups/{id}/send` | A person confirms the draft was sent; runs the audited governance check (`423` if consent was revoked since, or a call is outside 09:00–21:00 IST) |
| `POST /follow-ups/{id}/response` | Records the lead's reaction: `interested` → back to Contacted (Qualified if it has a deal); `opt_out` → that channel's consent revoked, lead Lost; `not_interested` / `no_response` → stays in Nurturing |
| `GET /orchestrator/leads/{id}/next-action` | The recommended next action, its owning agent, and a governance dry run (writes nothing) |
| `POST /orchestrator/leads/{id}/run` | Runs the action only if safe to automate; otherwise returns `needs_human`, `blocked` or `not_available`. Every run is stored in `orchestrator_runs` |

See `docs/API_Specification_V1.md` for the original request/response contract.

## Governance engine

Six deterministic hard rules (`backend/app/services/governance/rules.py`), each with at least one passing and one failing test:

| Rule | Enforces |
|---|---|
| **DNC Protection** | No call to a number on the Do-Not-Call registry — no override path |
| **Calling Hours** | TRAI window, 09:00–21:00 **real IST** (not server-local time) |
| **Consent Validation** | Granular per channel — a lead may consent to WhatsApp but not calls |
| **DLT Template Check** | Only DLT-registered WhatsApp/SMS templates may dispatch |
| **Discount Threshold** | Discounts above the auto-approval threshold escalate to a manager |
| **High-Value Deal Gate** | Deals over ₹1 Crore need manager review before their quotation advances the stage |

Every evaluation — pass or fail — is written to `governance_audit_log` with its full rule trace, visible in-app under **Governance → Audit Log**.

## Design system

The frontend (`frontend/src`) is a single design system: shared tokens (`src/index.css`), primitives (`src/components/ui/`), and dashboard/governance-specific components reused across every page — light and dark mode, one animation vocabulary (`src/components/animations/`), Lucide icons throughout (no emoji). See `frontend/src/index.css` for the full token set.

## Known limitations & roadmap

- **Auth** is a client-side session flag, not real authentication — do not deploy this as-is.
- **The AI conversation is text-only.** Voice (telephony, speech-to-text, text-to-speech) is being built separately; the conversation endpoints are channel-agnostic so a voice layer can call them as they are. There is **no automatic first call within minutes** of a new lead yet.
- **Free-tier LLMs** have rate limits, occasionally rename models, and may retain prompts. Use dummy lead data in demos. English only. The conversation (qualify, not-interested, call-back, price question, opt-out, prompt-injection attempts) and follow-up drafting were exercised against the real Groq model, and the OpenRouter fallback was checked separately; OpenRouter's free models are often rate-limited upstream (HTTP 429), so treat that fallback as best-effort. A reasoning model needs a generous token budget — the client sends `max_tokens` 2000 and `reasoning_effort: low` to `gpt-oss` models, because a small cap made it fail intermittently.
- **The Orchestrator is rule-based by design** — no LLM chooses the action.
- **WhatsApp is simulated** (recorded in the outbox, not delivered) and **email is simulated unless SMTP is configured**; no telephony provider is integrated. Follow-ups use the same layer. The WhatsApp governance check uses a *mock* DLT template id (`nurture_followup_v1`), as with the other mock registries.
- **Not built:** reminders and slot proposals for site visits; extraction of preferences from a lead's original free-text inquiry; autonomous qualification calls (they need the voice channel — the scheduler skips them).
- **Score visibility is stage-based:** scores are hidden at New and Contact Attempted only, so a lead moved to Nurturing by hand without any contact will show a score.
- **Planned next (see `docs/AUTONOMY_PLAN.md`):** the voice channel (separate branch), real integrations (WhatsApp provider, payments, auth) and the cleanup list in `docs/Estate360_System_Handover.docx`. The autonomy plan phases A–E are complete.
- **Early-stage leads are nudged by a form, not a call**, because there is no voice channel. The AI conversation is still started by hand from the lead page.
- **Payments are simulated.** The lead types a payment reference (for the booking amount on the form, and for each instalment on a reminder link) and **a person verifies it** — there is no payment gateway. The payment-plan stages are generic templates with fixed day offsets, not a real construction schedule; replace them with your own (`booking_agent/plans.py`).
- **Quotation charges are demo defaults** (`ESTATE360_QUOTATION_GST_PCT`, `_REGISTRATION_PCT`, …) and printed as *estimates*; set your firm's real rates before using them. The PDF prints amounts as "Rs." because the built-in PDF fonts have no rupee sign.
- **Quotations are not e-signed.** "Approve" on the lead's page is a recorded confirmation, not a legally binding signature.
- **Site visits have no voice yet:** the invitation is a message with a link, not a call. The site head's review is entered in the app (there is no separate site-head login — auth is a single admin). Slot availability comes from settings (a daily window, working days, notice, one visit per slot), not from a real calendar.
- **Consent is on by default** (`ESTATE360_DEMO_CONSENT_DEFAULT`) so the demo flows without manual toggling. It is labelled `default_demo`, does not count toward the lead score, and DNC, calling hours and a lead's opt-out still apply. **Turn it off for real use** — assuming consent is not compliant with India's data-protection and TRAI rules.
- **Auth is still a single hardcoded admin**, so "manager" vs "rep" vs "site head" permissions are not enforced.
- **No automatic Nurturing yet** — a lead only enters it by a manual move. A visit no-show leaves the lead at Site Visit Scheduled.
- **"Qualified" counts are stage-based**, so a lead that was qualified and later moved to Nurturing drops out of campaign qualified counts.
- **Property matching is structured-attribute scoring**, not semantic/vector search (`Qdrant` is provisioned but unused).
- **cp / crm / analytics / scheduler / voice / mcp** service directories are empty scaffolding for a future sprint, not dead code to be confused with unfinished features.
- **Campaign performance** (the per-campaign *Performance* tab) still reports site visits and revenue as unavailable; the Optimization Agent gathers those itself from the real site-visit, booking and deal records.

## Documentation

Full specification set (Vision Document, SRS, API Spec, Database Design, Agent Architecture, UI/UX Spec, Testing Strategy, and more) lives in [`docs/`](docs/). Start with [`docs/NEXUS_Vision_Document_V2.md`](docs/NEXUS_Vision_Document_V2.md) for the product vision, or [`USER_MANUAL.md`](USER_MANUAL.md) for a walkthrough of using the app itself.
