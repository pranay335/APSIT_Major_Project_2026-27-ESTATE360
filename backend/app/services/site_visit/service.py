"""Site Visit Service — Database_Design_V1.md §4.6, FR-VIS-001 through
FR-VIS-005. Booking is the Governance-gated action the Tool Registry
(Agent_Architecture_V1.md §4) calls `calendar.book_slot` — office hours
here is real (reuses check_calling_hours), not a simulated pass-through.
Booking and a successful (attended) visit both auto-advance the linked
Deal's stage — the same "system-created side effect, not a manual step"
discipline the Deal module itself already follows.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import DealStageUpdate
from app.services.deal.service import InvalidDealStageTransitionError, get_deal, get_or_create_deal, update_deal_stage
from app.services.governance.rules import check_calling_hours, IST
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.schemas import LeadStage
from app.services.lead.service import LeadNotFoundError, get_lead, recompute_scores
from app.services.site_visit.models import (
    ExplicitConfirmationRequiredError,
    SiteVisitAvailability,
    SiteVisitBookingResult,
    SiteVisitRequest,
    SiteVisitStatus,
    SiteVisitValidationError,
)
from app.core.timezone_utils import ensure_timezone_aware, to_utc
from app.services.site_visit.schemas import (
    LeadVisitFeedback,
    SiteHeadReview,
    SiteVisitOut,
    VisitEvaluationOut,
    VisitFeedback,
)


class SiteVisitNotFoundError(ValueError):
    """Raised when visit_id does not reference an existing SiteVisit."""


class MismatchedDealLeadError(ValueError):
    """Raised when the Deal referenced by a booking doesn't belong to the
    Lead the booking claims it's for."""


class SiteVisitBlockedByGovernanceError(ValueError):
    """Raised when a proposed visit time falls outside the permissible
    office-hours window — a hard block, mirroring how an out-of-hours
    call is blocked (there is no override path for either)."""


