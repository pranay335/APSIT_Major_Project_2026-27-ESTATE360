"""Seed the real MongoDB Atlas database with realistic demo/test data —
campaigns, leads (across all pipeline stages), pre-lead touchpoints
(including dedup examples), and governance audit log entries.

This is NOT test fixture data (mongomock) — it writes to whatever
ESTATE360_MONGO_URI is configured in backend/.env, so it persists across
restarts for manual UI testing per Database_Design_V1.md's real schema.

Leads are created through the real create_lead() service path (so
de-duplication, Pre-Lead creation, and campaign validation are all
genuinely exercised, not bypassed) and then have their stage/score/
win-probability set directly afterward — real Lead Nurturing (Agent
Runtime driving stage transitions) doesn't exist yet, so this is the
only way to get varied-stage demo data before that's built.

Run: .venv/Scripts/python scripts/seed_data.py
Clear existing seed data first with: .venv/Scripts/python scripts/seed_data.py --clear
"""
import asyncio
import sys
from datetime import date, datetime, timezone

from bson import ObjectId

from app.db.mongo import get_db
from app.services.campaign.schemas import CampaignCreate, CampaignStatus, CampaignType, SourceType
from app.services.campaign.service import approve_campaign, create_campaign, submit_for_approval, transition_status
from app.services.governance.audit_log import write_entry
from app.services.governance.schemas import Decision, RuleCheckResult
from app.services.lead.schemas import LeadCreate
from app.services.lead.service import create_lead

PROJECT_NAME = "Estate360 Heights — September 2026 Launch"

SEED_MARKER = "seed-v1"  # tagged onto campaign names so --clear can find them precisely


async def clear_seed_data(db):
    campaigns = await db.campaigns.find({"name": {"$regex": SEED_MARKER}}).to_list(length=None)
    campaign_ids = [str(c["_id"]) for c in campaigns]
    leads = await db.leads.find({"campaign_id": {"$in": campaign_ids}}).to_list(length=None)
    lead_ids = [l["_id"] for l in leads]

    r1 = await db.leads.delete_many({"campaign_id": {"$in": campaign_ids}})
    r2 = await db.pre_leads.delete_many({"campaign_id": {"$in": campaign_ids}})
    r3 = await db.campaigns.delete_many({"name": {"$regex": SEED_MARKER}})
    r4 = await db.governance_audit_log.delete_many({"subject_lead_id": {"$in": [str(i) for i in lead_ids]}})
    print(f"Cleared: {r1.deleted_count} leads, {r2.deleted_count} pre_leads, "
          f"{r3.deleted_count} campaigns, {r4.deleted_count} audit log entries")


