# Estate360 — Autonomy Plan (living document)

**Goal.** Run each lead from *Qualified* to *Booked* with close to no human intervention. People only handle **escalations** and a few **mandatory confirmations**. Everything the system does still passes through the Governance Engine (DNC, calling hours, consent, DLT, discount threshold, ₹1 Cr gate) and is audited.

> This file is the source of truth for the plan and its progress. Update the status column as phases land.

## The target flow

| Stage | What the system does by itself | Goes to a human when |
|---|---|---|
| **Qualified → Site Visit Scheduled** | Reads the lead's history/preferences, contacts them (text now, voice later), proposes real slots, books the chosen one, sends confirmation + reminders | Lead never responds after the follow-up cap; can't be reached |
| **Visit → Site Visit Completed** | Site head writes a review (went well / didn't / loved it / may revisit). The lead gets a feedback form. The LLM compares both, writes a **visit summary**, sets the outcome, and moves the stage | The two reviews disagree; lead never answers (site head's review is used and a follow-up asks the lead) |
| **Positive visit → Quotation Sent** | Confirms which flat the lead wants (from the visit), builds the quotation **PDF** | **Human confirms the PDF**; then it is auto-sent by email + WhatsApp. Also: discount over threshold, or deal over ₹1 Cr |
| **Response → Quotation Approved** | Lead approves → next stage. Declines/asks changes → a **revised quotation** (again human-confirmed) | Revisions beyond the discount limit |
| **Approved → Booked** | Sends booking form + details; creates the booking from the lead's submission | **Human confirms the booking**; then it is auto-forwarded to the lead. Payment confirmation (simulated; finance verification is an escalation) |
| **Anywhere** | The Follow-up agent chases silent leads at every waiting stage, with a cap | After the cap → escalation |

**Stays human:** campaign creation and approval; quotation PDF confirmation; booking confirmation; escalations.

## Decisions (from the user)
1. **Consent is ON by default** for new leads (demo mode; flagged `default_demo` in the audit). DNC, calling hours and a lead's opt-out still apply — "stop contacting me" revokes everything. Default-demo consent does **not** count as a scoring signal.
2. **Messaging:** email is **real via SMTP** (simulated if SMTP isn't configured); **WhatsApp is a simulated outbox** behind a swappable provider interface (Twilio sandbox can be added later).
3. **Human confirmation** is required for every **quotation PDF** and every **booking** before it is forwarded to the lead; once confirmed, forwarding is automatic.
4. **Payments** are simulated (booking form records details; payment-received is a simulated confirmation; finance verification is an escalation).
5. The **voice agent** is built by someone else on another branch; everything goes through a channel layer so it can plug in.

## What gets built

| # | Component | Phase |
|---|---|---|
| 1 | **Scheduler / autonomy engine** — ticks, runs the orchestrator, kill switch, audit | A |
| 2 | **Escalation inbox** ("Needs your attention") — also hosts the human confirmations | A |
| 3 | **Lead portal** — secure, token links for the lead to respond without logging in | A |
| 4 | **Channel layer** — outbox, email (SMTP), simulated WhatsApp, governance-checked sends | A |
| 5 | **Site-visit slot model** — real slots for the agent to offer | B |
| 6 | **Quotation PDF generation** | C |
| — | Consent default-on | A |

## Phases

| Phase | Scope | Status |
|---|---|---|
| **A. Foundation** | Consent default; channel layer + outbox; lead portal (token links, schema-driven public page, first purpose = follow-up response); escalation inbox; scheduler with kill switch; follow-up agent auto-sends through the channel layer and escalates when exhausted | ✅ **Done** (475 backend tests, frontend builds). Not yet exercised in a browser or with real SMTP |
| **B. Site visit automation** | Slot model; scheduling (message + secure link); reminders; site head review; lead feedback form; matching of the two reviews; visit summary; move to Site Visit Completed | ✅ **Done** (524 backend tests, frontend builds). Invitation is a message + link, not a call (voice is a separate branch). Not yet exercised in a browser |
| **C. Quotation automation** | Unit confirmation; PDF; **human confirmation**; auto-send (WhatsApp + email with PDF); response via portal; revised quotations; chasing; ₹1 Cr manager gate | ✅ **Done** (558 backend tests, frontend builds). No LLM by design. Charges are demo defaults. Not yet exercised in a browser or with real SMTP |
| **D. Booking automation** | Booking form + details; **human confirmation**; auto-forward; simulated payments (reminders, reported-payment verification, overdue, completion) | ✅ **Done** (573 backend tests, frontend builds). No LLM by design. Payment plans are generic templates. Not yet exercised in a browser |
| **E. Follow-up at every stage** | Details request for quiet early-stage leads + automatic Nurturing; Qualified-lead escalations; stalled-deal tracking; one shared chase cadence (`services/cadence.py`) | ✅ **Done** (585 backend tests, frontend builds). All plan phases A–E are complete. Not yet exercised in a browser |
| **Voice** | Other developer's branch; plugs into the channel/conversation layer | external |

## Design rules that must keep holding
- The LLM only does language work (wording, summarising, classifying). **Code decides** consent, money, thresholds and stage changes. LLM output is schema-validated with a rule-based fallback.
- Every outbound message goes through the channel layer → governance check → outbox record. Nothing is sent around it.
- Every autonomous action is rate-limited, audited (`orchestrator_runs`, `scheduler_runs`, governance log) and can be stopped with the kill switch.
- Escalations are idempotent (one open item per `dedupe_key`).
- Portal tokens are unguessable, expiring, and (where it matters) single-use; the public page exposes only the lead's first name and the form.
