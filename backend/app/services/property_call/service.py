"""Property call — when to ring a lead, and what happened.

The journey is: shortlist email -> a call asking WHICH home the lead wants -> the choice is saved and shown ->
quotation -> site visit. After property matching a Qualified lead has been emailed their shortlist; right after
that the voice agent rings them, presents up to three of those homes and confirms their pick (the conversation
is in `session.py`). A lead who already tapped a home in the email is not rung: the choice is made.

Per lead a `property_calls` record tracks the attempts:
  calling   — we have rung (or will ring again); `attempts`, `last_call_at`, the outcome of the last call
  done      — the call settled things (a home was chosen, they asked for a person, not interested...)
  fallback  — gave up calling (3 attempts, or calling is not possible); the email link and, after a wait, the
              visit link take over

The scheduler is told whether to `hold` (do nothing else for this lead this tick — we are waiting for the
phone) or let the rest of the chain run.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.cadence import MAX_ATTEMPTS
from app.services.agent_runtime.qualified_email import send_qualified_email
from app.services.agent_runtime.schemas import MatchedUnit
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.governance.mock_registries import MOCK_DNC_REGISTRY
from app.services.governance.rules import check_calling_hours, check_consent, check_dnc
from app.services.lead.dedup import normalize_phone
from app.services.lead.schemas import LeadStage
from app.services.lead.service import get_lead
from app.services.property_call import plan
from app.services.property_call.session import PropertyCallSession
from app.services.voice import outbound

log = logging.getLogger(__name__)

PURPOSE = "property_call"
COLLECTION = "property_calls"
RETRY_AFTER = timedelta(hours=4)          # an unanswered confirmation call is tried again later the same day
RESULT_WAIT = timedelta(minutes=30)       # how long we wait for the last call's outcome before giving up on it
WAIT_FOR_PERSON = ("call_human_requested", "call_failed", "visit_not_scheduling", "visit_reviews_conflict", "visit_overdue")
SETTLED = {"selected", "human_requested", "not_interested", "opt_out"}   # the call dealt with the lead

PlaceCall = Callable[..., Awaitable[dict]]


@dataclass
class Step:
    action: str | None = None   # a summary key when something happened, else None
    hold: bool = False          # True: don't let other handlers act on this lead this tick


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _pilot_blocks(phone: str) -> bool:
    """With a live pilot on, only allow-listed numbers may ever be dialled."""
    if not settings.estate360_live_call_pilot:
        return False
    allowed = {normalize_phone(n.strip()) for n in settings.estate360_pilot_allowed_numbers.split(",") if n.strip()}
    return normalize_phone(phone) not in allowed


def _calling_problem(lead: dict, now: datetime) -> tuple[str, str] | None:
    """("never", why) when the lead can't be rung at all, ("later", why) when only the time is wrong."""
    phone = lead.get("phone")
    if not phone:
        return "never", "no phone number"
    if not check_consent("call", lead.get("consent", {})).result:
        return "never", "no call consent"
    if not check_dnc(phone, MOCK_DNC_REGISTRY).result:
        return "never", "on the Do-Not-Call list"
    if _pilot_blocks(phone):
        return "never", "not on the pilot allow-list"
    missing = [
        n for n, v in (
            ("account", settings.estate360_telephony_account_sid), ("token", settings.estate360_telephony_auth_token),
            ("from-number", settings.estate360_twilio_from_number), ("public url", settings.estate360_public_url),
        ) if not v
    ]
    if missing:
        return "never", "calling is not set up"
    if not check_calling_hours(now).result:
        return "later", "outside calling hours"
    return None


