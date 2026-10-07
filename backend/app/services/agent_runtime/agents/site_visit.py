"""Site Visit Agent Implementation.
Phase 12 — Conversational agent that manages site visit scheduling,
availability checking, and strict two-step confirmation booking.
"""
import asyncio
import logging
import re
from typing import Any, AsyncIterator

from app.services.agent_runtime.models import (
    AgentCapability,
    AgentDefinition,
    AgentRequest,
)
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
)
from app.services.site_visit.models import (
    SiteVisitRequest,
    SiteVisitStatus,
)
from app.services.site_visit.service import SiteVisitService, parse_site_visit_slot
from app.services.voice.intelligence import IntelligenceProvider
from app.services.voice.state import ConversationState

logger = logging.getLogger(__name__)


def is_negative_confirmation(text: str) -> bool:
    """Deterministically detects customer cancellation or rejection expressions."""
    if not text:
        return False
    cleaned = text.strip().lower()
    patterns = [
        r'\b(?:no|nope|cancel|cancelled|don\'t|dont|not now|wait|stop|change date|nevermind|no thanks)\b'
    ]
    return any(re.search(p, cleaned) for p in patterns)


def is_positive_confirmation(text: str) -> bool:
    """Deterministically detects explicit customer confirmation expressions."""
    if not text:
        return False
    cleaned = text.strip().lower()
    if is_negative_confirmation(cleaned):
        return False
    patterns = [
        r'\b(?:yes|yeah|yep|sure|ok|okay|confirm|confirmed|please book|go ahead|book it|proceed|absolutely|fine|sounds good|perfect|do it)\b'
    ]
    return any(re.search(p, cleaned) for p in patterns)


def extract_date_str(text: str) -> str | None:
    """Extracts date expressions such as days of week, tomorrow, today, or ISO dates."""
    if not text:
        return None
    cleaned = text.strip()
    
    # Relative terms
    rel_match = re.search(r'\b(tomorrow|day after tomorrow|today|this weekend|next week)\b', cleaned, re.IGNORECASE)
    if rel_match:
        return rel_match.group(1).title()

    # Day of week
    day_match = re.search(r'\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b', cleaned, re.IGNORECASE)
    if day_match:
        return day_match.group(1).title()

    # ISO or formatted date
    date_match = re.search(r'\b(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b', cleaned)
    if date_match:
        return date_match.group(1)

    # e.g., 15th October, 12th
    day_num_match = re.search(r'\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?))\b', cleaned, re.IGNORECASE)
    if day_num_match:
        return day_num_match.group(1)

    return None


def extract_time_str(text: str) -> str | None:
    """Extracts time expressions such as morning, afternoon, evening, or specific clock hours."""
    if not text:
        return None
    cleaned = text.strip()

    # Generic periods
    period_match = re.search(r'\b(morning|afternoon|evening|noon)\b', cleaned, re.IGNORECASE)
    if period_match:
        return period_match.group(1).lower()

    # Explicit time like 3 PM, 11:30 AM, 4:00, 11 AM
    time_match = re.search(r'\b(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\b', cleaned, re.IGNORECASE)
    if time_match:
        candidate = time_match.group(1).strip()
        # Avoid false positive with plain single digit if not followed by am/pm or in time context
        if re.search(r'[ap]m', candidate, re.IGNORECASE) or ":" in candidate:
            return candidate

    return None