async def seed(db):
    # --- Campaigns -----------------------------------------------------
    digital = await create_campaign(db, CampaignCreate(
        type=CampaignType.PARENT, name=f"Digital Media ({SEED_MARKER})",
        source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=200000,
        project_name=PROJECT_NAME, channel="Digital Media",
    ))
    portals = await create_campaign(db, CampaignCreate(
        type=CampaignType.PARENT, name=f"Property Portals ({SEED_MARKER})",
        source_type=SourceType.PORTAL, start_date=date(2026, 1, 1), budget=150000,
        project_name=PROJECT_NAME, channel="Property Portals",
    ))
    referrals = await create_campaign(db, CampaignCreate(
        type=CampaignType.PARENT, name=f"Referrals ({SEED_MARKER})",
        source_type=SourceType.REFERRAL, start_date=date(2026, 1, 1),
        project_name=PROJECT_NAME, channel="Referrals",
    ))

    instagram = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=digital.id, name="Instagram Ads",
        source_type=SourceType.DIGITAL, start_date=date(2026, 1, 5), budget=60000, expected_leads_target=100,
        project_name=PROJECT_NAME, channel="Digital Media", source="Instagram", medium="Paid Social",
        utm_source="instagram", utm_medium="paid_social", utm_campaign="thane_2bhk_sep",
    ))
    facebook = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=digital.id, name="Facebook Ads",
        source_type=SourceType.DIGITAL, start_date=date(2026, 1, 5), budget=50000, expected_leads_target=80,
        project_name=PROJECT_NAME, channel="Digital Media", source="Facebook", medium="Paid Social",
        utm_source="facebook", utm_medium="paid_social", utm_campaign="thane_2bhk_sep_fb",
    ))
    ninety9acres = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=portals.id, name="99acres",
        source_type=SourceType.PORTAL, start_date=date(2026, 1, 10), budget=70000, expected_leads_target=60,
        project_name=PROJECT_NAME, channel="Property Portals", source="99acres", medium="Portal Lead",
    ))
    magicbricks = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=portals.id, name="MagicBricks",
        source_type=SourceType.PORTAL, start_date=date(2026, 1, 10), budget=50000, expected_leads_target=50,
        project_name=PROJECT_NAME, channel="Property Portals", source="MagicBricks", medium="Portal Lead",
    ))
    customer_referral = await create_campaign(db, CampaignCreate(
        type=CampaignType.CHILD, parent_id=referrals.id, name="Customer Referral",
        source_type=SourceType.REFERRAL, start_date=date(2026, 1, 15),
        project_name=PROJECT_NAME, channel="Referrals", source="Customer Referral", medium="Word of Mouth",
    ))

    # Advance the seeded campaigns through the real governed lifecycle
    # (Submitted -> Approved -> Active) so the demo shows the approval
    # workflow, not just the Draft a new campaign starts in. One child is
    # left Pending Approval and one Rejected to demonstrate those states too.
    async def _approve_and_activate(campaign, submitter="Rahul (Marketing)", approver="Marketing Manager"):
        await submit_for_approval(db, campaign.id, actor=submitter)
        await approve_campaign(db, campaign.id, actor=approver, comment="Approved for launch")
        await transition_status(db, campaign.id, CampaignStatus.ACTIVE)

    for campaign in (digital, portals, instagram, ninety9acres, magicbricks, referrals, customer_referral):
        await _approve_and_activate(campaign)

    # Facebook Ads: approved, activated, then paused — demonstrates the
    # Active -> Paused edge.
    await _approve_and_activate(facebook)
    await transition_status(db, facebook.id, CampaignStatus.PAUSED)

    print("Created 3 parent campaigns and 5 child campaigns (governed Active/Paused lifecycle demo)")

    # --- Leads: name, phone, campaign, channel, raw_inquiry, target stage, score, win_prob
    lead_specs = [
        ("Ravi Sharma", "9800000001", instagram.id, "webform", "Looking for a 2BHK under 80L in Andheri", "New", 20, None),
        ("Priya Nair", "9800000002", ninety9acres.id, "portal", "Interested in 3BHK near Powai, budget 1.2Cr", "AttemptedContact", 25, None),
        ("Amit Verma", "9800000003", facebook.id, "webform", "3BHK Villa, possession within 6 months", "Connected", 45, 20),
        ("Sneha Iyer", "9800000004", magicbricks.id, "portal", "2BHK, ready to move, budget 90L", "Qualified", 65, 40),
        ("Karan Mehta", "9800000005", instagram.id, "webform", "Studio apartment near IT park", "Qualified", 60, 35),
        ("Anjali Desai", "9800000006", customer_referral.id, "cp_referral", "Referred by existing customer, 3BHK 1.5Cr", "SiteVisitScheduled", 75, 55),
        ("Rahul Kapoor", "9800000007", ninety9acres.id, "portal", "2BHK near Andheri station", "SiteVisitScheduled", 70, 50),
        ("Neha Joshi", "9800000008", facebook.id, "webform", "3BHK, budget flexible up to 1.3Cr", "SiteVisitDone", 80, 65),
        ("Vikram Singh", "9800000009", instagram.id, "webform", "Villa, family of 5, needs garden", "SiteVisitDone", 78, 60),
        ("Pooja Reddy", "9800000010", magicbricks.id, "portal", "1.5Cr budget, 3BHK Powai", "Negotiation", 88, 75),
        ("Arjun Rao", "9800000011", customer_referral.id, "cp_referral", "High value deal, 2Cr penthouse interest", "Negotiation", 90, 70),
        ("Divya Menon", "9800000012", ninety9acres.id, "portal", "2BHK, first-time buyer", "Booked", 95, 90),
        ("Suresh Pillai", "9800000013", instagram.id, "webform", "3BHK, booked after 2 site visits", "Booked", 92, 88),
        ("Kavita Bhatt", "9800000014", facebook.id, "webform", "Registered, possession next month", "Registered", 100, 100),
        ("Manoj Kumar", "9800000015", magicbricks.id, "portal", "Budget too low, went with competitor", "Lost", 15, 5),
        ("Ritu Agarwal", "9800000016", customer_referral.id, "cp_referral", "Unresponsive after initial call", "Lost", 10, None),
        ("Deepak Chawla", "9800000017", instagram.id, "webform", "2BHK inquiry, no response yet", "AttemptedContact", 22, None),
        ("Meera Krishnan", "9800000018", ninety9acres.id, "portal", "3BHK, budget 1.1Cr, wants sea view", "Connected", 48, 22),
    ]

    created_leads = []
    for name, phone, campaign_id, channel, inquiry, stage, score, win_prob in lead_specs:
        utm = {}
        if campaign_id == instagram.id:
            utm = {"utm_source": "instagram", "utm_medium": "paid_social", "utm_campaign": "thane_2bhk_sep"}
        result = await create_lead(db, LeadCreate(
            name=name, phone=phone, campaign_id=campaign_id, channel=channel, raw_inquiry=inquiry, **utm,
        ))
        update = {"customer_state.stage": stage, "lead_score": score}
        if win_prob is not None:
            update["win_probability"] = win_prob
        if stage == "Lost":
            update["customer_state.lost_reason"] = "Budget mismatch" if "low" in inquiry else "Unresponsive"
        await db.leads.update_one({"_id": ObjectId(result.id)}, {"$set": update})
        created_leads.append(result)

    print(f"Created {len(created_leads)} leads across all pipeline stages")

    # --- Dedup examples: same customers contacted via a second channel ---
    dedup_pairs = [
        ("Ravi Sharma", "9800000001", magicbricks.id, "portal"),
        ("Sneha Iyer", "9800000004", instagram.id, "webform"),
        ("Pooja Reddy", "9800000010", ninety9acres.id, "portal"),
    ]
    for name, phone, second_campaign_id, channel in dedup_pairs:
        result = await create_lead(db, LeadCreate(
            name=name, phone="+91 " + phone[:5] + " " + phone[5:], campaign_id=second_campaign_id, channel=channel,
        ))
        assert result.deduplicated, f"expected dedup for {name}"
    print(f"Created {len(dedup_pairs)} dedup touchpoints (second Pre-Lead per Lead, no duplicate Lead)")

    # --- Governance audit log: a mix of Allowed / Blocked / Escalated ---
    now = datetime.now(timezone.utc)
    audit_entries = [
        ("outbound_call", "QualificationAgent", Decision.ALLOWED, False,
         [RuleCheckResult(rule="dnc_check", result=True, reason="Not listed on DNC registry"),
          RuleCheckResult(rule="calling_hours", result=True, reason="14:00 is within 9:00-21:00 IST"),
          RuleCheckResult(rule="consent_check", result=True, reason="Consent granted for call")]),
        ("outbound_call", "QualificationAgent", Decision.BLOCKED, False,
         [RuleCheckResult(rule="dnc_check", result=False, reason="+919999900001 is listed on the DNC registry")]),
        ("outbound_call", "QualificationAgent", Decision.BLOCKED, False,
         [RuleCheckResult(rule="dnc_check", result=True, reason="Not listed on DNC registry"),
          RuleCheckResult(rule="calling_hours", result=False, reason="23:00 is outside the permissible 9:00-21:00 IST window")]),
        ("deal_stage_change", "AgentRuntime", Decision.ESCALATED, True,
         [RuleCheckResult(rule="high_value_deal_gate", result=False, reason="Deal value ₹1,50,00,000 exceeds ₹1,00,00,000 — manager review required")]),
        ("whatsapp_send", "FollowUpAgent", Decision.ALLOWED, False,
         [RuleCheckResult(rule="consent_check", result=True, reason="Consent granted for whatsapp"),
          RuleCheckResult(rule="dlt_template_check", result=True, reason="'site_visit_confirmation_v1' is DLT-registered")]),
        ("whatsapp_send", "FollowUpAgent", Decision.BLOCKED, False,
         [RuleCheckResult(rule="consent_check", result=True, reason="Consent granted for whatsapp"),
          RuleCheckResult(rule="dlt_template_check", result=False, reason="'unapproved_promo_template' is not in the DLT-registered template list")]),
        ("quotation_dispatch", "QuotationAgent", Decision.ESCALATED, True,
         [RuleCheckResult(rule="discount_threshold", result=False, reason="8.0% exceeds the 5.0% auto-approval threshold")]),
    ]
    for i, (action_type, proposed_by, decision, human_approval, rules) in enumerate(audit_entries):
        subject_lead_id = created_leads[i % len(created_leads)].id
        await write_entry(
            db, action_type=action_type, proposed_by=proposed_by, decision=decision,
            rules_checked=rules, human_approval_required=human_approval, subject_lead_id=subject_lead_id,
        )
    print(f"Created {len(audit_entries)} governance audit log entries")


async def main():
    db = get_db()
    if "--clear" in sys.argv:
        await clear_seed_data(db)
        return
    await seed(db)
    print("\nSeed complete.")


if __name__ == "__main__":
    asyncio.run(main())
