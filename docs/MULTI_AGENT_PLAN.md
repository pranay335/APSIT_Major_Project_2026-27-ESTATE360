# Implementation Plan: End-to-End Automated Agent Pipeline

This plan outlines the steps to upgrade your system to support the fully automated voice and action flow you described. 

Currently, the CRM has a text-based/email-based follow-up pipeline. We will upgrade the Voice layer to act as a **Multi-Agent System** that fields different phone calls based on the lead's stage.

## 1. Multi-Agent Voice Router
Right now, `voice.py` assumes every call is for "Qualification". We will upgrade `voice.py` to check the `LeadStage` and dynamically assign a different AI persona:
* `NEW` / `CONTACTED` ➔ **Qualification Agent**
* `QUALIFIED` ➔ **Site Visit Scheduling Agent**
* `SITE_VISIT_COMPLETED` ➔ **Quotation Agent**

## 2. Update the Qualification Agent
* **Prompt Update:** Modify the end-of-call instruction in `app/services/voice/prompts.py`. After extracting Budget, Configuration, and Location, the LLM will be instructed to say: *"Great, I have noted your preferences. I will have our site visit scheduling agent call you shortly to arrange a tour. Have a great day!"*
* **Stage Advance:** The system already handles this. Once the extraction completes, the orchestrator moves the lead to `QUALIFIED`.

## 3. Build the Site Visit Scheduling Voice Agent
Currently, site visits are scheduled by emailing the user a secure link to pick a slot. We will replace this with a Voice Agent:
* **New LLM Prompts:** Create `SITE_VISIT_IDENTITY`, `SITE_VISIT_TASK`, and `SITE_VISIT_EXTRACTION`.
* **Behavior:** The AI will call the lead, greet them, and say, *"I am calling to schedule your site visit. Are you available tomorrow at 10 AM or 4 PM?"*
* **Data Extraction:** The LLM extracts the agreed `scheduled_datetime`.
* **Database Action:** Upon call completion, the system automatically writes a new `SiteVisit` document to the DB and changes the lead's stage to `SITE_VISIT_SCHEDULED`.

## 4. Manual Human Confirmation (Already Built)
* Once the lead visits the site, the Human Admin opens the CRM dashboard, clicks on the Site Visit, and submits the **"Site Head Review"**.
* Doing this automatically moves the lead to `SITE_VISIT_COMPLETED`. (No code changes needed here!)

## 5. Build the Quotation Voice Agent
* **New LLM Prompts:** Create `QUOTATION_IDENTITY`, `QUOTATION_TASK`, and `QUOTATION_EXTRACTION`.
* **Behavior:** The AI calls the lead and says, *"I hope you enjoyed the site visit. I'm preparing your quotation now. Did you want to include parking or any specific floor preference?"*
* **Data Extraction:** Extracts final preferences for the price quote.
* **Database Action:** The system automatically generates a PDF Quotation in `DRAFT` status and assigns it to the human for approval.

## 6. Human Approval & Automated Email
* The generated Quotation appears in the Admin Dashboard with a "Pending Approval" tag.
* The Human reviews the numbers and clicks **"Approve"**.
* This triggers the existing `QuotationAgent`, which automatically emails the PDF to the lead using Brevo.

---
### Next Steps
If you approve this plan, I will start by refactoring `voice.py` and `prompts.py` to support multiple agents, and then build the **Site Visit Scheduling Voice Agent**!