async def book_site_visit(
    db: AsyncIOMotorDatabase,
    *,
    lead_id: str,
    deal_id: str,
    unit_id: str | None,
    scheduled_at: datetime,
    assigned_agent_id: str = "system",
    proposed_by: str = "system",
) -> SiteVisitOut:
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    deal = await get_deal(db, deal_id)  # raises DealNotFoundError
    if deal.lead_id != lead_id:
        raise MismatchedDealLeadError(f"Deal {deal_id!r} does not belong to Lead {lead_id!r}")

    # GOVERNANCE_CHECK — office hours, per the Tool Registry's
    # calendar.book_slot gate. Real rule reuse, not a simulated check.
    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.SITE_VISIT_BOOKING,
            proposed_by=proposed_by,
            lead_id=lead_id,
            deal_id=deal_id,
            scheduled_at=scheduled_at,
        ),
    )
    if decision.decision == Decision.BLOCKED:
        reason = next((c.reason for c in decision.rules_checked if not c.result), "Outside office hours")
        raise SiteVisitBlockedByGovernanceError(reason)

    now = datetime.now(timezone.utc)
    doc = {
        "lead_id": ObjectId(lead_id),
        "deal_id": ObjectId(deal_id),
        "unit_id": ObjectId(unit_id) if unit_id else None,
        "scheduled_at": scheduled_at,
        "assigned_agent_id": assigned_agent_id,
        "attended": None,
        "feedback": None,
        "follow_up_action_triggered": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.site_visits.insert_one(doc)
    doc["_id"] = result.inserted_id

    # Booking a visit is what actually moves the Deal forward — not a
    # separate manual step the caller must remember to also do.
    await update_deal_stage(db, deal_id, DealStageUpdate(stage=LeadStage.SITE_VISIT_SCHEDULED, actor=proposed_by))

    return _to_out(doc)


async def get_site_visit(db: AsyncIOMotorDatabase, visit_id: str) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")
    return _to_out(doc)


async def list_site_visits(
    db: AsyncIOMotorDatabase,
    *,
    date_str: str | None = None,
    assigned_agent_id: str | None = None,
    lead_id: str | None = None,
) -> list[SiteVisitOut]:
    query: dict = {}
    if assigned_agent_id:
        query["assigned_agent_id"] = assigned_agent_id
    if lead_id:
        query["lead_id"] = ObjectId(lead_id)
    if date_str:
        day_start = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
        query["scheduled_at"] = {"$gte": day_start, "$lt": day_start + timedelta(days=1)}
    cursor = db.site_visits.find(query).sort("scheduled_at", 1)
    return [_to_out(doc) async for doc in cursor]


async def mark_attendance(db: AsyncIOMotorDatabase, visit_id: str, attended: bool) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")

    now = datetime.now(timezone.utc)
    await db.site_visits.update_one({"_id": doc["_id"]}, {"$set": {"attended": attended, "updated_at": now}})

    if attended:
        # A best-effort side effect: if the Deal has already moved past
        # SiteVisitScheduled (e.g. attendance logged twice), leave its
        # stage alone rather than erroring on a redundant call.
        try:
            await update_deal_stage(
                db, str(doc["deal_id"]), DealStageUpdate(stage=LeadStage.SITE_VISIT_COMPLETED, actor="system")
            )
        except InvalidDealStageTransitionError:
            pass
    # FR-VIS-005's "auto-triggers re-scheduling outreach" needs the
    # Follow-Up Agent and a scheduler, neither of which exists yet
    # (Agent_Architecture_V1.md §2) — follow_up_action_triggered is left
    # null on a no-show rather than claiming an action that didn't happen.

    # FR-LEAD-007 — a site visit outcome is one of the two named triggers
    # for recomputing Win Probability.
    await recompute_scores(db, str(doc["lead_id"]))

    updated = await db.site_visits.find_one({"_id": doc["_id"]})
    return _to_out(updated)


async def log_feedback(db: AsyncIOMotorDatabase, visit_id: str, feedback: VisitFeedback) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")
    now = datetime.now(timezone.utc)
    await db.site_visits.update_one(
        {"_id": ObjectId(visit_id)}, {"$set": {"feedback": feedback.model_dump(), "updated_at": now}}
    )
    # Interest level refines Win Probability beyond the stage-only base
    # rate — real signal captured directly from the visit, not guessed.
    await recompute_scores(db, str(doc["lead_id"]), feedback_interest_level=feedback.interest_level)
    updated = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    return _to_out(updated)


async def reschedule_site_visit(
    db: AsyncIOMotorDatabase, visit_id: str, new_scheduled_at: datetime, *, proposed_by: str = "system"
) -> SiteVisitOut:
    doc = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
    if not doc:
        raise SiteVisitNotFoundError(f"SiteVisit {visit_id!r} does not exist")

    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.SITE_VISIT_BOOKING,
            proposed_by=proposed_by,
            lead_id=str(doc["lead_id"]),
            deal_id=str(doc["deal_id"]),
            scheduled_at=new_scheduled_at,
        ),
    )
    if decision.decision == Decision.BLOCKED:
        reason = next((c.reason for c in decision.rules_checked if not c.result), "Outside office hours")
        raise SiteVisitBlockedByGovernanceError(reason)

    now = datetime.now(timezone.utc)
    await db.site_visits.update_one(
        {"_id": doc["_id"]},
        {"$set": {"scheduled_at": new_scheduled_at, "attended": None, "updated_at": now}},
    )
    updated = await db.site_visits.find_one({"_id": doc["_id"]})
    return _to_out(updated)


def _visit_status(doc: dict) -> str:
    if doc.get("evaluation"):
        return "completed"
    if doc.get("attended") is False:
        return "no_show"
    if doc.get("evaluation_draft"):
        return "needs_decision"
    if doc.get("site_head_review"):
        return "awaiting_lead"
    return "scheduled"


def _to_out(doc: dict) -> SiteVisitOut:
    return SiteVisitOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        deal_id=str(doc["deal_id"]),
        unit_id=str(doc["unit_id"]) if doc.get("unit_id") else None,
        scheduled_at=doc["scheduled_at"],
        assigned_agent_id=doc["assigned_agent_id"],
        attended=doc.get("attended"),
        feedback=VisitFeedback(**doc["feedback"]) if doc.get("feedback") else None,
        follow_up_action_triggered=doc.get("follow_up_action_triggered"),
        site_head_review=SiteHeadReview(**doc["site_head_review"]) if doc.get("site_head_review") else None,
        lead_feedback=LeadVisitFeedback(**doc["lead_feedback"]) if doc.get("lead_feedback") else None,
        feedback_requested_at=doc.get("feedback_requested_at"),
        evaluation=VisitEvaluationOut(**doc["evaluation"]) if doc.get("evaluation") else None,
        evaluation_draft=VisitEvaluationOut(**doc["evaluation_draft"]) if doc.get("evaluation_draft") else None,
        status=_visit_status(doc),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