async def _open_deal(db: AsyncIOMotorDatabase, lead_oid: ObjectId) -> dict | None:
    return await db.deals.find_one({"lead_id": lead_oid, "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})


async def run_autonomous(
    db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None, place_call: PlaceCall | None = None
) -> Step:
    """One autonomous step for a Qualified lead that has matched properties."""
    if not settings.estate360_property_call_enabled:
        return Step()
    now = now or datetime.now(timezone.utc)
    place_call = place_call or outbound.place_ai_call
    lead = await get_lead(db, lead_id)
    if not lead or lead["customer_state"]["stage"] != LeadStage.QUALIFIED.value:
        return Step()
    deal = await _open_deal(db, lead["_id"])
    if not deal or not deal.get("units_of_interest"):
        return Step()  # property matching comes first

    req = await db.property_calls.find_one({"lead_id": lead["_id"], "deal_id": deal["_id"]})
    if req and req["status"] in ("done", "fallback"):
        return Step()
    if deal.get("confirmed_unit_id"):
        # The lead already chose a home (the email link): there is nothing left to ask them.
        if req:
            now_ = now
            await db.property_calls.update_one(
                {"_id": req["_id"]}, {"$set": {"status": "done", "outcome": "selected_by_email", "updated_at": now_}}
            )
        return Step()
    # Someone/something else is already dealing with this lead: a person was asked (they wanted a human, the call
    # broke down, or none of the times suited) or time options are out. Never start over around that.
    if await db.escalations.find_one({"lead_id": lead["_id"], "status": "open", "type": {"$in": list(WAIT_FOR_PERSON)}}):
        return Step(hold=bool(req))
    if await db.visit_invitations.find_one({"lead_id": lead["_id"], "status": "pending"}):
        return Step(hold=bool(req))

    problem = _calling_problem(lead, now)
    if problem and problem[0] == "never":
        if req:
            await _set_status(db, req, "fallback", why=problem[1], now=now)
            return Step("property_call_fallback")
        return Step()  # never started: the slot link goes out as before
    if problem:  # "later"
        return Step(hold=True)

    attempts = req["attempts"] if req else 0
    if req:
        last = _aware(req["last_call_at"])
        known = bool(req.get("outcome") or req.get("last_status")) or now >= last + RESULT_WAIT
        if attempts >= MAX_ATTEMPTS:
            if known:
                await _set_status(db, req, "fallback", why=f"{attempts} calls without a choice", now=now)
                return Step("property_call_fallback")
            return Step(hold=True)
        if now < last + RETRY_AFTER:
            return Step(hold=True)

    # Record the attempt first: the voice agent checks for it when the call connects.
    if req:
        await db.property_calls.update_one(
            {"_id": req["_id"]},
            {"$set": {"status": "calling", "last_call_at": now, "outcome": None, "last_status": None, "call_sid": None, "updated_at": now},
             "$inc": {"attempts": 1}},
        )
        req_id = req["_id"]
    else:
        req_id = (await db.property_calls.insert_one({
            "lead_id": lead["_id"], "deal_id": deal["_id"], "status": "calling", "attempts": 1,
            "last_call_at": now, "outcome": None, "last_status": None, "call_sid": None, "created_at": now, "updated_at": now,
        })).inserted_id

    if not (req and req.get("brochure_sent")):
        if await _send_brochure(db, lead, now):
            await db.property_calls.update_one({"_id": req_id}, {"$set": {"brochure_sent": True}})

    try:
        placed = await place_call(db, lead_id, actor="PropertyCall", purpose=PURPOSE, now=now)
    except (outbound.CallBlockedError, outbound.CallTooSoonError):
        await _undo_attempt(db, req_id, existed=bool(req))
        return Step(hold=True)
    except outbound.CallNotConfiguredError:
        await _undo_attempt(db, req_id, existed=bool(req))
        return Step()
    except outbound.CallPlacementError as e:
        log.warning("Property call to lead %s was not placed: %s", lead_id, e)
        await db.property_calls.update_one({"_id": req_id}, {"$set": {"last_status": "not_placed", "last_error": str(e)[:200]}})
        return Step("property_call_failed", hold=True)
    await db.property_calls.update_one({"_id": req_id}, {"$set": {"call_sid": placed.get("call_sid")}})
    return Step("property_call_placed", hold=True)


class ConfirmationCallError(outbound.CallPlacementError):
    """A person asked for the confirmation call now, and it cannot happen (and why)."""

    status, code = 409, "confirmation_call_not_possible"


async def ring_now(
    db: AsyncIOMotorDatabase, lead_id: str, *, actor: str = "Manual", now: datetime | None = None,
    place_call: PlaceCall | None = None,
) -> dict:
    """A person rings the lead about their shortlist right now (the lead page's button).

    The same record and the same guards as the automatic call - consent, DNC, hours, the pilot allow-list, Twilio set
    up - so the call lands in the confirm-the-choice conversation (an unrecorded call would reach the general agent).
    It does not wait for the retry gap and it does not use up the automatic attempts' limit."""
    now = now or datetime.now(timezone.utc)
    place_call = place_call or outbound.place_ai_call
    lead = await get_lead(db, lead_id)
    if not lead:
        raise ConfirmationCallError("Lead not found.")
    if lead["customer_state"]["stage"] != LeadStage.QUALIFIED.value:
        raise ConfirmationCallError("The confirmation call is for a Qualified lead who has been sent a shortlist.")
    deal = await _open_deal(db, lead["_id"])
    if not deal or not deal.get("units_of_interest"):
        raise ConfirmationCallError("There are no matched homes to ask about yet.")
    if deal.get("confirmed_unit_id"):
        raise ConfirmationCallError("The lead has already chosen a home, so there is nothing to confirm.")
    if problem := _calling_problem(lead, now):
        raise ConfirmationCallError(f"This lead can't be rung: {problem[1]}.")

    req = await db.property_calls.find_one({"lead_id": lead["_id"], "deal_id": deal["_id"]})
    fields = {"status": "calling", "last_call_at": now, "outcome": None, "last_status": None, "call_sid": None,
              "reason": None, "updated_at": now}
    if req:
        await db.property_calls.update_one({"_id": req["_id"]}, {"$set": fields, "$inc": {"attempts": 1}})
        req_id = req["_id"]
    else:
        req_id = (await db.property_calls.insert_one(
            {"lead_id": lead["_id"], "deal_id": deal["_id"], "attempts": 1, "created_at": now, **fields}
        )).inserted_id
    try:
        placed = await place_call(db, lead_id, actor=actor, purpose=PURPOSE, now=now)
    except outbound.CallPlacementError:
        await _undo_attempt(db, req_id, existed=bool(req))
        raise
    await db.property_calls.update_one({"_id": req_id}, {"$set": {"call_sid": placed.get("call_sid")}})
    return placed


async def _send_brochure(db: AsyncIOMotorDatabase, lead: dict, now: datetime) -> bool:
    """Deliver the deal's actual shortlist through the same once-per-deal email path."""
    try:
        deal = await _open_deal(db, lead["_id"])
        matches = []
        for uid in (deal or {}).get("units_of_interest", []):
            unit = await db.property_units.find_one({"_id": ObjectId(str(uid))})
            project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
            if not project or unit.get("availability_status", "Available") != "Available":
                continue
            matches.append(MatchedUnit(
                unit_id=str(unit["_id"]), project_name=project["name"], project_location=project["location"],
                configuration=unit["configuration"], base_price=unit["base_price"], match_score=0,
                match_reasons=["Shortlisted for your property enquiry"],
            ))
        if not matches:
            return False
        result = await send_qualified_email(db, str(lead["_id"]), matches=matches)
        return result in ("sent_matches", "skipped:already_sent")
    except Exception as e:  # blocked (no email consent) or send failure — never stop the call for this
        log.warning("Brochure not sent to lead %s: %s", lead["_id"], e)
        return False


async def _undo_attempt(db: AsyncIOMotorDatabase, req_id: ObjectId, *, existed: bool) -> None:
    if existed:
        await db.property_calls.update_one({"_id": req_id}, {"$inc": {"attempts": -1}})
    else:
        await db.property_calls.delete_one({"_id": req_id})


async def _set_status(db: AsyncIOMotorDatabase, req: dict, status: str, *, why: str | None = None, now: datetime | None = None) -> None:
    await db.property_calls.update_one(
        {"_id": req["_id"]}, {"$set": {"status": status, "reason": why, "updated_at": now or datetime.now(timezone.utc)}}
    )


# ---- while the call is on ------------------------------------------------------------------------------

async def build_session(db: AsyncIOMotorDatabase, lead_id: str) -> PropertyCallSession | None:
    """The conversation for a call just connected, or None when there is nothing to present (then the call
    falls back to the ordinary voice agent). Only a call we placed for this purpose gets one."""
    if not ObjectId.is_valid(lead_id or ""):
        return None
    lead_oid = ObjectId(lead_id)
    req = await db.property_calls.find_one({"lead_id": lead_oid, "status": "calling"})
    lead = await get_lead(db, lead_id)
    if not req or not lead or lead["customer_state"]["stage"] != LeadStage.QUALIFIED.value:
        return None
    deal = await _open_deal(db, lead_oid)
    if not deal:
        return None

    confirmed = str(deal.get("confirmed_unit_id") or "")
    ids = [str(u) for u in deal.get("units_of_interest") or []]
    if confirmed and confirmed in ids:
        ids = [confirmed] + [u for u in ids if u != confirmed]
    offers: list[plan.Offer] = []
    for uid in ids:
        if len(offers) >= max(1, settings.estate360_property_call_offers):
            break
        unit = await db.property_units.find_one({"_id": ObjectId(uid)}) if ObjectId.is_valid(uid) else None
        if not unit or unit.get("availability_status", "Available") != "Available":
            continue
        project = await db.property_projects.find_one({"_id": unit.get("project_id")}) or {}
        offers.append(plan.Offer(
            unit_id=uid, project=project.get("name") or "the project", location=project.get("location") or "",
            configuration=unit.get("configuration") or "home", price=float(unit.get("base_price") or 0),
            unit_number=unit.get("unit_number") or "", carpet_area=unit.get("carpet_area"),
        ))
    if not offers:
        return None
    selected_index = next((i for i, o in enumerate(offers) if o.unit_id == confirmed), None) if confirmed else None
    first_name = (lead.get("name") or "").split()[0] if lead.get("name") else None
    return PropertyCallSession(db, lead_id, str(deal["_id"]), first_name, offers, selected_index=selected_index)


async def record_call_end(db: AsyncIOMotorDatabase, lead_id: str, summary: dict, *, call_sid: str | None = None) -> None:
    """The call is over: remember how it went, so the scheduler knows whether to ring again."""
    if not ObjectId.is_valid(lead_id or ""):
        return
    result = summary.get("result")
    now = datetime.now(timezone.utc)
    sets = {"outcome": result, "last_summary": summary, "ended_at": now, "updated_at": now}
    if result in SETTLED:
        sets["status"] = "done"
    await db.property_calls.update_one({"lead_id": ObjectId(lead_id), "status": "calling"}, {"$set": sets})


async def record_call_status(db: AsyncIOMotorDatabase, lead_id: str | None, call_sid: str | None, status: str, detail: str = "") -> None:
    """Twilio's final word on a call we placed (no answer, busy, failed, or answered but over in seconds)."""
    query: dict = {"status": "calling"}
    if call_sid:
        query["call_sid"] = call_sid
    elif lead_id and ObjectId.is_valid(lead_id):
        query["lead_id"] = ObjectId(lead_id)
    else:
        return
    await db.property_calls.update_one(
        query, {"$set": {"last_status": status, "last_status_detail": detail[:200], "updated_at": datetime.now(timezone.utc)}}
    )


async def get_state(db: AsyncIOMotorDatabase, lead_id: str) -> dict | None:
    """For the lead page: how the property call is going."""
    if not ObjectId.is_valid(lead_id or ""):
        return None
    doc = await db.property_calls.find_one({"lead_id": ObjectId(lead_id)}, sort=[("created_at", -1)])
    if not doc:
        return None
    return {
        "status": doc["status"], "attempts": doc.get("attempts", 0), "max_attempts": MAX_ATTEMPTS,
        "outcome": doc.get("outcome"), "last_call_at": doc.get("last_call_at"), "reason": doc.get("reason"),
        "last_status": doc.get("last_status"), "retry_after_hours": int(RETRY_AFTER.total_seconds() // 3600),
        "selected_unit_id": (doc.get("last_summary") or {}).get("selected_unit_id"),
    }