class SiteVisitAgent:
    """Agent that schedules, checks availability, and books property site visits.
    CRITICAL: Never books without explicit two-step customer confirmation.
    """

    definition = AgentDefinition(
        agent_id="site_visit",
        name="Site Visit Agent",
        description="Schedules and confirms on-site property visits with deterministic availability checking.",
        capabilities=[AgentCapability.SCHEDULE_FOLLOW_UP],
        allowed_tools=["site_visit", "calendar"],
        supported_goals=["site_visit"],
    )

    def __init__(
        self,
        site_visit_service: SiteVisitService | None = None,
        provider: IntelligenceProvider | None = None,
    ):
        self._site_visit_service = site_visit_service or SiteVisitService()
        self._provider = provider

    def _extract_property_id(self, request: AgentRequest, state: ConversationState) -> str | None:
        """Resolves target property ID from state, metadata, recommendations, or utterance."""
        if state.selected_property_id:
            return state.selected_property_id

        meta = request.metadata or {}
        if meta.get("property_id"):
            return str(meta["property_id"])
        if meta.get("unit_id"):
            return str(meta["unit_id"])
        if meta.get("selected_property_id"):
            return str(meta["selected_property_id"])

        # Check recommendations from previous agent turn
        recs = meta.get("recommendations") or meta.get("properties")
        if recs and isinstance(recs, list) and len(recs) > 0:
            first = recs[0]
            if isinstance(first, dict):
                return first.get("unit_id") or first.get("project_name") or first.get("id")
            elif hasattr(first, "unit_id"):
                return first.unit_id

        return None

    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Executes site visit scheduling turn with explicit confirmation safety."""
        seq = 0
        try:
            state = request.conversation_state or ConversationState()
            utterance = (request.user_utterance or "").strip()

            # 1. Resolve property identifier
            property_id = self._extract_property_id(request, state)
            if property_id:
                state.selected_property_id = property_id
            else:
                property_id = "Estate360 Grandeur"  # default context if property was discussed
                state.selected_property_id = property_id

            # 2. Check if a confirmation is currently pending
            if state.site_visit_confirmation_pending:
                if is_negative_confirmation(utterance):
                    # User rejected/cancelled the pending booking
                    state.site_visit_status = SiteVisitStatus.CANCELLED.value
                    state.site_visit_confirmation_pending = False

                    spoken = "No problem. I have not booked the site visit. Let me know if you would like to pick another time or continue exploring properties."

                    yield AgentRuntimeEvent(
                        event_type=AgentRuntimeEventType.TEXT_DELTA,
                        text=spoken,
                        session_id=request.session_id,
                        sequence_number=seq,
                        is_final=False,
                    )
                    seq += 1

                    yield AgentRuntimeEvent(
                        event_type=AgentRuntimeEventType.FINAL,
                        text=spoken,
                        session_id=request.session_id,
                        payload={
                            "type": "SITE_VISIT_CANCELLED",
                            "status": "cancelled",
                        },
                        sequence_number=seq,
                        is_final=True,
                    )
                    return

                elif is_positive_confirmation(utterance):
                    # User explicitly confirmed -> Perform the booking!
                    book_req = SiteVisitRequest(
                        lead_id=request.lead_id or state.lead_id or "default_lead",
                        property_id=state.selected_property_id,
                        unit_id=state.selected_property_id,
                        preferred_date=state.site_visit_date,
                        preferred_time=state.site_visit_time,
                        is_confirmed=True,
                        customer_phone=request.metadata.get("phone"),
                        customer_name=request.metadata.get("name"),
                    )
                    booking_res = await self._site_visit_service.book(book_req)

                    state.site_visit_status = SiteVisitStatus.BOOKED.value
                    state.site_visit_confirmation_pending = False

                    slot_desc = f"{state.site_visit_date} {state.site_visit_time}".strip()
                    if booking_res.calendar_status == "calendar_pending":
                        spoken = f"I've submitted that visit for confirmation for {slot_desc}. We'll confirm the calendar shortly."
                    else:
                        spoken = f"Done. Your site visit has been booked for {slot_desc}."

                    yield AgentRuntimeEvent(
                        event_type=AgentRuntimeEventType.TEXT_DELTA,
                        text=spoken,
                        session_id=request.session_id,
                        sequence_number=seq,
                        is_final=False,
                    )
                    seq += 1

                    yield AgentRuntimeEvent(
                        event_type=AgentRuntimeEventType.FINAL,
                        text=spoken,
                        session_id=request.session_id,
                        payload={
                            "type": "SITE_VISIT_BOOKED",
                            "status": "booked",
                            "booking": booking_res.model_dump(),
                            "result": booking_res.model_dump(),
                        },
                        sequence_number=seq,
                        is_final=True,
                    )
                    return

            # 3. Extract date and time from user utterance
            extracted_date = extract_date_str(utterance) or request.metadata.get("preferred_date")
            extracted_time = extract_time_str(utterance) or request.metadata.get("preferred_time")

            if extracted_date:
                state.site_visit_date = extracted_date
            if extracted_time:
                state.site_visit_time = extracted_time

            # 4. Check for missing slot parameters
            if not state.site_visit_date:
                state.site_visit_status = "missing_date"
                spoken = "Sure. What day would you prefer for a site visit?"
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.TEXT_DELTA,
                    text=spoken,
                    session_id=request.session_id,
                    sequence_number=seq,
                    is_final=False,
                )
                seq += 1
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.FINAL,
                    text=spoken,
                    session_id=request.session_id,
                    payload={
                        "type": "SITE_VISIT_MISSING_INFO",
                        "missing": ["preferred_date"],
                    },
                    sequence_number=seq,
                    is_final=True,
                )
                return

            if not state.site_visit_time:
                state.site_visit_status = "missing_time"
                spoken = f"What time would you prefer for the visit on {state.site_visit_date}?"
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.TEXT_DELTA,
                    text=spoken,
                    session_id=request.session_id,
                    sequence_number=seq,
                    is_final=False,
                )
                seq += 1
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.FINAL,
                    text=spoken,
                    session_id=request.session_id,
                    payload={
                        "type": "SITE_VISIT_MISSING_INFO",
                        "missing": ["preferred_time"],
                    },
                    sequence_number=seq,
                    is_final=True,
                )
                return

            # 5. Check availability via service
            avail_req = SiteVisitRequest(
                lead_id=request.lead_id or state.lead_id or "default_lead",
                property_id=state.selected_property_id,
                unit_id=state.selected_property_id,
                preferred_date=state.site_visit_date,
                preferred_time=state.site_visit_time,
                is_confirmed=False,
            )
            avail = await self._site_visit_service.check_availability(avail_req)

            if not avail.available:
                state.site_visit_status = SiteVisitStatus.UNAVAILABLE.value
                state.site_visit_confirmation_pending = False
                slot_label = f"{state.site_visit_date} {state.site_visit_time}".strip()
                spoken = f"Unfortunately, {slot_label} is not available ({avail.reason}). Could you please suggest another time during office hours (09:00 AM to 09:00 PM)?"

                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.TEXT_DELTA,
                    text=spoken,
                    session_id=request.session_id,
                    sequence_number=seq,
                    is_final=False,
                )
                seq += 1

                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.FINAL,
                    text=spoken,
                    session_id=request.session_id,
                    payload={
                        "type": "SITE_VISIT_AVAILABILITY",
                        "available": False,
                        "reason": avail.reason,
                        "suggested_slots": avail.suggested_slots,
                    },
                    sequence_number=seq,
                    is_final=True,
                )
                return

            # 6. Slot is available -> REQUEST EXPLICIT CONFIRMATION (DO NOT BOOK YET)
            state.site_visit_confirmation_pending = True
            state.site_visit_status = SiteVisitStatus.PENDING_CONFIRMATION.value

            slot_label = f"{state.site_visit_date} {state.site_visit_time}".strip()
            spoken = f"{slot_label} is available. Would you like me to confirm the visit?"

            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.TEXT_DELTA,
                text=spoken,
                session_id=request.session_id,
                sequence_number=seq,
                is_final=False,
            )
            seq += 1

            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.FINAL,
                text=spoken,
                session_id=request.session_id,
                payload={
                    "type": "SITE_VISIT_CONFIRMATION_REQUIRED",
                    "available": True,
                    "slot": avail.slot.isoformat() if avail.slot else None,
                    "slot_str": avail.slot_str or slot_label,
                    "property_id": state.selected_property_id,
                },
                sequence_number=seq,
                is_final=True,
            )

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("SiteVisitAgent error: %s", e, exc_info=True)
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.ERROR,
                text=str(e),
                session_id=request.session_id,
                is_final=True,
                metadata={"error_type": type(e).__name__},
            )