# ─── Phase 12 Site Visit Service & Slot Parser ────────────────────────────────

import re
import uuid


def parse_site_visit_slot(
    date_str: str | None,
    time_str: str | None,
    base_dt: datetime | None = None,
) -> datetime | None:
    """Parses date and time strings into a deterministic timezone-aware datetime in IST."""
    if not date_str and not time_str:
        return None

    now_ist = (base_dt or datetime.now(timezone.utc)).astimezone(IST)
    combined = f"{date_str or ''} {time_str or ''}".strip().lower()

    # 1. Parse time component — search time_str first to avoid matching digits from date_str
    hour = 11  # default morning / business hour
    minute = 0
    time_target = (time_str or combined).strip().lower()

    if "afternoon" in time_target:
        hour = 15
        minute = 0
    elif "evening" in time_target:
        hour = 17
        minute = 0
    elif "morning" in time_target:
        hour = 10
        minute = 0
    else:
        time_match = re.search(r'\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b', time_target, re.IGNORECASE)
        if time_match:
            h = int(time_match.group(1))
            m = int(time_match.group(2)) if time_match.group(2) else 0
            meridiem = time_match.group(3).lower() if time_match.group(3) else None
            if meridiem == "pm" and h < 12:
                h += 12
            elif meridiem == "am" and h == 12:
                h = 0
            elif not meridiem:
                if 1 <= h <= 7:
                    h += 12
            hour = h
            minute = m

    # 2. Parse date component
    target_date = now_ist.date()
    if "tomorrow" in combined:
        target_date = now_ist.date() + timedelta(days=1)
    elif "day after tomorrow" in combined:
        target_date = now_ist.date() + timedelta(days=2)
    elif "today" in combined:
        target_date = now_ist.date()
    else:
        weekdays = {
            "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
            "friday": 4, "saturday": 5, "sunday": 6
        }
        found_wd = None
        for name, wd in weekdays.items():
            if name in combined:
                found_wd = wd
                break
        if found_wd is not None:
            days_ahead = (found_wd - now_ist.weekday()) % 7
            if days_ahead == 0 and hour <= now_ist.hour:
                days_ahead = 7
            target_date = now_ist.date() + timedelta(days=days_ahead)
        else:
            iso_match = re.search(r'\b(\d{4})-(\d{1,2})-(\d{1,2})\b', combined)
            if iso_match:
                target_date = datetime(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))).date()
            else:
                dmy_match = re.search(r'\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b', combined)
                if dmy_match:
                    target_date = datetime(int(dmy_match.group(3)), int(dmy_match.group(2)), int(dmy_match.group(1))).date()

    return datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=IST)


