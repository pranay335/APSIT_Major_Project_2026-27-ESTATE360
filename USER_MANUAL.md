# Estate360 — User Manual

A practical guide to operating Estate360: how the pipeline fits together, and step-by-step instructions for every screen. Written for whoever is actually running leads through the system day to day — a sales admin, a manager, or a demo presenter.

> Looking for setup/installation instructions instead? See [`README.md`](README.md).

---

## Table of contents

1. [The big picture](#1-the-big-picture)
2. [Signing in](#2-signing-in)
3. [Tour of the app shell](#3-tour-of-the-app-shell)
4. [Overview dashboard](#4-overview-dashboard)
5. [Campaigns](#5-campaigns)
6. [Leads](#6-leads)
7. [The full lead-to-booking user flow](#7-the-full-lead-to-booking-user-flow)
8. [Property Inventory](#8-property-inventory)
9. [Site Visits](#9-site-visits)
10. [Quotations](#10-quotations)
11. [Governance Center](#11-governance-center)
12. [Keyboard shortcuts](#12-keyboard-shortcuts)
    - [Inbox & autonomy](#inbox--autonomy)
13. [Glossary](#13-glossary)
14. [Troubleshooting](#14-troubleshooting)
15. [Demo walkthrough (end to end)](#15-demo-walkthrough-end-to-end)

---

## 1. The big picture

Estate360 models one pipeline, top to bottom:

```
Campaign → Lead → Qualification → Deal → Site Visit → Quotation → Booking
```

Qualification is done by an **AI conversation**: a short chat in which the AI assistant ("Aarav") asks the lead what they want, and the system records the answers, scores the lead and moves its stage. The AI only handles the conversation — the checks and every stage change are decided by fixed rules.

- A **Campaign** brings in **Leads** (typed in by hand, or captured from the Google Form).
- A Lead is **qualified** (budget, preferences captured) — once qualified, a **Deal** is created for it automatically.
- Every lead sits in one **stage** of a fixed lifecycle, and the stage moves on its own as real things happen: a call, a booked visit, a quotation sent, the buyer's approval, a booking.
- At every step where the system would contact or act on a customer — a call, a discount, a high-value deal — the **Governance Engine** checks it first and logs the decision, whether it passes or not.

Nothing in this manual is hypothetical — every screen described here is live in the current build. Where something is *planned but not built yet*, it says so.

---

## 2. Signing in

1. Open the app (default: `http://localhost:5173`).
2. On the landing page, click **Login** (top right) or **Explore Estate360**.
3. Enter the admin credentials:
   - **Username:** `admin`
   - **Password:** `123456`
4. Click **Sign In**.

You'll land on the **Overview** dashboard. There's a single admin session for the whole app — no per-user roles yet.

To sign out: click your avatar (top right) → **Log out**.

---

## 3. Tour of the app shell

Once signed in, every page shares the same shell:

| Element | What it does |
|---|---|
| **Top navigation** | Overview · Campaigns · Leads · Inventory · Site Visits · Quotations · Governance |
| **Search bar / `Ctrl`+`K`** | Opens the command palette — jump to any page, or run a quick action (new lead, new campaign, open audit log, toggle theme, log out) |
| **Theme toggle** (moon/sun icon) | Switches light ↔ dark mode; your choice is remembered |
| **Avatar menu** | Command palette shortcut, log out |
| **Mobile** | The nav collapses into a hamburger menu on narrow screens |

---

## 4. Overview dashboard

**Route:** `/overview` — your default landing page after login.

A real-time snapshot, computed live from your data (not mock numbers):

- **Date range selector** (Today / 7D / 30D / 90D / All) — filters every metric below by when leads/visits/bookings were created.
- **KPI cards** — Total Leads, Qualified Leads, Site Visits, Bookings, each with a trend sparkline and % change vs. the previous period (shows "—" if there's no prior period to compare against — never a made-up number).
- **Lead Funnel** — stage counts with conversion % between each step.
- **Stage Dropout Analysis** — which step is losing the most leads, flagged with an amber "Highest drop-off" badge.
- **Churn Risk** — open leads ranked by days since last activity, colour-coded Low/Medium/High.
- **Governance Engine panel** — live status (Online/Offline), allowed-action %, blocked/pending/escalated counts. Click through to the full Governance Center.
- **Campaign Performance** — top campaigns this period by leads generated.
- **Recent Governance Decisions** — a rolling feed of the latest audit-log entries.
- **Export** button — downloads the current view as a CSV.

Times throughout the app ("5 minutes ago", dates and clock times) are shown in your own local time.

---

## 5. Campaigns

**Route:** `/campaigns`

Campaigns have a two-level hierarchy: a **Parent Campaign** (an overall initiative, e.g. "Digital Media Q1") groups several **Child Campaigns** (a specific channel, e.g. "Instagram Ads" or "Facebook Ads"). Leads are always attributed to a *child* campaign.

The page has two views, switched at the top: **Campaigns** (the list) and **Optimization** (the agent — see [5.5](#55-the-optimization-agent)).

### 5.1 Creating a campaign

1. Click **Create campaign** (top right of the list, or from a Parent's detail page → **Child campaign**).
2. **Choose the type** — Parent or Child. (Skipped automatically if you arrived via "Create child campaign" from a specific parent.)
3. **Basic information** — name, optional description, optional linked project.
4. **Channel** — pick a **Source Type** first (Digital / Portal / Offline / Referral), then a specific **Channel**:

   | Source Type | Channels available |
   |---|---|
   | Digital | Instagram Ads, Facebook Ads, Google Search Ads |
   | Portal | 99acres, MagicBricks, Housing.com |
   | Offline | Hoardings, Events, Walk-ins |
   | Referral | Customer Referral, Channel Partner |

   Each channel reveals its own **Attribution & Tracking** fields further down the form (e.g. Digital channels ask for UTM source/medium/campaign; Offline asks for location/hoarding code/event details). Switching channels clears out fields that no longer apply — nothing carries over incorrectly.
5. **Duration** — start date (required), end date (optional).
6. **Budget & Targets** — budget, expected leads/qualified leads/site visits/bookings/revenue (all optional; only set what you actually know). Set a **budget** if you want to record spend later.
7. Click **Create campaign**.

A Parent Campaign has no channel of its own — pick that on each Child instead.

### 5.2 Campaign approval workflow

A campaign starts as `Draft` and moves through a governed status lifecycle:

```
Draft → Pending Approval → Approved → Scheduled → Active → Paused/Completed → Archived
                        ↘ Rejected → (back to Draft)
```

On a campaign's detail page:
- **Submit for approval** (while Draft).
- **Approve** / **Reject** (while Pending Approval) — rejecting asks for a reason.
- Once Approved, use the **⋯ menu** to Schedule → Activate → Pause/Complete → Archive as the campaign's real-world lifecycle progresses.

**Two rules connect a child to its parent:**

1. **A child can't be submitted for approval until its parent campaign is approved.** On the child's page the *Submit for approval* button is disabled, with a note linking to the parent. Get the parent submitted and approved first. (You *can* create and edit children while the parent is still a draft.)
2. **Rejecting a parent archives all of its children automatically**, whatever status each was in. Archived campaigns can't be reopened. The parent's reject form warns you before you confirm.

> Editing a critical field (budget, dates, targets, channel…) on an already-approved campaign sends it back to Draft for re-approval. Recording **actual spend** does not.

### 5.3 Campaign detail page

Every campaign (parent or child) has a tabbed detail view:

| Tab | Shows |
|---|---|
| **Overview** | Targets vs. actuals, KPI summary, funnel, data-quality alerts, recent leads/activity |
| **Performance** | A **Budget & actual spend** card (child campaigns), the full KPI grid (budget, spend, cost-per-lead/qualified-lead/site-visit/booking, ROI), budget distribution across children (Parent only) |
| **Child Campaigns** *(Parent only)* | Full sortable/filterable table of every child, with per-row performance |
| **Leads** | Every lead attributed to this campaign |
| **Attribution** | First-touch vs. latest-touch distribution, cross-channel journeys for leads who touched more than one campaign |
| **Timeline** | Full lifecycle event history |
| **Governance** | Approval status, approval history, and the approve/reject/resubmit actions |

### 5.4 Recording actual spend

On a **child campaign → Performance tab**, the **Budget & actual spend** card shows what's been spent against the budget, with a progress bar.

1. Click **Edit spend**.
2. Enter the amount in ₹ and click **Save**.

The rules (enforced by the system, not just the form):
- Spend can't be **negative**.
- Spend can't be **greater than the allocated budget** — the field shows the maximum.
- Spend can't be recorded for a campaign with **no budget**; the button is disabled until a budget is allocated.
- You can't **lower a budget below what has already been spent**.

Cost per lead, cost per qualified lead and ROI are calculated from this figure — until it's recorded they show "—". Parent campaigns don't have an editor, since their spend is the sum of their children's.

### 5.5 The Optimization Agent

**Campaigns → Optimization** tells you which campaigns are working, why, and where money should move. It's rule-based (no AI guesswork): the same data always gives the same answer, and every verdict shows the numbers behind it.

- **Summary tiles** — how many campaigns are *Performing well*, *Average*, *Underperforming*, or have *Insufficient data*.
- **Budget reallocation recommendations** — for each underperformer, a sentence such as *"Campaign A is underperforming … ₹X of its ₹Y unspent budget could be reallocated to Campaign B (₹Z), which converts leads to qualified leads and bookings at better rates."*  These are advice only — you decide whether to act.
- **Campaign performance table** — click a row to see **why** it scored as it did, with each metric compared against the portfolio median.
- **How is this calculated?** — the full method, shown in the app.

How it judges: five metrics (qualification rate, site-visit rate, booking rate, cost per qualified lead, ROI) are each compared with the portfolio median and combined into a 0–100 efficiency score. **60 or more is performing well; 40 or less is underperforming.** A campaign with fewer than 5 leads, or a portfolio with fewer than two comparable campaigns, is marked *insufficient data* rather than guessed. Cost metrics use **actual spend** only — so record spend ([5.4](#54-recording-actual-spend)) to get the full picture. Click **Re-run analysis** after entering new figures.

---

## 6. Leads

**Route:** `/leads`

### 6.1 Adding a lead

**By hand:**

1. Click **New lead** (from the Leads list, or the command palette).
2. Fill in **Name**, **Phone**, optional **Email**.
3. Select the **Campaign** this inquiry came from (required — every lead must be attributed to a real child campaign).
4. Optionally add the raw **Inquiry message**.
5. Submit. Estate360 automatically checks for a duplicate (same phone/email) — if found, it logs this as a new touchpoint on the *existing* lead instead of creating a second one, and tells you so.

**From the Google Form:** see [6.4](#64-capturing-leads-from-the-google-form).

A brand-new lead also triggers one automatic run of the older *simulated* Qualification Agent. It is checked by the Governance Engine like any call, so unless the lead's **call consent** is on file it will be **blocked and logged** — that's the safety check working, not an error. The real AI conversation is started by you from the Lead page ([Step 1](#step-1--qualify-the-lead)).

### 6.2 The Leads list

- **Search** by name, phone, or email.
- **Filter** by stage or by campaign (the campaign filter can also arrive pre-set — e.g. clicking "View all leads" from a campaign's page).
- **Sort** by Lead Score (click the column header).
- Each row shows: avatar, contact (with per-channel consent icons), campaign, stage badge, score meter, last activity, churn risk pill, touchpoint count.
- **"Not scored yet"** appears instead of a score for leads that haven't been contacted (stage New or Contact Attempted) — there is nothing to score yet. Those leads sort to the bottom when sorting by score, and are left blank in the CSV.
- **Export** the current filtered view as CSV.
- Click any row to open the full **Lead Detail** page.

### 6.3 Lead stages

A lead moves through a fixed lifecycle:

```
New → Contact Attempted → Contacted → Qualified → Site Visit Scheduled
   → Site Visit Completed → Quotation Sent → Quotation Approved → Booked → Won

   Nurturing  ·  Lost        ← side exits, available from any open stage
```

| Stage | Meaning | How a lead gets there |
|---|---|---|
| **New** | Generated, not contacted yet | On creation |
| **Contact Attempted** | We tried; no real conversation | An AI conversation where the lead never replied |
| **Contacted** | A real conversation happened | An AI conversation that didn't qualify the lead, or ended in a "call me back" |
| **Qualified** | Needs understood — a **Deal** now exists | An AI conversation where the lead was interested **and** shared at least one preference |
| **Site Visit Scheduled** | A visit is booked | *Book site visit* |
| **Site Visit Completed** | The buyer attended | *Mark attended* |
| **Quotation Sent** | A quotation has gone to the buyer | Creating a quotation (no discount approval needed), or a manager approving the discount |
| **Quotation Approved** | The **buyer** approved it | *Mark approved by buyer* |
| **Booked** | Booking made | *Create booking* |
| **Won** | Sale completed | *Mark as won* |
| **Nurturing** | Not ready now — follow up later | *Move to nurturing* (manual), or an AI conversation where the lead said they're not interested |
| **Lost** | Closed without a sale | *Mark as lost* (manual, asks to confirm), or a lead who asked not to be contacted |

The stage moves **by itself** when the real event happens — you don't set it by hand except for Nurturing, Lost, and Won. Every change is kept in a stage history with what caused it.

### 6.4 Capturing leads from the Google Form

A Google Form stands in for an Instagram/Facebook lead form. Anyone who fills it in becomes a lead automatically.

**What the form asks:** Full Name, Phone Number, Email, **Source Campaign** (a dropdown listing your child campaigns), and an optional Message. When it's submitted, a small script resolves the chosen campaign, creates the lead against it, and tags the touchpoint with the channel **Instant form** (shown with a sparkle icon in the lead's contact history).

**Keeping it working:**
- The backend must be running **and** reachable from the internet. Locally that means a tunnel (`npx localtunnel --port 8000`), and the tunnel's URL changes each time it restarts — update it in the script.
- The dropdown options must match your child campaign **names** (spelling-insensitive, but the words must match). Add new campaigns to the form's dropdown by hand.
- To see whether a submission worked, open the script's **Executions** page.

---

## 7. The full lead-to-booking user flow

This is the core workflow. Walk a single lead through it end to end on its **Lead Detail** page (`/leads/:id`). The page reads top to bottom as: header with the **stage stepper, Lead Score and Win Probability** → an **Actions** row → **Why this score** → **Preferences** → **Matched properties** → **AI conversation & communication timeline** → **Next action** → **Follow-ups** → the **Deal** panel → the older simulated **Qualification Agent** → **Contact history**, with **Consent**, **Attribution** and **Governance events** on the right.

### Step 1 — Qualify the lead

- **Consent** (right sidebar) — new leads start with Calls / WhatsApp / Email **already on** (shown as *Granted (default)* — the demo setting, not something the lead said). Switch a channel off if the lead asks, and on again only with their agreement. Outreach is checked against these before anything is sent.
- **Preferences** and **Matched properties** — enter Budget min/max, Configuration (1BHK/2BHK/3BHK/Villa/Studio) and Preferred location, then **Save preferences**. Matching units from real inventory appear below immediately, each with a fit-score ring and the reasons it matched. If the lead already has a deal, the matching units are also attached to it as its **units of interest** (needed to raise a quotation).
- **AI conversation** — for a lead that's New / Contact Attempted / Contacted / Nurturing, click **Start AI conversation**.
  1. The Governance check runs first (DNC, calling hours 09:00–21:00 IST, call consent). If it refuses, you see exactly which rule failed — switch call consent on, or try within calling hours.
  2. The agent opens with a fixed line saying it is an AI assistant and the conversation may be recorded, then asks one question at a time: configuration, budget, location, timeline.
  3. **You type the lead's replies** in the box and press **Send** (this stands in for a real call until the voice channel exists). The preferences it has understood appear live under the chat.
  4. It ends when the agent has what it needs, the lead says they're not interested or want a call back, or after 12 replies — or click **End** to hang up yourself.
  5. The lead's **stage, preferences, score, deal and matches update automatically** from how it went (see [6.3](#63-lead-stages)).
  - If the lead says something like *"please stop calling me"*, the system honours it immediately: call consent is switched off and the lead is marked **Lost**.
  - If the AI model can't be reached, you'll see an error and your typed message is kept so you can resend it; nothing is saved for that turn.
- **Communication timeline** (under the chat) — every past conversation with its outcome, the stage change, a short summary, what was captured, and the full transcript (click to expand).
- **Qualification Agent (mock)** — the older simulated button is still there: each run just moves the lead one step (New → Contact Attempted → Contacted → Qualified). It does not hold a conversation.
- On reaching **Qualified**, a **Deal** is created automatically.

**Next action.** Below the conversation, this card tells you what should happen next for this lead and why, chosen by the orchestrator from the lead's stage and facts. It names the owner (a specialist agent or the sales team) and previews the Governance check for anything that contacts the lead (DNC, calling hours, consent) — a failed rule is shown in red and the action won't run. If the action is safe to automate — starting the AI conversation, or attaching matched properties to the deal — click **Run this action**; otherwise **Go to it** jumps to the right panel and a person does the step (quotations, bookings and site visits are never automated). For a Nurturing lead whose follow-up is due, **Run this action** drafts the follow-up — see the next section. If a follow-up isn't due yet, the card says when it will be.

**Why this score.** At the top of the page, this panel lists every point in the **Lead Score** and **Win Probability** with its reason (pipeline stage, touchpoints, consent, preferences shared, conversation intent, site-visit interest). The factors add up exactly to the numbers in the header. Before the lead has been contacted, the page shows *"Not scored yet"* instead.

### Step 2 — Book a site visit

**Automatic (recommended).** With **Autonomy on**, when a Qualified lead has a shortlisted flat the system sends them a message with 3 time options. They pick one from the link and the visit is booked for them — you do nothing. See [Site visits, end to end](#site-visits-end-to-end).

**By hand (override).** With the deal at **Qualified**, the **Deal** panel offers *Book a site visit*. Pick a date/time and click **Book site visit** → the lead moves to **Site Visit Scheduled**. After the visit, click **Mark attended** → **Site Visit Completed**. (The [Site Visits](#9-site-visits) page lists every visit across every lead and can mark attendance too.)

### Step 3 — Send a quotation

**Automatic (recommended).** After a *positive* site visit the system prepares the quotation for you — see [Quotations, end to end](#quotations-end-to-end). **By hand:** at **Site Visit Completed**, the Deal panel's **Quotations** section lets you raise a quotation: enter a **Base price** and optional **Discount %**, then **Create quotation**. (The deal needs a unit of interest — set preferences so matching can attach one.)

- **No discount, or within the auto-approval threshold:** it is sent immediately → **Quotation Sent**.
- **Discount above the threshold:** it is created as a **Draft awaiting a manager**. It has *not* been sent, so the stage does **not** move yet. Click **Approve discount** (the manager sign-off) and it is sent → **Quotation Sent**.
- A **deal over ₹1 Cr** is held for manager review under the high-value rule: the quotation goes out, but the stage waits at Site Visit Completed.
- Issuing a **revised quotation** creates a new version and takes the deal back to Quotation Sent.

### Step 4 — The buyer approves

When the buyer agrees to the quotation, click **Mark approved by buyer** on the sent quotation → **Quotation Approved**. (It's also available on the [Quotations](#10-quotations) page.) Only a quotation that has actually been sent can be approved.

### Step 5 — Booking

**Automatic (recommended).** Once the buyer approves the quotation the system sends them a booking form — see [Bookings, end to end](#bookings-end-to-end). **By hand:**

The **Booking** section appears once the deal is at **Quotation Approved**. Choose a **Payment plan type** (Down Payment / CLP / Flexi), enter the amount paid and optionally the first balance installment, then **Create booking** → **Booked**; the unit is marked unavailable.

- **Confirm dispatch** — the mandatory human sign-off (FR-PAY-007) before the booking is treated as finalized.
- **Record payment** against each installment as it's paid.

### Step 6 — Won

Once the sale is complete, use **Mark as won** in the *Actions* row → **Won**, which closes the lead.

### Side exits, any time

The **Actions** row (under the stage stepper) offers:
- **Move to nurturing** — park a lead that isn't ready; **Resume follow-up** brings it back (to Contacted, or to Qualified if it has a deal).
- **Mark as lost** — closes the lead and its deal (asks you to confirm; this can't be undone).

A lead that is Won or Lost has no further actions.

### When a lead goes quiet early on

With **Autonomy on**, a lead that sits at **New**, **Contact Attempted** or **Contacted** with no activity (1 day for New, 2 otherwise) is sent a message with a short private form: *where are you in your search, what type of home, budget range, preferred location*. You don't need to do anything.

- **They fill it in** → their preferences appear on the lead page and the stage moves on its own: enough detail makes them **Qualified** (with a Deal and matching homes); less makes them **Contacted**; *not interested* makes them **Nurturing**.
- **They don't** → the request is re-sent twice more, two days apart; if there is still no answer the lead is **moved to Nurturing automatically** and the follow-up process below takes over. The stage history says *EngagementAgent*.
- A **Qualified** lead with no preferences gets the same request; if ignored, the **Inbox** asks you what to do. A Qualified lead whose preferences match nothing in inventory for a week also appears in the Inbox.
- A deal with no activity for a week shows a **Stalled** tag next to the stage on the lead page; it clears itself when something happens.

### Following up a Nurturing lead

A lead in **Nurturing** is parked, not forgotten. The **Follow-ups** panel on its page re-engages it:

1. **Timing.** The panel shows how many of the 3 follow-ups have been sent, which channel the next one will use, and when it's due (first after 2 days, then 5, then 10; sooner if the lead asked for a call back, later if they said they weren't interested).
2. **Channel.** It uses the lead's preferred channel if they've consented to it, otherwise the first consented of WhatsApp → email → call. **With no consent on any channel it won't follow up at all** — switch a channel on in the Consent card first, and only if the lead agreed to it.
3. **Draft.** When due, click **Draft follow-up** (or **Draft now (early)** to go before the due date). The AI writes a short, friendly message from what it knows about the lead; it never quotes prices or promises anything, and if it tries to, a plain template is used instead. WhatsApp and email drafts end with an opt-out line.
4. **Sending.** With **autonomy on** (see [Inbox & autonomy](#inbox--autonomy)) the system does this step itself: when a follow-up is due it drafts, sends it through WhatsApp/email, and adds a one-tap reply link — you only see it in **Messages sent**. With autonomy off, send it yourself: copy the message, send it through your own WhatsApp/email/phone, then click **I sent this**. The Governance check runs at that moment — if it refuses (for example the lead withdrew consent in the meantime, or a call is outside 09:00–21:00 IST), you'll see why and the draft stays unsent. **Discard** throws a draft away.
5. **Record the response.** Choose what happened: **Replied — interested** puts the lead back in the pipeline (Contacted, or Qualified if it already has a deal); **No response** and **Not interested** keep it in Nurturing and count toward the 3; **Asked us to stop** switches off that channel and closes the lead (Lost).
6. After 3 follow-ups without success, the panel suggests marking the lead Lost.

Every follow-up — draft, sent or discarded — stays in the panel's **History**. When the lead taps the reply link (interested / not now / stop contacting me) the response is recorded automatically and the lead moves accordingly.

---

## 8. Property Inventory

**Route:** `/properties`

### 8.1 Adding a project

Click **+ Project**, fill in **Name**, **Location**, **RERA Registration Number**, and optional **Possession Date**.

### 8.2 Adding a unit

Click **+ Unit** (enabled once at least one project exists). Fill in Project, Unit Number, Configuration, Carpet Area, Base Price, and optionally Floor/Tower/Facing.

### 8.3 Browsing inventory

The page drills down: **Projects → Towers → Floors → Units**. Click a project card, then a tower, then a floor, to reach individual unit tiles colour-coded by availability (Available / Reserved / Booked / On hold).

### 8.4 Managing a unit

Click any unit tile to open its detail panel:
- **Change availability** with one click (Available / Booked / Reserved / On hold).
- **Update the base price** — every change is preserved in a visible **Price History** timeline.
- View carpet area, tower, floor, facing, amenities.

Units marked *Available* are exactly what the Property Matching engine scores leads' preferences against (see [Step 1](#step-1--qualify-the-lead)).

---

## 9. Site Visits

**Route:** `/site-visits`

A calendar + list hybrid, showing every scheduled visit across every lead (visits themselves are booked from a lead's Deal, not from here).

- **Calendar** (left) — days with visits are marked; click a day to filter the list to just that date.
- **Filter chips** — All / Pending / Attended / No-show.
- **Visit cards** — lead name, scheduled time, unit, assigned agent, and (once logged) feedback sentiment. **Mark attended / No-show** directly from the card for any visit still pending.

A **no-show** doesn't change the lead's stage — it stays at Site Visit Scheduled until you reschedule or move it (for example to Nurturing).

### Site visits, end to end

On the lead's page, the **Site visit** panel follows the whole flow:

1. **Invitation.** The panel shows the time options the lead was sent and whether they've chosen. If they ignore it, the system re-sends (up to 3 times) and then asks you in the **Inbox**. If they say none of the times work, the Inbox asks what to do — *send new slots*, *move to Nurturing* or *mark Lost*.
2. **Booked.** The lead's choice appears as the visit time. They get a confirmation, and reminders 24 hours and 2 hours before.
3. **After the visit — the site head's review.** This is the one step a person does. In the panel's **Site head's review** box pick how it went (*Lead loved it / Went well / Lukewarm / May visit again / Didn't go well*), pick the flat they liked most, add notes, and **Save review**. This automatically sends the lead a short feedback form (a star rating, which flat they liked, whether they'd move forward, and comments).
4. **The decision.** The system reads your review and the lead's feedback together:
   - **Both positive** → the visit is completed with a written summary and the lead moves to **Site Visit Completed**. The flat the lead liked becomes the deal's first unit.
   - **Both negative** → the visit is completed and the lead moves to **Nurturing** (follow-ups take over).
   - **Lukewarm, or you and the lead disagree** → it goes to your **Inbox** to decide: go ahead / Nurturing / offer a second visit. The panel shows *Needs a decision*.
   - **May visit again** → the visit is cleared and new time options go to the lead.
   - **The lead doesn't give feedback** → after 1 day a reminder is sent; after 2 days the decision is made on your review alone.
5. **Summary.** Once decided, the panel shows the visit summary, the outcome, and both reviews side by side. If you and the lead picked different flats, the lead's choice is used and the panel says so.

If the visit time passes and nobody records a review, the Inbox asks whether the lead didn't show up (**No-show — reschedule** sends new times for the same visit) or whether you'll record the review.

---

## 10. Quotations

**Route:** `/quotations`

The operational list of every quotation across every lead (quotations are created from a lead's Deal — see [Step 3](#step-3--send-a-quotation)).

- **Filter** by status — Draft / Sent / Accepted / Expired. (*Accepted* means the buyer approved it.)
- Each card shows version, total amount, discount, and approval state. Quotations drafted by the system show a **PDF** link and an **Awaiting confirmation** badge until you confirm them.

### Quotations, end to end

With **Autonomy on**, a quotation goes through these steps. You do only the two marked **You**.

1. **Prepare.** After a positive visit the system picks the flat the lead liked. If it can't tell (several flats, or you and the lead picked different ones) it asks the lead to choose with a private link.
2. **Draft with a PDF.** The price comes from the unit; GST and registration are estimates from settings. Nothing is sent yet.
3. **You — confirm the PDF.** An item appears in your **Inbox** (and on the lead page under *Quotations*) titled *Confirm quotation v1 for …*. Click **View PDF**, check it, then **Confirm & send** — or **Cancel — I'll handle it** to take the deal over yourself.
4. **Sent automatically.** The quotation is marked sent, the lead moves to **Quotation Sent**, and it is forwarded on WhatsApp and email (the email carries the PDF). The message has a private link where the lead can see the price breakdown, download the PDF and respond.
   - A deal **over ₹1 Cr** is held: it is *not* sent until a manager chooses **Approve & send** in the Inbox.
5. **The lead decides.** *Approve* → **Quotation Approved**. *Not for me* → Nurturing. *Change something* → a new version is drafted for you to confirm again.
   - **A better price:** drafted at what they asked for, or 1% more than before — up to 5% on its own. A bigger discount asks you: *offer 5%*, *offer what they asked* (confirming it also approves the discount), or *keep the price*.
   - **A different flat:** a new quotation for that flat.
   - **Anything else**, or after 3 revisions: the Inbox asks you to follow up personally (*I'll handle it* pauses the automation for that deal).
6. **If the lead goes quiet,** a reminder goes out every 2 days (3 times), then the Inbox asks what to do.

A revised quotation replaces the old one the moment you confirm it; the old link then shows "no longer open".

### Bookings, end to end

With **Autonomy on**, after a buyer approves their quotation:

1. **The booking form.** The lead receives a private link showing the total, the booking amount (10%) and three payment plans. They pick a plan, enter the reference of their booking-amount payment, tick the acknowledgement and submit. (Payments are simulated — nothing is charged.)
2. **You — confirm the booking.** An Inbox item (and a **Booking** panel on the lead page) shows the plan, the amounts, the payment reference and the full schedule. **Confirm booking** creates the booking and checks off the booking-amount payment; **Cancel — I'll handle it** takes the deal over.
3. **Sent automatically.** The lead moves to **Booked**, the unit is marked booked, and the lead receives the confirmation and payment schedule on WhatsApp and email.
4. **Reminders.** 7 days before each instalment and on the due date, the lead is reminded with an *“I've paid”* link.
5. **You — verify payments.** When the lead reports a payment, an Inbox item asks you to check it against your records: **Verified** records it; **Can't verify** asks the lead to try again.
6. **Overdue and finish.** A payment that stays unpaid after its reminders appears in your Inbox once. When everything is paid, the Inbox asks whether to mark the lead **Won**.

Bookings you create by hand are not touched by this.

- Actions appear directly on eligible cards, each behind a confirmation dialog:
  - **Approve** — a manager's sign-off on a discount above the threshold; sending follows automatically.
  - **Dispatch** — re-send a quotation.
  - **Mark approved by buyer** — for a sent quotation; moves the deal to *Quotation Approved* and unlocks booking.

---

## 11. Governance Center

**Route:** `/governance`

This is the compliance layer, made visible. It's built around the six deterministic hard rules described in [`README.md`](README.md#governance-engine).

- **Status banner** — live system status, allowed-action %, and totals for evaluated/blocked/pending/escalated actions.
- **Decision flow diagram** — Action → Rule Check → Policy Evaluation → Decision → Audit Log, with live counts at each step.
- **Rule monitor** — one card per rule (DNC Protection, Consent Validation, Calling Hours, DLT Templates, Discount Approval, High-Value Deal), each showing evaluated/passed/blocked counts.
- **Latest decisions** table, with a link to the full log.

### 11.1 Audit Log

**Route:** `/governance/audit-log`

Every governance decision ever logged, filterable by **decision** (Allowed/Blocked/Escalated) and by **campaign**. Click any row to expand its full rule-by-rule trace — exactly which checks passed, which failed, and why. Campaign status changes (including children archived because their parent was rejected) are logged here too.

---

## 12. Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl` / `⌘` + `K` | Open the command palette (jump to any page, run a quick action) |
| `↑` / `↓` (in palette) | Move selection |
| `Enter` (in palette) | Run the selected command |
| `Esc` | Close the palette or any open dialog/modal |

---

## Inbox & autonomy

**Route:** `/inbox` — the red number on the **Inbox** link is how many items need you.

**Autonomy switch.** The card at the top turns the autonomous system on or off. While **ON**, every minute the system looks at each open lead and acts on its own — sending follow-ups that are due and matching properties — always through the Governance checks. While **OFF** (the default) nothing happens by itself. The switch stops everything instantly. **Run now** does one pass right away, even when the switch is off — handy for demos. The line under the switch tells you what the last run did.

**Needs you.** Anything the system won't decide on its own appears as a card with a reason and buttons for your decision. Today: a lead that hasn't responded to 3 follow-ups (**Mark as Lost** / **Keep in Nurturing**); a lead who hasn't booked a site visit (**Send new slots** / **Move to Nurturing** / **Mark as Lost**); a visit with no review after its time (**No-show — reschedule** / **I'll record the review**); and a visit where the reviews disagree or were lukewarm (**Treat as positive** / **Move to Nurturing** / **Offer a second visit**). Later phases add quotation and booking confirmations here. **Dismiss** removes an item without acting. Switch to **Handled** to see what was resolved and by whom.

**What the lead sees.** Messages carry a private link (`/p/…`). It opens a simple page with no login where the lead answers in one tap. Links expire and work once.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| **Stage** | Where a lead is in the sales lifecycle (New … Won, plus Nurturing and Lost). It moves automatically as real events happen. |
| **Nurturing** | A lead that isn't ready now and is parked for follow-up. |
| **Quotation Sent / Quotation Approved** | A quotation has gone to the buyer / the buyer has approved it. A manager's *discount approval* is different — it happens before sending and doesn't change the stage. |
| **Pre-Lead / touchpoint** | Each individual contact (a form fill, a call, a WhatsApp message) is logged as a Pre-Lead. Several Pre-Leads with the same phone/email dedupe into one **Lead** — the touchpoint count on a lead is how many Pre-Leads it has. |
| **Instant form** | The channel label for leads that arrive through the Google Form (standing in for an ad platform's native lead form). |
| **First touch / latest touch** | The campaign that generated the *first* Pre-Lead for a lead vs. the campaign that generated the *most recent* one — tracked separately for attribution. |
| **Lead Score** | A deterministic 0–100 score — not AI-generated, fully explainable (see *Why this score* on the Lead page). Hidden until the lead's first contact. |
| **Win Probability** | A related deterministic percentage estimating the likelihood to close, built from the stage plus site-visit interest and conversation intent. Also hidden until first contact. |
| **AI conversation / Conversation Brain** | The text conversation in which the AI assistant qualifies a lead. The AI writes the words; fixed rules do the governance checks and decide the stage. |
| **Communication timeline** | The list of every conversation with a lead, with its transcript and outcome. |
| **Site head's review** | The one human step in the visit flow: how the visit went, which flat the lead liked, and notes. It triggers the lead's feedback form and, with that feedback, the decision. |
| **Visit summary** | A short written account of a completed visit, built from both reviews; stored on the visit and used as context for later messages. |
| **Booking amount** | The first payment that secures the booking — 10% of the quoted total by default. The lead reports it on the booking form; confirming the booking verifies it. |
| **Payment plan** | How the balance is paid: down payment (one instalment), construction-linked (four stages) or flexi (two). These are generic templates, not a real construction schedule. |
| **Quotation PDF** | The one-page quotation the system generates for you to review; it is what the lead receives. Amounts print as "Rs." and taxes are estimates. |
| **Awaiting confirmation** | A quotation the system drafted that no person has confirmed yet. Nothing reaches the lead until you do. |
| **Autonomy** | The switch that lets the system act on its own (send invitations and follow-ups, match properties, send reminders, decide visits). Off by default; found on the Inbox page. |
| **Inbox / escalation** | A decision the system won't make on its own, waiting for a person. |
| **Outbox / Messages sent** | The record of every message sent (or refused) to a lead. *Simulated* means it was recorded but not really delivered. |
| **Lead portal link** | A private link sent to a lead so they can respond (reply to a follow-up, later: visit feedback, quotation, booking form) without logging in. |
| **Follow-up** | A message (WhatsApp, email) or call script drafted by the agent to re-engage a Nurturing lead. A person sends it and records the result. |
| **Orchestrator / Next action** | The central agent that, for any lead, picks the single next action and which specialist (or person) should do it. Shown as the *Next action* card on the Lead page. |
| **Deal** | Created automatically the moment a Lead reaches **Qualified** — one open Deal per Lead. A deal's stage and its lead's stage are always the same. |
| **Efficiency score** | The Optimization Agent's 0–100 rating of a campaign against the rest of the portfolio. |
| **Unspent budget** | Allocated budget minus recorded actual spend — the part the Optimization Agent may propose to reallocate. |
| **DNC** | Do-Not-Call registry — a hard block, no override. |
| **DLT** | The regulatory template-registration requirement for WhatsApp/SMS in India — only registered templates may be dispatched. |
| **Human Dispatch Gate** | The mandatory manual **Confirm dispatch** step before a booking is treated as finalized (FR-PAY-007). |

---

## 14. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Login page loads but signing in does nothing | Double-check the credentials — `admin` / `123456` exactly; there's no account recovery. |
| Every page shows a loading spinner forever, or a "Something went wrong" error card | The backend isn't running, or isn't reachable at `http://localhost:8000`. Start it (see `README.md`) and retry. |
| A page's styling looks broken (no colours, unstyled boxes) | The frontend dev server needs a restart after a Tailwind config change — stop it and run `npm run dev` again. |
| **Submit for approval** is greyed out on a child campaign | Its **parent campaign isn't approved yet**. Open the parent (linked in the note) and get it submitted and approved first. |
| A campaign was archived and I didn't archive it | Its **parent was rejected**, which archives every child automatically. Archived campaigns can't be reopened — create a new campaign instead. |
| **Edit spend** is disabled, or saving spend is refused | Spend needs a **budget** first, and can't be negative or greater than the allocated budget. You also can't lower a budget below what's already been spent. |
| Optimization shows "insufficient data" for everything | Campaigns need at least **5 leads**, and at least two campaigns must have that many, to be compared. Cost metrics also need **actual spend** recorded. |
| "Start AI conversation" is disabled | The lead isn't in an eligible stage (New / Contact Attempted / Contacted / Nurturing) — check the stage badge next to its name. |
| Starting the conversation says governance blocked it | Expected for a lead with no **call consent** on file, or outside 09:00–21:00 IST, or on the DNC list. Grant consent in the sidebar and try again within calling hours. |
| "A conversation is already active" | This lead already has an open conversation — it reappears in the chat box when you reload the page. Finish or **End** it first. |
| The agent doesn't reply and shows an error | The AI model couldn't be reached (rate limit, wrong or missing API key, or a model name the provider no longer offers). Your message is kept — resend it. The administrator should check the `ESTATE360_GROQ_*` / `ESTATE360_OPENROUTER_*` settings in `backend/.env`. |
| "Draft follow-up" is missing, or the Follow-ups panel says it can't contact the lead | The lead isn't in Nurturing, it has no consent on any channel, a draft is already waiting, a sent follow-up still needs its response recorded, or all 3 follow-ups are used up. The panel's first line says which. |
| "I sent this" is refused | Governance blocked it — the lead withdrew consent after the draft was made, or it's a call outside 09:00–21:00 IST. The reason is shown; the draft stays unsent. |
| The buyer approved but no booking form went out | The lead needs WhatsApp or email consent (and an address if only email), the deal must not be paused (*I'll handle it* / *Cancel*), and no Inbox item about this booking may be open. Check Autonomy is on. |
| I confirmed the booking but the lead got no message | They have no consented channel — see *Messages sent* on the lead page. The booking itself is created either way. |
| Payment reminders aren't going out | Reminders only apply to bookings the system created (not hand-made ones), for instalments due within 7 days that haven't been reported. |
| A lead finished a good visit but no quotation was drafted | The visit must have been rated **positive** (a lukewarm or disagreeing visit waits for your decision in the Inbox), the lead needs WhatsApp or email consent (and an address if only email), no quotation may already exist, and the deal must not be paused (you chose *I'll handle it* or *Cancel*). |
| The quotation is confirmed but the lead hasn't received it | A deal over ₹1 Cr waits for a manager — look for *High-value deal* in the Inbox. Or the lead has no consented channel (*Can't send … the quotation* in the Inbox). Check *Messages sent* on the lead page. |
| "No PDF" on a quotation | Only quotations the system drafted have a PDF; ones made by hand don't. |
| The lead's quotation link says it is no longer open | A newer version replaced it, or the lead already answered. The latest version was sent to them separately. |
| A Qualified lead isn't being offered site-visit times | It needs a shortlisted flat on its deal (save Preferences so Property Matching attaches one), consent on WhatsApp or email (and an email address if only email), and free slots in the next 7 days. Also check Autonomy is on and no Inbox item is waiting about this lead. |
| "That time was just taken" | Another visit got the slot first. New options are sent automatically. |
| I can't save a site head's review | The visit may already be reviewed or completed, or it was marked a no-show — reschedule it first. |
| A quiet New lead isn't being nudged | It needs WhatsApp or email consent (and an address if only email), must not be in an active AI conversation, and must have been idle for 1 day (New) or 2 days. Autonomy must be on. |
| A lead moved to Nurturing by itself | It ignored 3 requests to share what it's looking for. The stage history shows *EngagementAgent* as the cause; the follow-up agent now takes over. |
| Nothing happens automatically | **Autonomy** is off (the default) — turn it on from the Inbox page, or use **Run now** for a single pass. Also check the lead is actually in a state the system acts on (e.g. a Nurturing lead whose follow-up is due, with consent and an address for the channel). |
| "Messages sent" shows *Simulated* | No SMTP server is configured (email) or WhatsApp isn't integrated (always simulated). The message was recorded but not delivered. |
| A message shows *Blocked* | Governance refused it — the reason is shown (no consent, unregistered WhatsApp template, or no email address on the lead). |
| A link the lead received says it has expired / was already used | Links expire (30 days for follow-ups) and are single-use. Send a new follow-up. |
| A lead shows "Not scored yet" | It hasn't been contacted yet (New or Contact Attempted). Scores appear after the first real conversation. |
| The agent run says **Blocked by Governance** (older simulated agent) | Same causes as above: no call consent, or outside 09:00–21:00 IST. |
| Can't create a quotation / booking | The deal needs a **unit of interest** — save the lead's Preferences so Property Matching can attach one. A **booking** also needs the deal at **Quotation Approved**, so mark the quotation as approved by the buyer first. |
| **Mark approved by buyer** is missing or refused | Only a quotation that has actually been **sent** can be approved. A draft waiting for a manager's discount approval must be approved (and so sent) first. |
| A quotation went out but the lead is still at Site Visit Completed | The deal is over ₹1 Cr and is held for manager review under the high-value rule. |
| A campaign won't accept a lead | `campaign_id` must reference a real, existing **Child** campaign — parent campaigns can't directly receive leads. |
| Google Form submissions don't show up as leads | Check, in order: the backend is running; the tunnel is running and its **current URL** is in the script; the selected campaign name matches a child campaign; and the script's **Executions** page for the error. |
| A lead from the form says "No child campaign found" in the logs | The dropdown option's text doesn't match any child campaign's name. Fix the spelling or the campaign name. |

---

## 15. Demo walkthrough (end to end)

A script for running one lead through the whole pipeline in the browser — and for checking that everything built so far actually works. Allow about 30 minutes. Each step says **what to do** and **what you should see**; if you don't see it, see the notes at the end.

### Before you start

1. **Restart the backend** (new settings and routes load only on a restart) and start the frontend (`npm run dev`).
2. **Run it between 09:00 and 21:00 IST.** The AI conversation and visit bookings are blocked outside calling hours — that is the governance rule working, not a bug.
3. In `backend/.env`: set `ESTATE360_GROQ_API_KEY` (the AI conversation needs it). `ESTATE360_SMTP_*` is optional — without it email is *simulated*, which is fine. Leave `ESTATE360_PUBLIC_BASE_URL` as `http://localhost:5173` and **open every link on this same computer**.
4. Sign in (`admin` / `123456`). Open **Inbox** and turn **Autonomy ON**. Keep the Inbox in a second tab — you will use **Run now** and its decision buttons throughout.

> **How the autonomy works in this demo.** The scheduler normally runs every minute. Instead of waiting, click **Run now** on the Inbox page after each step below. It does *one* action per lead per click, so a step that needs two things (for example matching a flat, then inviting the lead) may need **two clicks**. Messages the system sends appear on the lead page under **Messages sent** (WhatsApp is always *Simulated*); the private links inside them are what you open to play the lead.

### Part A — Set up (once)

| # | Do | You should see |
|---|---|---|
| A1 | **Campaigns → New**: create a *parent* campaign (e.g. “Digital Media”), submit it, approve it. Then create a *child* (e.g. “Instagram Ads”), submit and approve it. | The child can't be submitted until the parent is approved. Both end as *Approved*. |
| A2 | **Inventory**: add a project (name, location **Thane**, any RERA number), then **one** unit: **2BHK**, any tower/number, carpet area, base price **7500000**. | The unit appears as *Available*. (One unit keeps the flat choice unambiguous later.) |

### Part B — A lead is qualified

| # | Do | You should see |
|---|---|---|
| B1 | **Leads → New lead**: name, a phone (10 digits), **an email** (so you see email too), campaign = your child campaign. | The lead opens at **Contact Attempted** (the older simulated agent makes one automatic attempt on a new lead — expected). **Not scored yet** in the header. In *Consent*, all three channels show *Granted (default)*. |
| B2 | On the lead page open **AI conversation → Start AI conversation**. | A greeting that says it is an AI assistant and the call may be recorded. |
| B3 | Type, as the lead: *“Yes, go ahead”* → *“I want a 2BHK”* → *“Around 60 to 80 lakh in Thane”* (answer any further question briefly). | The agent asks one question at a time. When it ends: stage **Qualified**, **Preferences** filled in, **Matched properties** shows your unit, a **Deal** exists, and the score and win probability now appear. Open **Why this score** to see each factor. |
| B4 | Look at **Next action**. | A recommendation with its reason; *Governance check (preview)* pills if it contacts the lead. |

### Part C — The site visit

| # | Do | You should see |
|---|---|---|
| C1 | Inbox → **Run now** (click again if the first click only says it matched properties). | Lead page → **Messages sent**: a WhatsApp (and an email) with a *“Choose your time here”* link. **Site visit** panel: *Time options sent to the lead* with three slots. |
| C2 | Copy the link from **Messages sent** (open the message) into a new tab. Pick a slot → **Confirm my visit**. | “Your visit is booked …”. Back on the lead page: stage **Site Visit Scheduled**; a confirmation message; the visit appears in **Site visit** and on the **Site Visits** page. |
| C3 | In **Site visit → Site head's review**: choose **Lead loved it**, pick the flat, add a note, **Save review**. | Status *Waiting for the lead's feedback*. A new message with a feedback link appears under **Messages sent**. The stage has *not* changed yet. |
| C4 | Open that feedback link as the lead: 5 stars, pick the flat, *Yes, I'm interested*, **Send feedback**. | Within a moment the visit shows **Completed** with a written **Visit summary**; stage **Site Visit Completed**. |

### Part D — The quotation

| # | Do | You should see |
|---|---|---|
| D1 | Inbox → **Run now**. | A new item **Confirm quotation v1 for …** (and the same on the lead page under *Deal → Quotations*, marked *Awaiting your confirmation*). Nothing has been sent to the lead. |
| D2 | Click **View PDF**. | A one-page quotation: the home, base price, GST and registration (estimates — demo rates), total. |
| D3 | **Confirm & send**. | Stage **Quotation Sent**. **Messages sent** shows the quotation on WhatsApp *and* email (the email lists a PDF attachment). |
| D4 | Open the quotation link as the lead. | The price breakdown and a **Download the quotation (PDF)** button. |
| D5 | *(Optional — revisions)* Choose **I'd like something changed → A better price** and send. | A new item **Confirm quotation v2** at a 1% discount. Confirm it; the old link now says it is no longer open — use the new link from **Messages sent**. |
| D6 | Choose **Approve this quotation** → **Send my response**. | Stage **Quotation Approved**. |

### Part E — The booking and payments

| # | Do | You should see |
|---|---|---|
| E1 | Inbox → **Run now**. | A *booking form* message. The **Booking** panel says *Booking form sent — waiting for the lead*. |
| E2 | Open the link: it shows the total and the booking amount (10%). Pick a plan (e.g. *Flexi*), type any payment reference (e.g. `UTR123`), tick the box, **Submit booking**. | The **Booking** panel says *waiting for your confirmation* and shows the schedule. An Inbox item **Confirm booking** appears. |
| E3 | **Confirm booking** (Inbox or the lead page). | Stage **Booked**; the unit becomes *Booked* in Inventory; the lead receives a confirmation with the payment schedule; the *Deal → Booking* section lists the installments. |
| E4 | **Make a payment due soon** (instalments are weeks away, so bring one forward): in MongoDB Compass open the `payment_installments` collection and change one installment's `due_date` to a date within the next 7 days (e.g. tomorrow, as `YYYY-MM-DD` text). | — |
| E5 | Inbox → **Run now**. | A *payment reminder* message with an *“I've paid”* link. |
| E6 | Open it as the lead: enter the amount and a reference → **Send**. | An Inbox item **Verify … payment**. |
| E7 | **Verified — record payment**. | The installment shows *Paid* in the Deal panel; the lead is thanked. |
| E8 | Repeat E4–E7 for the remaining installment(s). | When all are paid, Inbox → **Run now** raises **All payments recorded** → **Mark as Won** → stage **Won**. |

### Part F — Side paths worth seeing

| Path | How to trigger | You should see |
|---|---|---|
| **Not interested → Nurturing → follow-ups** | Make a second lead; in the AI conversation say *“Actually I'm not interested.”* | Stage **Nurturing**. **Follow-ups** panel → **Draft now (early)** produces a short message with an opt-out line; **I sent this** runs the governance check, then you record how the lead responded. (With Autonomy on, the first follow-up is sent automatically after 2 days instead.) |
| **Opt-out** | In a conversation say *“Please stop calling me.”* | Call consent is switched off and the lead is **Lost** — instantly, even without the AI. |
| **A quiet lead is nudged** | Make a third lead and don't talk to it. In Compass edit the lead's `customer_state.last_interaction_at` to 3 days ago. Inbox → **Run now**. | A *“what are you looking for?”* message with a form link; submitting it qualifies the lead. Ignoring it three times (edit the request's `last_sent_at` back each time) moves the lead to **Nurturing**. |
| **Stalled deal** | Edit a Qualified+ lead's `customer_state.last_interaction_at` to 9 days ago; **Run now**. | A **Stalled** tag beside the stage. |
| **Governance** | Open **Governance → Audit log** after any step. | Every message and decision was checked and logged, with the rules that passed or failed. |
| **Kill switch** | Turn **Autonomy OFF**, then **Run now**. | **Run now** still works (it is explicit), but the background loop does nothing. |
| **Campaign advice** | **Campaigns → Optimization**. | Per-campaign scores with reasons (needs ≥5 leads in ≥2 campaigns). |

### If something doesn't happen

| Symptom | Likely cause |
|---|---|
| **Start AI conversation** says governance blocked it | Outside 09:00–21:00 IST, or call consent was switched off. |
| The agent doesn't reply / shows an error | The AI key is missing or the model name is no longer offered — check `ESTATE360_GROQ_*` in `backend/.env` and restart the backend. |
| **Run now** does nothing for a Qualified lead | It needs a shortlisted flat first (the first click matches, the second invites), a consented channel, and no open Inbox item about that lead. |
| A link says “not valid” or “no longer open” | It was used, replaced by a newer version, or expired. Take the latest one from **Messages sent**. |
| No email attachment / “Simulated” everywhere | SMTP isn't configured — expected. WhatsApp is always simulated. |
| Quotation not drafted after the visit | The visit must have been rated positive, and the lead needs WhatsApp or email consent. If the site head and the lead picked different flats, the lead is asked which one first. |
| Times in Compass edits | `due_date` is stored as text (`YYYY-MM-DD`); `last_interaction_at` is a date-time. |

---

*For the technical README (installation, architecture, API reference), see [`README.md`](README.md). For the original product specification, see [`docs/`](docs/).*
