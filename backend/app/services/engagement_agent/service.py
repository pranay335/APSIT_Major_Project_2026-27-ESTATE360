"""Engagement agent — stall handling for the EARLY stages (New, Contact Attempted,
Contacted, and a Qualified lead the system can't progress).

Without a voice channel nobody can be called, so a lead that goes quiet is asked,
in writing, to tell us what they're looking for on a secure form. Their answer does
what a good qualification conversation does: saves preferences, moves the stage by
the same rules, and creates the Deal with matched units.

  * stalled = no activity for 1 day (New) or 2 days (Contact Attempted / Contacted / Qualified)
  * nudged up to 3 times, 2 days apart (shared cadence), then:
      - early stages → automatically moved to **Nurturing** (non-destructive; the Follow-up
        agent takes over). The reason is recorded in the stage history.
      - Qualified    → the Inbox (`lead_unresponsive`)
  * Qualified with preferences but nothing in inventory fits for 7 days → Inbox (`no_matching_inventory`)

Fixed text and rules only; no LLM.
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.qualified_email import send_qualified_email
from app.services.agent_runtime.service import attach_matched_units
from app.services.cadence import MAX_ATTEMPTS, RESEND_AFTER_DAYS
from app.services.deal.service import get_or_create_deal
from app.services.inbox.schemas import DecisionOption
from app.services.inbox.service import raise_escalation
from app.services.knowledge.schemas import Configuration
from app.services.lead.lifecycle import can_transition, set_lead_stage
from app.services.lead.schemas import LeadStage, PreferencesUpdate
from app.services.lead.service import get_lead, recompute_scores, update_preferences
from app.services.lead.stage_actions import change_lead_stage
from app.services.quotation_agent.service import _send_one, deliverable_channels, open_deal

AGENT = "EngagementAgent"
EARLY = (LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED, LeadStage.CONTACTED)
STALL_AFTER_DAYS = {"New": 1, "ContactAttempted": 2, "Contacted": 2, "Qualified": 2}
NO_INVENTORY_ESCALATE_DAYS = 7
T_REQUEST = "details_request_v1"


class EngagementError(ValueError):
    pass


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


_PREF_FIELDS = ("budget_min", "budget_max", "configuration_preference", "location_preference")


async def _send(db, lead: dict, req: dict, now: datetime) -> bool:
    from app.services.engagement_agent import purposes as engagement_purposes  # noqa: F401
    from app.services.portal import purposes  # noqa: F401
    from app.services.portal.service import create_link

    link = await create_link(db, str(lead["_id"]), "qualification_form", ref_id=str(req["_id"]), ttl_days=14, now=now)
    first = (lead["name"] or "there").split()[0]
    body = (f"Hi {first}, thanks for your interest in Vastu Realty! Tell us what you're looking for — it takes a minute — "
            f"and we'll find the right homes for you: {link.url}")
    ok = False
    for ch in deliverable_channels(lead):
        ok = await _send_one(db, str(lead["_id"]), ch, "Tell us what you're looking for", body, T_REQUEST, None, str(req["_id"]), now) or ok
    if ok:
        await db.engagement_requests.update_one({"_id": req["_id"]}, {"$set": {"last_sent_at": now}, "$inc": {"sends": 1}})
    return ok


async def run_autonomous(db: AsyncIOMotorDatabase, llm, lead_id: str, *, now: datetime | None = None) -> str:
    """Returns "nudged", "renudged", "nurtured", "escalated" or "skipped:<why>"."""
    now = now or datetime.now(timezone.utc)
    lead = await get_lead(db, lead_id)
    if not lead:
        return "skipped:no_lead"
    stage = LeadStage(lead["customer_state"]["stage"])
    if stage not in EARLY and stage != LeadStage.QUALIFIED:
        return "skipped:wrong_stage"
    if not deliverable_channels(lead):
        return "skipped:no_channel"
    if await db.conversations.find_one({"lead_id": lead["_id"], "status": "active"}):
        return "skipped:in_conversation"
    if await db.escalations.find_one({"lead_id": lead["_id"], "type": {"$in": ["lead_unresponsive", "no_matching_inventory"]}, "status": "open"}):
        return "skipped:awaiting_decision"

    state = lead["customer_state"]
    if stage == LeadStage.QUALIFIED:
        deal = await open_deal(db, lead["_id"])
        if not deal or deal.get("units_of_interest"):
            return "skipped:progressing"  # the site-visit agent takes it from here
        if any(state.get(k) not in (None, "") for k in _PREF_FIELDS):
            return await _no_inventory(db, lead, now)

    last = _aware(state.get("last_interaction_at") or lead["created_at"])
    if now < last + timedelta(days=STALL_AFTER_DAYS[stage.value]):
        return "skipped:not_stalled"

    req = await db.engagement_requests.find_one({"lead_id": lead["_id"], "status": "pending"})
    if not req:
        req = {"lead_id": lead["_id"], "status": "pending", "sends": 0, "created_at": now}
        req["_id"] = (await db.engagement_requests.insert_one(req)).inserted_id
        return "nudged" if await _send(db, lead, req, now) else "skipped:not_sent"
    if req.get("last_sent_at") and now < _aware(req["last_sent_at"]) + timedelta(days=RESEND_AFTER_DAYS):
        return "skipped:waiting"
    if req["sends"] >= MAX_ATTEMPTS:
        await db.engagement_requests.update_one({"_id": req["_id"]}, {"$set": {"status": "closed"}})
        if stage in EARLY:
            await change_lead_stage(db, lead_id, LeadStage.NURTURING, actor=AGENT)
            return "nurtured"
        _, created = await raise_escalation(
            db, type="lead_unresponsive", title=f"{lead['name']} hasn't shared their preferences",
            reason=f"The lead is Qualified but has no preferences, and they didn't answer {MAX_ATTEMPTS} requests, so no flat can be shortlisted.",
            options=[DecisionOption(key="keep_trying", label="Ask again", style="primary"), DecisionOption(key="handle", label="I'll handle it"),
                     DecisionOption(key="nurture", label="Move to Nurturing"), DecisionOption(key="lost", label="Mark as Lost", style="danger")],
            dedupe_key=f"lead_unresponsive:{req['_id']}", lead_id=lead_id, ref_type="lead", ref_id=lead_id, now=now,
        )
        return "escalated" if created else "skipped:already_escalated"
    return "renudged" if await _send(db, lead, req, now) else "skipped:not_sent"


async def _no_inventory(db, lead: dict, now: datetime) -> str:
    """Qualified with preferences, but nothing available fits."""
    if await find_matching_units(db, lead):
        return "skipped:matches_exist"  # the matching step will attach them
    cursor = db.lead_stage_events.find({"lead_id": lead["_id"], "to_stage": LeadStage.QUALIFIED.value}).sort("at", -1)
    entry = None
    async for ev in cursor:
        entry = _aware(ev["at"])
        break
    entry = entry or _aware(lead["created_at"])
    if now < entry + timedelta(days=NO_INVENTORY_ESCALATE_DAYS):
        return "skipped:waiting_for_inventory"
    _, created = await raise_escalation(
        db, type="no_matching_inventory", title=f"No available home fits {lead['name']}'s preferences",
        reason=f"The lead has been Qualified for {NO_INVENTORY_ESCALATE_DAYS}+ days and nothing in inventory matches. Add inventory, adjust their preferences, or decide.",
        options=[DecisionOption(key="keep_waiting", label="Keep waiting", style="primary"), DecisionOption(key="handle", label="I'll handle it"),
                 DecisionOption(key="nurture", label="Move to Nurturing")],
        dedupe_key=f"no_matching_inventory:{lead['_id']}:{entry.isoformat()}", lead_id=str(lead["_id"]), ref_type="lead", ref_id=str(lead["_id"]), now=now,
    )
    return "escalated" if created else "skipped:already_escalated"


async def submit_details(db: AsyncIOMotorDatabase, request_id: str, answers: dict, *, now: datetime | None = None) -> str:
    """The lead answered the details form. Same outcome rules as the AI conversation."""
    now = now or datetime.now(timezone.utc)
    req = await db.engagement_requests.find_one({"_id": ObjectId(request_id)})
    if not req or req["status"] != "pending":
        raise EngagementError("This form is no longer open.")
    lead_id = str(req["lead_id"])
    lead = await get_lead(db, lead_id)
    await db.engagement_requests.update_one({"_id": req["_id"]}, {"$set": {"status": "answered", "answered_at": now}})
    stage = LeadStage(lead["customer_state"]["stage"])

    interest = answers["interest"]
    if interest == "not_interested":
        await db.leads.update_one({"_id": lead["_id"]}, {"$set": {"customer_state.intent": "not_interested"}})
        if stage in EARLY or stage == LeadStage.QUALIFIED:
            await change_lead_stage(db, lead_id, LeadStage.NURTURING, actor=AGENT)
        return "Thanks for letting us know — we won't keep nudging you. Reach out any time."

    prefs: dict = {}
    if answers.get("configuration"):
        prefs["configuration_preference"] = Configuration(answers["configuration"])
    lo, hi = answers.get("budget_min"), answers.get("budget_max")
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    if lo is not None:
        prefs["budget_min"] = lo
    if hi is not None:
        prefs["budget_max"] = hi
    if answers.get("location"):
        prefs["location_preference"] = answers["location"]
    if prefs:
        await update_preferences(db, lead_id, PreferencesUpdate(**prefs))
    await db.leads.update_one(
        {"_id": lead["_id"]}, {"$set": {"customer_state.intent": "interested" if interest == "looking" else "exploring", "customer_state.last_interaction_at": now}}
    )

    qualifies = bool(prefs.get("configuration_preference")) and any(k in prefs for k in ("budget_min", "budget_max", "location_preference"))
    if stage in EARLY:
        current = stage
        for target in ([LeadStage.CONTACTED, LeadStage.QUALIFIED] if qualifies else [LeadStage.CONTACTED]):
            if current != target and can_transition(current, target):
                await set_lead_stage(db, lead_id, target, reason="Shared their requirements on the details form", actor=AGENT, now=now)
                current = target
        if current == LeadStage.QUALIFIED:
            fresh = await get_lead(db, lead_id)
            matches = await find_matching_units(db, fresh)
            await get_or_create_deal(db, lead_id, unit_ids=[m.unit_id for m in matches])
            await send_qualified_email(db, lead_id, matches=matches)
    elif stage == LeadStage.QUALIFIED:
        await attach_matched_units(db, lead_id)
    await recompute_scores(db, lead_id)
    return "Thank you! We'll be in touch shortly with homes that fit what you're looking for."