class SiteVisitService:
    """Framework-independent site visit service for Phase 12 & Phase 14.
    Enforces deterministic availability, office hours governance, explicit confirmation booking,
    and external calendar provider synchronization with compensation.
    """

    def __init__(
        self,
        db: AsyncIOMotorDatabase | None = None,
        calendar_provider: Any | None = None,
        job_dispatcher: Any | None = None,
        async_calendar: bool = False,
    ):
        self._db = db
        self._calendar_provider = calendar_provider
        self._job_dispatcher = job_dispatcher
        self._async_calendar = async_calendar
        self._in_memory_bookings: dict[str, SiteVisitBookingResult] = {}

    def _get_db(self) -> AsyncIOMotorDatabase | None:
        return self._db

    def get_calendar_provider(self) -> Any | None:
        return self._calendar_provider


    async def check_availability(self, request: SiteVisitRequest) -> SiteVisitAvailability:
        """Determines whether a requested slot is available, validating property, slot time, office hours,
        and external calendar provider.
        """
        if not (request.property_id or request.unit_id):
            return SiteVisitAvailability(
                available=False,
                reason="Property identifier (property_id or unit_id) is required to check availability.",
            )

        scheduled_dt = request.scheduled_at
        if scheduled_dt is None:
            if not request.preferred_date:
                return SiteVisitAvailability(available=False, reason="Preferred date is required.")
            if not request.preferred_time:
                return SiteVisitAvailability(available=False, reason="Preferred time is required.")
            scheduled_dt = parse_site_visit_slot(request.preferred_date, request.preferred_time)

        if scheduled_dt is None:
            return SiteVisitAvailability(
                available=False,
                reason=f"Could not parse requested slot date '{request.preferred_date}' and time '{request.preferred_time}'.",
            )

        from app.core.timezone_utils import ensure_timezone_aware
        scheduled_dt = ensure_timezone_aware(scheduled_dt)


        # GOVERNANCE CHECK: Permissible visiting hours (09:00 - 21:00 IST)
        calling_check = check_calling_hours(scheduled_dt)
        if not calling_check.result:
            return SiteVisitAvailability(
                available=False,
                slot=scheduled_dt,
                slot_str=scheduled_dt.strftime("%A, %d %B %Y at %I:%M %p"),
                reason=f"Outside permissible office visiting hours (09:00 - 21:00 IST): {calling_check.reason}",
                suggested_slots=["Tomorrow at 11:00 AM", "Tomorrow at 03:00 PM", "Tomorrow at 05:00 PM"],
            )

        # Slot conflict check if DB is connected
        db = self._get_db()
        if db is not None and request.lead_id and ObjectId.is_valid(request.lead_id):
            conflict = await db.site_visits.find_one({
                "lead_id": ObjectId(request.lead_id),
                "scheduled_at": {
                    "$gte": scheduled_dt - timedelta(minutes=45),
                    "$lte": scheduled_dt + timedelta(minutes=45),
                },
            })
            if conflict:
                return SiteVisitAvailability(
                    available=False,
                    slot=scheduled_dt,
                    slot_str=scheduled_dt.strftime("%A, %d %B %Y at %I:%M %p"),
                    reason="The requested time slot conflicts with an existing scheduled visit.",
                    suggested_slots=["Tomorrow at 11:00 AM", "Tomorrow at 03:00 PM"],
                )

        # Phase 14: Check external calendar provider availability if configured
        if self._calendar_provider is not None:
            from app.services.calendar.models import CalendarAvailability as CalAvail
            cal_check: CalAvail = await self._calendar_provider.check_availability(
                scheduled_at=scheduled_dt,
                duration_minutes=60,
                assigned_agent_id=request.assigned_agent_id,
            )
            if not cal_check.available:
                return SiteVisitAvailability(
                    available=False,
                    slot=scheduled_dt,
                    slot_str=scheduled_dt.strftime("%A, %d %B %Y at %I:%M %p"),
                    reason=cal_check.reason or "Slot unavailable on specialist's calendar.",
                    suggested_slots=cal_check.suggested_slots or ["Tomorrow at 11:00 AM", "Tomorrow at 03:00 PM"],
                )

        return SiteVisitAvailability(
            available=True,
            slot=scheduled_dt,
            slot_str=scheduled_dt.strftime("%A, %d %B %Y at %I:%M %p"),
            reason="Slot is available for booking.",
        )

    async def book(self, request: SiteVisitRequest) -> SiteVisitBookingResult:
        """Controlled, auditable, and idempotent booking operation.
        Strictly requires explicit customer confirmation. Synchronizes with external calendar provider.
        """
        if not request.is_confirmed:
            raise ExplicitConfirmationRequiredError(
                "Site visit cannot be booked without explicit customer confirmation."
            )

        if not request.lead_id:
            raise SiteVisitValidationError("lead_id is required to book a site visit.")

        target_unit = request.unit_id or request.property_id
        if not target_unit:
            raise SiteVisitValidationError("property_id or unit_id is required to book a site visit.")

        scheduled_at = request.scheduled_at
        if scheduled_at is None:
            scheduled_at = parse_site_visit_slot(request.preferred_date, request.preferred_time)

        db = self._get_db()
        in_mem_key = f"{request.lead_id}:{request.property_id or target_unit}:{scheduled_at.isoformat() if scheduled_at else ''}"
        if db is not None and ObjectId.is_valid(request.lead_id) and scheduled_at is not None:
            # Idempotency check FIRST before availability
            existing = await db.site_visits.find_one({
                "lead_id": ObjectId(request.lead_id),
                "scheduled_at": scheduled_at,
            })
            if existing:
                return SiteVisitBookingResult(
                    success=True,
                    visit_id=str(existing["_id"]),
                    lead_id=request.lead_id,
                    deal_id=str(existing.get("deal_id")),
                    property_id=request.property_id,
                    unit_id=str(existing.get("unit_id")),
                    scheduled_at=existing["scheduled_at"],
                    status=SiteVisitStatus.BOOKED.value,
                    message="Existing site visit retrieved (idempotent).",
                    metadata={"idempotent": True},
                )
        elif db is None and in_mem_key in self._in_memory_bookings:
            cached = self._in_memory_bookings[in_mem_key]
            return SiteVisitBookingResult(
                success=True,
                visit_id=cached.visit_id,
                lead_id=cached.lead_id,
                deal_id=cached.deal_id,
                property_id=cached.property_id,
                unit_id=cached.unit_id,
                scheduled_at=cached.scheduled_at,
                status=cached.status,
                message="Existing site visit retrieved (idempotent).",
                metadata={"idempotent": True, "in_memory": True, "calendar_event_id": cached.metadata.get("calendar_event_id")},
            )

        avail = await self.check_availability(request)
        if not avail.available:
            raise ValueError(f"Cannot book site visit: {avail.reason}")

        scheduled_at = avail.slot
        assert scheduled_at is not None

        # Phase 16 & 17: Check async calendar dispatch and dry-run mode
        from app.core.config import settings
        is_dry_run = getattr(settings, "estate360_voice_dry_run", False)

        use_async = (
            request.async_calendar
            if request.async_calendar is not None
            else self._async_calendar
        )

        calendar_event_id = None
        if is_dry_run:
            calendar_status = "dry_run_simulated"
            calendar_event_id = f"dryrun_calevt_{uuid.uuid4().hex[:10]}"
        elif not use_async:
            # Synchronous path (Phase 14 & 15 behavior)
            calendar_status = "calendar_confirmed"
            if self._calendar_provider is not None:
                from app.services.calendar.models import CalendarEventRequest
                from app.services.calendar.provider import generate_calendar_idempotency_key
                cal_key = generate_calendar_idempotency_key(
                    lead_id=request.lead_id,
                    property_id=request.property_id or target_unit,
                    scheduled_at=scheduled_at,
                )
                cal_res = await self._calendar_provider.create_event(
                    CalendarEventRequest(
                        lead_id=request.lead_id,
                        property_id=request.property_id,
                        unit_id=target_unit,
                        scheduled_at=scheduled_at,
                        assigned_agent_id=request.assigned_agent_id,
                        idempotency_key=cal_key,
                    )
                )
                if not cal_res.success:
                    raise RuntimeError(
                        f"External calendar booking failed: {cal_res.error or cal_res.message}. Booking aborted."
                    )
                calendar_event_id = cal_res.event_id
        else:
            calendar_status = "calendar_pending"

        if db is not None and ObjectId.is_valid(request.lead_id):
            deal_id = request.deal_id
            if not deal_id:
                deal = await get_or_create_deal(
                    db,
                    request.lead_id,
                    unit_ids=[target_unit] if ObjectId.is_valid(target_unit) else None,
                )
                deal_id = deal.id

            try:
                out = await book_site_visit(
                    db,
                    lead_id=request.lead_id,
                    deal_id=deal_id,
                    unit_id=target_unit if ObjectId.is_valid(target_unit) else None,
                    scheduled_at=scheduled_at,
                    assigned_agent_id=request.assigned_agent_id,
                    proposed_by=request.proposed_by,
                )
                update_fields = {"calendar_status": calendar_status}
                if calendar_event_id:
                    update_fields["calendar_event_id"] = calendar_event_id
                await db.site_visits.update_one(
                    {"_id": ObjectId(out.id)},
                    {"$set": update_fields},
                )
            except Exception as e:
                # Compensation: if MongoDB save fails but calendar event was created, cancel the calendar event
                if calendar_event_id and self._calendar_provider is not None:
                    try:
                        await self._calendar_provider.cancel_event(
                            calendar_event_id, reason="Database persistence failure compensation"
                        )
                    except Exception as comp_err:
                        pass
                raise

            job_id = None
            if not is_dry_run and use_async and self._calendar_provider is not None:
                from app.services.jobs.dispatcher import get_job_dispatcher
                from app.services.jobs.models import JobRequest, JobType
                dispatcher = self._job_dispatcher or get_job_dispatcher()
                cal_key = f"calendar_create:{request.lead_id}:{request.property_id or target_unit}:{to_utc(scheduled_at).isoformat()}"
                job_req = JobRequest(
                    job_type=JobType.CALENDAR_CREATE,
                    payload={
                        "visit_id": str(out.id),
                        "lead_id": request.lead_id,
                        "property_id": request.property_id,
                        "unit_id": target_unit,
                        "scheduled_at": scheduled_at.isoformat(),
                        "assigned_agent_id": request.assigned_agent_id,
                        "is_in_memory": False,
                    },
                    idempotency_key=cal_key,
                    max_retries=3,
                    lead_id=request.lead_id,
                )
                await dispatcher.dispatch(job_req, execute_inline=False)
                job_id = job_req.job_id

            msg = (
                "[DRY-RUN] Site visit reservation simulated without external calendar event."
                if is_dry_run
                else ("Site visit successfully booked." if not use_async else "Site visit reservation created; calendar sync pending.")
            )

            return SiteVisitBookingResult(
                success=True,
                visit_id=out.id,
                lead_id=out.lead_id,
                deal_id=out.deal_id,
                property_id=request.property_id,
                unit_id=out.unit_id,
                scheduled_at=out.scheduled_at,
                status=SiteVisitStatus.BOOKED.value,
                calendar_status=calendar_status,
                message=msg,
                metadata={
                    "idempotent": False,
                    "calendar_event_id": calendar_event_id,
                    "calendar_status": calendar_status,
                    "job_id": job_id,
                    "dry_run": is_dry_run,
                },
            )
        else:
            mock_id = f"visit_{uuid.uuid4().hex[:12]}"
            job_id = None
            if not is_dry_run and use_async and self._calendar_provider is not None:
                from app.services.jobs.dispatcher import get_job_dispatcher
                from app.services.jobs.models import JobRequest, JobType
                dispatcher = self._job_dispatcher or get_job_dispatcher()
                cal_key = f"calendar_create:{request.lead_id}:{request.property_id or target_unit}:{to_utc(scheduled_at).isoformat()}"
                job_req = JobRequest(
                    job_type=JobType.CALENDAR_CREATE,
                    payload={
                        "visit_id": mock_id,
                        "lead_id": request.lead_id,
                        "property_id": request.property_id,
                        "unit_id": target_unit,
                        "scheduled_at": scheduled_at.isoformat(),
                        "assigned_agent_id": request.assigned_agent_id,
                        "is_in_memory": True,
                    },
                    idempotency_key=cal_key,
                    max_retries=3,
                    lead_id=request.lead_id,
                )
                await dispatcher.dispatch(job_req, execute_inline=False)
                job_id = job_req.job_id

            msg = (
                "[DRY-RUN] Site visit reservation simulated (in-memory) without external calendar event."
                if is_dry_run
                else ("Site visit booked successfully (in-memory)." if not use_async else "Site visit reservation created; calendar sync pending.")
            )

            res = SiteVisitBookingResult(
                success=True,
                visit_id=mock_id,
                lead_id=request.lead_id,
                deal_id=request.deal_id or f"deal_{uuid.uuid4().hex[:8]}",
                property_id=request.property_id,
                unit_id=target_unit,
                scheduled_at=scheduled_at,
                status=SiteVisitStatus.BOOKED.value,
                calendar_status=calendar_status,
                message=msg,
                metadata={
                    "in_memory": True,
                    "calendar_event_id": calendar_event_id,
                    "calendar_status": calendar_status,
                    "job_id": job_id,
                    "dry_run": is_dry_run,
                },
            )
            self._in_memory_bookings[in_mem_key] = res
            self._in_memory_bookings[mock_id] = res
            return res

