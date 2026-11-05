"""Autonomy engine — the scheduler that makes the system act without a click.

Each tick looks at every open lead and runs the ONE thing the platform is
allowed to do on its own for it. Hard limits keep it safe:

  * a kill switch (stored in the database, toggled from the Inbox page) — off
    means no autonomous action at all;
  * a cap on actions per tick, and one action per lead per tick;
  * a lock, so two ticks never overlap;
  * each lead is isolated — an error on one is recorded and the tick carries on;
  * only actions in `_HANDLERS` run; everything else is left for people or for
    a later phase, and every action is audited (`scheduler_runs`, the outbox,
    governance, `orchestrator_runs`).
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.core.config import settings
from app.services.agent_runtime.qualified_email import SELECTION_WAIT_DAYS, shortlist_emailed_at
from app.services.followup.service import run_autonomous as run_follow_up
from app.services.lead.schemas import LeadStage
from app.services.llm.client import LLMClient
from app.services.orchestrator.schemas import Action
from app.services.orchestrator.service import decide_next_action, run_next_action
from app.services.booking_agent.service import run_autonomous as run_booking_agent
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.engagement_agent.service import run_autonomous as run_engagement_agent
from app.services.quotation_agent.service import release as release_quotation, run_autonomous as run_quotation_agent
from app.services.visit_agent.service import run_autonomous as run_visit_agent
from app.services.property_call.service import Step as PropertyCallStep, run_autonomous as run_property_call

log = logging.getLogger(__name__)

_SETTINGS_ID = "autonomy"
_MAX_LEADS_PER_TICK = 500
_tick_lock = asyncio.Lock()


class TickSummary(BaseModel):
    ran: bool
    skipped_reason: str | None = None
    source: str = "scheduler"
    examined: int = 0
    actions: dict[str, int] = {}
    errors: list[str] = []
    started_at: datetime | None = None
    finished_at: datetime | None = None


async def is_enabled(db: AsyncIOMotorDatabase) -> bool:
    doc = await db.system_settings.find_one({"_id": _SETTINGS_ID})
    if doc and "enabled" in doc:
        return bool(doc["enabled"])
    return settings.estate360_autonomy_enabled_default


async def set_enabled(db: AsyncIOMotorDatabase, enabled: bool, *, actor: str = "Manual") -> bool:
    await db.system_settings.update_one(
        {"_id": _SETTINGS_ID},
        {"$set": {"enabled": enabled, "updated_at": datetime.now(timezone.utc), "updated_by": actor}},
        upsert=True,
    )
    return enabled


async def _handle_match(db, llm, lead: dict, now: datetime) -> str | None:
    decision = await decide_next_action(db, str(lead["_id"]), now=now)
    if decision.action != Action.MATCH_PROPERTIES or not decision.auto_executable:
        return None
    result = await run_next_action(db, str(lead["_id"]), llm=llm, now=now)
    return "match_properties" if result.status.value == "executed" else None


async def _handle_follow_up(db, llm, lead: dict, now: datetime) -> str | None:
    status = await run_follow_up(db, llm, str(lead["_id"]), now=now)
    head = status.split(":")[0]
    return f"follow_up_{head}" if head in ("sent", "escalated", "error") else None


async def _handle_property_call(db, lead: dict, now: datetime) -> PropertyCallStep:
    """Ring a Qualified lead about their matched properties (when enabled). `hold` means we are waiting on the phone."""
    return await run_property_call(db, str(lead["_id"]), now=now)


async def _handle_visit(db, llm, lead: dict, now: datetime) -> str | None:
    status = await run_visit_agent(db, llm, str(lead["_id"]), now=now)
    head = status.split(":")[0]
    return f"visit_{head}" if head in ("invited", "reinvited", "booked_preferred", "reminded", "feedback_reminded", "evaluated", "escalated") else None


async def _handle_quotation(db, llm, lead: dict, now: datetime) -> str | None:
    status = await run_quotation_agent(db, llm, str(lead["_id"]), now=now)
    head = status.split(":")[0]
    return f"quotation_{head}" if head in ("drafted", "unit_requested", "delivered", "chased", "escalated") else None


async def _handle_booking(db, llm, lead: dict, now: datetime) -> str | None:
    status = await run_booking_agent(db, llm, str(lead["_id"]), now=now)
    head = status.split(":")[0]
    return f"booking_{head}" if head in ("form_sent", "form_resent", "reminded", "escalated") else None




CALL_LIVE_WINDOW = timedelta(minutes=30)  # a call record still open this long after it was placed is treated as over


async def _quote_first_step(db, llm, lead: dict, now: datetime) -> tuple[str | None, bool]:
    """The quotation-first journey for a Qualified lead: (action taken, hold).

    Shortlist email -> the lead chooses a home -> quotation -> visit. Once a home is chosen the quotation agent
    quotes it. `hold` is true while that journey is waiting on someone (the lead's choice, or a person confirming
    the quotation), so the visit link must not jump the queue."""
    deal = await db.deals.find_one({"lead_id": lead["_id"], "stage": LeadStage.QUALIFIED.value})
    if not deal:
        return None, False
    if deal.get("confirmed_unit_id"):
        # The confirmation call is still going (the lead may be saying their visit time): wait. The selected-home email
        # goes out when the call ends, and the estimate must never get there first.
        live_call = await db.property_calls.find_one({"lead_id": lead["_id"], "status": "calling", "ended_at": None})
        if live_call and live_call.get("last_call_at"):
            started = live_call["last_call_at"] if live_call["last_call_at"].tzinfo else live_call["last_call_at"].replace(tzinfo=timezone.utc)
            if now < started + CALL_LIVE_WINDOW:
                return None, True
        acted = await _handle_quotation(db, llm, lead, now)
        waiting = await db.quotations.find_one({"deal_id": deal["_id"], "awaiting_confirmation": True})
        if (waiting and settings.estate360_quotation_auto_send_after_call and deal.get("confirmed_unit_source") == "call"
                and not waiting.get("human_approval_required")):
            # They chose on the call and the call is over: the negotiable quotation goes out now, no one needs to press.
            try:
                await release_quotation(db, str(waiting["_id"]), "Auto (after the call)", now=now)
                return "quotation_auto_sent", False
            except Exception:
                log.exception("Automatic send of quotation %s failed", waiting["_id"])
        return acted, bool(waiting)
    when = await shortlist_emailed_at(db, lead["_id"])
    return None, bool(when and now < when + timedelta(days=SELECTION_WAIT_DAYS))


STALL_DAYS = 7
_DEAL_STAGES = (
    LeadStage.QUALIFIED, LeadStage.SITE_VISIT_SCHEDULED, LeadStage.SITE_VISIT_COMPLETED,
    LeadStage.QUOTATION_SENT, LeadStage.QUOTATION_APPROVED, LeadStage.BOOKED,
)


async def _raise_stalled(db, lead: dict, deal: dict, now: datetime) -> None:
    from app.services.inbox.schemas import DecisionOption
    from app.services.inbox.service import raise_escalation

    stage = LeadStage(lead["customer_state"]["stage"])
    options = [DecisionOption(key="i_will_follow_up", label="I'll follow up myself", style="primary")]
    if stage != LeadStage.BOOKED:  # a booked deal cannot go back to Nurturing
        options.append(DecisionOption(key="nurture", label="Move to Nurturing", style="secondary"))
    options.append(DecisionOption(key="mark_lost", label="Mark as Lost", style="danger"))
    await raise_escalation(
        db,
        type="deal_stalled",
        title=f"{lead['name']}'s deal has gone quiet",
        reason=f"No activity for {STALL_DAYS} days while the lead is at {stage.value}. Decide what happens next.",
        options=options,
        dedupe_key=f"deal_stalled:{deal['_id']}:{now.isoformat()}",
        lead_id=str(lead["_id"]), ref_type="deal", ref_id=str(deal["_id"]), now=now,
    )


async def _track_stall(db, lead: dict, now: datetime) -> None:
    """Keep `deals.stalled_since` true to life: set once a deal has had no activity for a week,
    cleared when activity resumes. The first time it is set, a person is asked what to do (inbox
    item `deal_stalled`). Nothing is sent to the lead, so this does not count toward the action cap."""
    if LeadStage(lead["customer_state"]["stage"]) not in _DEAL_STAGES:
        return
    deal = await db.deals.find_one({"lead_id": lead["_id"], "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})
    if not deal:
        return
    last = lead["customer_state"].get("last_interaction_at") or lead.get("updated_at") or lead["created_at"]
    last = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
    idle = now - last >= timedelta(days=STALL_DAYS)
    if idle and not deal.get("stalled_since"):
        await db.deals.update_one({"_id": deal["_id"]}, {"$set": {"stalled_since": now}})
        await _raise_stalled(db, lead, deal, now)
    elif not idle and deal.get("stalled_since"):
        await db.deals.update_one({"_id": deal["_id"]}, {"$set": {"stalled_since": None}})


async def _handle_engagement(db, llm, lead: dict, now: datetime) -> str | None:
    status = await run_engagement_agent(db, llm, str(lead["_id"]), now=now)
    head = status.split(":")[0]
    return f"engagement_{head}" if head in ("nudged", "renudged", "nurtured", "escalated") else None


async def _process_lead(db, llm, lead: dict, now: datetime) -> str | None:
    """The single autonomous action for a lead this tick, or None."""
    stage = LeadStage(lead["customer_state"]["stage"])
    await _track_stall(db, lead, now)
    if stage in (LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED, LeadStage.CONTACTED):
        return await _handle_engagement(db, llm, lead, now)
    if stage == LeadStage.NURTURING:
        return await _handle_follow_up(db, llm, lead, now)
    if stage == LeadStage.QUALIFIED:
        # Attach matching inventory first; once the deal has units, ring the lead about them (when property calls
        # are on) and otherwise — or when calling is not possible — offer visit slots by link.
        matched = await _handle_match(db, llm, lead, now)
        if matched:
            return matched
        quoted, hold_for_journey = await _quote_first_step(db, llm, lead, now)
        if quoted:
            return quoted
        call = await _handle_property_call(db, lead, now)
        if call.action:
            return call.action
        if call.hold or hold_for_journey:
            return None
        return await _handle_visit(db, llm, lead, now) or await _handle_engagement(db, llm, lead, now)
    if stage == LeadStage.SITE_VISIT_SCHEDULED:
        return await _handle_visit(db, llm, lead, now)
    if stage == LeadStage.QUOTATION_SENT:
        # The quotation is out: offer the visit first (once), then keep the quotation moving.
        return await _handle_visit(db, llm, lead, now) or await _handle_quotation(db, llm, lead, now)
    if stage == LeadStage.SITE_VISIT_COMPLETED:
        return await _handle_quotation(db, llm, lead, now)
    if stage in (LeadStage.QUOTATION_APPROVED, LeadStage.BOOKED):
        return await _handle_booking(db, llm, lead, now)
    return await _handle_match(db, llm, lead, now)


async def run_tick(
    db: AsyncIOMotorDatabase,
    llm: LLMClient | None,
    *,
    source: str = "scheduler",
    ignore_switch: bool = False,
    now: datetime | None = None,
) -> TickSummary:
    if _tick_lock.locked():
        return TickSummary(ran=False, skipped_reason="a tick is already running", source=source)
    async with _tick_lock:
        if not ignore_switch and not await is_enabled(db):
            return TickSummary(ran=False, skipped_reason="autonomy is switched off", source=source)

        started = now or datetime.now(timezone.utc)
        cap = settings.estate360_scheduler_max_actions_per_tick
        actions: dict[str, int] = {}
        errors: list[str] = []
        examined = 0

        cursor = db.leads.find(
            {"customer_state.stage": {"$nin": [LeadStage.WON.value, LeadStage.LOST.value]}, "deleted_at": None}
        ).sort("updated_at", 1).limit(_MAX_LEADS_PER_TICK)
        leads = [d async for d in cursor]

        for lead in leads:
            if sum(actions.values()) >= cap:
                break
            examined += 1
            try:
                key = await _process_lead(db, llm, lead, started)
            except Exception as e:  # isolate: one bad lead must not stop the tick
                log.exception("Autonomy: lead %s failed", lead["_id"])
                errors.append(f"{lead.get('name', lead['_id'])}: {type(e).__name__}")
                continue
            if key:
                actions[key] = actions.get(key, 0) + 1

        finished = datetime.now(timezone.utc)
        summary = TickSummary(
            ran=True, source=source, examined=examined, actions=actions, errors=errors,
            started_at=started, finished_at=finished,
        )
        await db.system_settings.update_one(
            {"_id": _SETTINGS_ID}, {"$set": {"last_tick_at": finished, "last_examined": examined}}, upsert=True
        )
        # Quiet ticks aren't stored (there'd be one a minute); anything that acted, failed, or was manual is.
        if actions or errors or source == "manual":
            await db.scheduler_runs.insert_one(summary.model_dump())
        return summary


async def get_status(db: AsyncIOMotorDatabase) -> dict:
    doc = await db.system_settings.find_one({"_id": _SETTINGS_ID}) or {}
    last = await db.scheduler_runs.find_one({}, sort=[("started_at", -1)])
    return {
        "enabled": await is_enabled(db),
        "interval_seconds": settings.estate360_scheduler_interval_seconds,
        "max_actions_per_tick": settings.estate360_scheduler_max_actions_per_tick,
        "last_tick_at": doc.get("last_tick_at"),
        "last_examined": doc.get("last_examined"),
        "last_run": {k: last[k] for k in ("source", "examined", "actions", "errors", "started_at")} if last else None,
        "open_escalations": await db.escalations.count_documents({"status": "open"}),
    }


async def list_runs(db: AsyncIOMotorDatabase, limit: int = 20) -> list[dict]:
    cursor = db.scheduler_runs.find({}).sort("started_at", -1).limit(limit)
    return [{k: d[k] for k in ("source", "examined", "actions", "errors", "started_at", "finished_at")} async for d in cursor]


async def scheduler_loop(get_db, get_llm, interval_seconds: int) -> None:
    """Background loop started by the app. Sleeps first, so a restart never fires immediately."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await run_tick(get_db(), get_llm())
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Autonomy tick failed")
