"""Property call - the conversation itself.

The lead has been emailed their shortlist and is now rung to settle two things: WHICH home they want, and WHEN they
would like to visit it. This is a small, fully deterministic state machine (no language model):

    present the options (or, when they already tapped one in the email, read that choice back)
      -> they pick -> we repeat it -> they confirm            (the home is saved at once, through `select_unit`)
      -> "When would you like to visit?" -> a day and a time  (a day alone gets "what time?")
      -> we read it back, or offer the nearest free slot if theirs is taken -> they confirm
      -> goodbye, and the "you chose your home" email goes out.

The call never books the visit. The preferred time is kept on the deal; the visit is booked by the visit agent once
the estimate quotation has gone out, at that time if it is still free. If the lead gives no usable time they are sent
times to choose from instead.

It exposes `run(request)` yielding the same events as the general voice agent runtime, so the call loop can use it
unchanged.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import AsyncIterator

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.runtime import AgentRuntimeEvent, AgentRuntimeEventType
from app.services.agent_runtime.selection_email import send_selection_email
from app.services.deal.service import UnitSelectionError, select_unit, set_preferred_visit
from app.services.lead.lifecycle import set_lead_stage
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadStage
from app.services.lead.service import update_consent
from app.services.property_call import plan
from app.services.visit_agent.service import free_slots
from app.services.visit_agent.slots import label, nearest_free_slot
from app.services.voice.vocabulary import VisitPreference, parse_visit_preference, resolve_visit_preference

log = logging.getLogger(__name__)

ACTOR = "VoiceAgent"
MAX_UNCLEAR = 3
MAX_VISIT_UNCLEAR = 5      # a day and time is harder to hear than a number: be more patient before giving up

CHOOSE, CONFIRM, WHEN, WHEN_TIME, WHEN_CONFIRM, DONE, CLOSED = (
    "choose", "confirm", "when", "when_time", "when_confirm", "done", "closed",
)


@dataclass
class Reply:
    text: str
    payload: dict | None = None
    transfer: dict | None = None


class PropertyCallSession:
    def __init__(
        self,
        db: AsyncIOMotorDatabase,
        lead_id: str,
        deal_id: str,
        first_name: str | None,
        offers: list[plan.Offer],
        *,
        selected_index: int | None = None,
    ):
        self.db = db
        self.lead_id = lead_id
        self.deal_id = deal_id
        self.first_name = first_name
        self.offers = list(offers)
        # `selected_index`: the lead already chose a home (email link); the call then just confirms it.
        self.pending_index = selected_index
        self.step = CONFIRM if selected_index is not None else CHOOSE
        self.unclear = 0
        self.rejections = 0                 # times they said no to a proposed visit time
        self.result: str | None = None
        self.selected_unit_id: str | None = None
        self.chosen_offer: plan.Offer | None = None
        self.pending_day = None            # a day they gave without a time
        self.proposed: datetime | None = None   # the free slot we offered and are waiting for a yes on
        self.visit_at: datetime | None = None   # the visit time they agreed (UTC)
        self._emailed = False
        self._closed = False

    # ---- what the agent says first -----------------------------------------------------------------

    def disclosure(self) -> str:
        return plan.disclosure_text(self.first_name)

    async def opening(self) -> str:
        """The pitch that follows the disclosure."""
        if self.step == CONFIRM and self.pending_index is not None:
            return plan.already_chosen_text(self.offers[self.pending_index])
        return plan.options_text(self.offers)

    # ---- the turn loop, in the shape the call handler already consumes -----------------------------

    async def run(self, request) -> AsyncIterator[AgentRuntimeEvent]:
        sid = getattr(request, "session_id", None)
        try:
            reply = await self._step(getattr(request, "user_utterance", "") or "")
        except Exception:
            log.exception("Property call turn failed for lead %s", self.lead_id)
            reply = Reply("Sorry, I'm having a technical problem. I'll send the details by message instead. Goodbye.")
            self.result = self.result or "error"
            self.step = CLOSED
        yield AgentRuntimeEvent(event_type=AgentRuntimeEventType.TEXT_DELTA, text=reply.text, session_id=sid, sequence_number=0)
        if reply.transfer:
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.TRANSFER_REQUEST, session_id=sid, payload=reply.transfer, sequence_number=1
            )
        yield AgentRuntimeEvent(
            event_type=AgentRuntimeEventType.FINAL, text=reply.text, session_id=sid, is_final=True, sequence_number=2,
            payload=reply.payload or {"type": "PROPERTY_CALL_TURN", "step": self.step, "result": self.result},
        )

    # ---- the state machine ------------------------------------------------------------------------

    async def _step(self, text: str) -> Reply:
        if plan.wants_stop(text):
            return await self._opt_out()
        if plan.wants_human(text):
            self.step = CLOSED
            self.result = self.result or "human_requested"
            return Reply(
                "Of course. I'll ask a colleague to call you back shortly. Thank you for your time.",
                transfer={"reason": "caller_requested_human", "priority": "normal"},
            )
        if self.step == DONE and self.selected_unit_id and self.visit_at is None and (late := await self._late_visit(text)):
            return late
        if self.step in (DONE, CLOSED):
            return Reply("Thank you for your time. Goodbye!")
        if plan.not_interested(text) and self.step == CHOOSE:
            return await self._not_interested()
        if plan.is_busy(text):
            return await self._busy()
        if plan.wants_repeat(text):
            return Reply(self._current_prompt())
        if self.step == CHOOSE:
            return await self._choose(text)
        if self.step == CONFIRM:
            return await self._confirm(text)
        if self.step == WHEN:
            return await self._when(text)
        if self.step == WHEN_TIME:
            return await self._when_time(text)
        return await self._when_confirm(text)

    def _current_prompt(self) -> str:
        if self.step == CONFIRM and self.pending_index is not None:
            return plan.confirm_text(self.offers[self.pending_index])
        if self.step == WHEN:
            return plan.visit_not_understood_text()
        if self.step == WHEN_TIME and self.pending_day is not None:
            return plan.ask_visit_time_text(self.pending_day.strftime("%A %d %B"))
        if self.step == WHEN_CONFIRM and self.proposed is not None:
            return plan.visit_confirm_text(label(self.proposed))
        return plan.options_text(self.offers)

    def _not_understood(self, retry_text: str) -> Reply:
        self.unclear += 1
        if self.unclear >= MAX_UNCLEAR:
            self.step = CLOSED
            self.result = self.result or "unclear"
            return Reply("I'm having trouble catching that. I'll send you the details by message instead. Thank you, goodbye.")
        return Reply(retry_text)

    # ---- which home ---------------------------------------------------------------------------------

    async def _choose(self, text: str) -> Reply:
        idx = plan.parse_choice(text, self.offers)
        if idx is None:
            if len(self.offers) == 1 and plan.is_yes(text):
                return await self._commit_home(0)   # the one question asked was "shall we go ahead with it?"
            if len(self.offers) == 1 and plan.is_no(text):
                return await self._not_interested()
            hint = (
                "Sorry, which one would you like to go ahead with? You can say the first, the second, or the third."
                if len(self.offers) > 1 else "Sorry, would you like to go ahead with it? Please say yes or no."
            )
            return self._not_understood(hint)
        # Read the pick back before saving it: one wrong word on a phone line should not choose the wrong home.
        self.pending_index, self.step, self.unclear = idx, CONFIRM, 0
        return Reply(plan.confirm_text(self.offers[idx]))

    async def _confirm(self, text: str) -> Reply:
        if self.pending_index is None:
            self.step = CHOOSE
            return Reply(plan.options_text(self.offers))
        if plan.is_yes(text):
            return await self._commit_home(self.pending_index)
        if plan.is_no(text):
            self.pending_index, self.step, self.unclear = None, CHOOSE, 0
            return Reply("No problem. " + plan.options_text(self.offers))
        return self._not_understood(f"Sorry, shall I go ahead with {plan.describe(self.offers[self.pending_index])}? Please say yes or no.")

    async def _commit_home(self, idx: int) -> Reply:
        """Save the home the way the email link does (same writer). The email about it waits for the end of the call."""
        offer = self.offers[idx]
        try:
            await select_unit(self.db, self.deal_id, offer.unit_id, actor=ACTOR)
        except UnitSelectionError:
            self.offers.pop(idx)
            self.pending_index, self.step = None, CHOOSE
            if not self.offers:
                self.result, self.step = "no_slots", CLOSED
                return Reply("Sorry, those homes were just taken. Our team will message you with other options. Goodbye.")
            return Reply("Sorry, that one has just been taken. " + plan.options_text(self.offers))
        self.selected_unit_id, self.chosen_offer = offer.unit_id, offer
        self.result = "selected"          # a hang-up from here on still keeps the home
        self.step, self.unclear = WHEN, 0
        return Reply(plan.ask_visit_when_text(offer))

    # ---- when to visit ------------------------------------------------------------------------------

    async def _when(self, text: str) -> Reply:
        if plan.no_preference(text):
            return await self._finish(None)
        now = datetime.now(timezone.utc)
        pref = parse_visit_preference(text, now)
        if pref.empty:
            return self._not_understood_visit()
        if pref.at is None:                                   # a day without a time
            self.pending_day, self.step, self.unclear = pref.day, WHEN_TIME, 0
            return Reply(plan.ask_visit_time_text(pref.day.strftime("%A %d %B")))
        return await self._propose(resolve_visit_preference(pref, now))

    async def _when_time(self, text: str) -> Reply:
        now = datetime.now(timezone.utc)
        pref = parse_visit_preference(text, now)
        if pref.at is None:
            return self._not_understood_visit(time_only=True)
        return await self._propose(resolve_visit_preference(VisitPreference(day=self.pending_day, at=pref.at), now))

    async def _late_visit(self, text: str) -> Reply | None:
        """The agent had given up on the time, then the caller said it (speech arrives late or in pieces). Keep it
        if it is a full day and time, and re-send the chosen-home email so it carries the time."""
        now = datetime.now(timezone.utc)
        pref = parse_visit_preference(text, now)
        wanted = resolve_visit_preference(pref, now) if pref.at is not None else None
        if wanted is None:
            return None
        slot, _ = nearest_free_slot(await free_slots(self.db, now), wanted)
        if slot is None:
            return None
        self.visit_at = slot
        await set_preferred_visit(self.db, self.deal_id, slot, label(slot), source="call")
        try:
            await send_selection_email(self.db, self.lead_id, self.deal_id, self.selected_unit_id, force=True)
        except Exception:
            log.exception("Selection email for lead %s failed after a late visit time", self.lead_id)
        return Reply(f"Got it, I've noted {label(slot)} for your visit. Thank you, goodbye!")

    def _not_understood_visit(self, *, time_only: bool = False) -> Reply:
        self.unclear += 1
        if self.unclear >= MAX_VISIT_UNCLEAR:
            return self._give_up_on_time()
        if time_only and self.pending_day is not None:
            return Reply(plan.ask_visit_time_text(self.pending_day.strftime("%A %d %B")))
        return Reply(plan.visit_not_understood_text())

    def _give_up_on_time(self) -> Reply:
        """Three tries and no usable time: they will be sent times to choose from. The home is already saved."""
        self.step = DONE
        return Reply(plan.done_without_visit_text(self.chosen_offer))

    async def _propose(self, wanted: datetime | None) -> Reply:
        """Check their time against the real free slots: read it back if it is free, else offer the nearest."""
        if wanted is None:
            return self._not_understood_visit()
        free = await free_slots(self.db, datetime.now(timezone.utc))
        slot, close = nearest_free_slot(free, wanted)
        if slot is None:
            return await self._finish(None)       # nothing free to offer: the team will send times
        self.proposed, self.step, self.unclear = slot, WHEN_CONFIRM, 0
        return Reply(plan.visit_confirm_text(label(slot)) if close else plan.visit_unavailable_text(label(slot)))

    async def _when_confirm(self, text: str) -> Reply:
        if self.proposed is None:
            self.step = WHEN
            return Reply(plan.visit_not_understood_text())
        if plan.is_yes(text):
            return await self._finish(self.proposed)
        if plan.is_no(text):
            self.proposed, self.step = None, WHEN
            self.rejections += 1          # not reset by a new proposal, so three noes in a row do end it
            if self.rejections >= MAX_UNCLEAR:
                return self._give_up_on_time()
            return Reply(plan.visit_retry_text())
        return self._not_understood(f"Sorry, shall I note {label(self.proposed)} for your visit? Please say yes or no.")

    async def _finish(self, slot: datetime | None) -> Reply:
        """Keep the preferred visit time (when there is one) and say goodbye; the emails follow."""
        offer = self.chosen_offer
        if slot is not None:
            self.visit_at = slot
            await set_preferred_visit(self.db, self.deal_id, slot, label(slot), source="call")
        self.step = DONE
        await self._send_selection_email()
        text = plan.done_with_visit_text(offer, label(slot)) if slot is not None else plan.done_without_visit_text(offer)
        return Reply(text, payload={
            "type": "PROPERTY_SELECTED", "unit_id": offer.unit_id, "project": offer.project,
            "preferred_visit": slot.isoformat() if slot else None,
        })

    async def _send_selection_email(self) -> None:
        """The 'you chose your home' email, once, when the conversation is over (best-effort: a mail problem never
        undoes the choice). It mentions the visit time they asked for."""
        if self._emailed or not self.selected_unit_id:
            return
        self._emailed = True
        try:
            await send_selection_email(self.db, self.lead_id, self.deal_id, self.selected_unit_id)
        except Exception:
            log.exception("Selection email for lead %s failed after a call", self.lead_id)

    # ---- the ways out -------------------------------------------------------------------------------

    async def _busy(self) -> Reply:
        self.step = CLOSED
        if self.selected_unit_id:   # they already chose: keep it, and send them visit times to pick from
            return Reply("Sure, no problem. I've noted your home, and we'll email you visit times to choose from. Thank you, goodbye.")
        self.result = "busy"
        return Reply("Sure, no problem. I'll try you again another time. Thank you, goodbye.")

    async def _opt_out(self) -> Reply:
        self.result, self.step = "opt_out", CLOSED
        try:
            await update_consent(self.db, self.lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=False, method="voice_call"))
            await set_lead_stage(self.db, self.lead_id, LeadStage.LOST, reason="Asked not to be called (property call)", actor=ACTOR)
        except Exception:
            log.exception("Could not record the opt-out for lead %s", self.lead_id)
        return Reply("Understood. We won't call you again, and I'm sorry for the interruption. Goodbye.")

    async def _not_interested(self) -> Reply:
        self.result, self.step = "not_interested", CLOSED
        try:
            await set_lead_stage(self.db, self.lead_id, LeadStage.NURTURING, reason="Not interested after a property call", actor=ACTOR)
        except Exception:
            log.exception("Could not move lead %s to Nurturing", self.lead_id)
        return Reply("No problem at all. Thank you for your time, and we'll stay in touch. Goodbye.")

    # ---- housekeeping -------------------------------------------------------------------------------

    async def close(self) -> dict:
        """Call ended (hang-up or finished). Idempotent. A home chosen is kept and its email goes out even if they
        hung up before saying a visit time. Returns the summary stored on the call record."""
        if not self._closed:
            self._closed = True
            if self.result is None:
                self.result = "hung_up"
            await self._send_selection_email()
        return self.summary()

    def summary(self) -> dict:
        return {
            "result": self.result,
            "step": self.step,
            "selected_unit_id": self.selected_unit_id,
            "preferred_visit": self.visit_at.isoformat() if self.visit_at else None,
            "offers": [o.unit_id for o in self.offers],
        }
