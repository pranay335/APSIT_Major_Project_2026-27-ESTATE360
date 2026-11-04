"""Property call — the conversation itself.

The lead has been emailed their shortlist and is now rung to say WHICH home they want. This is a small, fully
deterministic state machine (no language model): present the options (or, when they already tapped one in the
email, read that choice back) -> they pick -> we repeat it -> they confirm -> the choice is saved exactly as the
email link saves it, and the same "you chose your home" email goes out.

It does not book a visit. The quotation follows from the choice, and the visit is offered once the quotation has
gone out; the call only settles which home all of that is about.

It exposes `run(request)` yielding the same events as the general voice agent runtime, so the call loop can
use it unchanged.
"""
import logging
from dataclasses import dataclass
from typing import AsyncIterator

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.runtime import AgentRuntimeEvent, AgentRuntimeEventType
from app.services.agent_runtime.selection_email import send_selection_email
from app.services.deal.service import UnitSelectionError, select_unit
from app.services.lead.lifecycle import set_lead_stage
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadStage
from app.services.lead.service import update_consent
from app.services.property_call import plan

log = logging.getLogger(__name__)

ACTOR = "VoiceAgent"
MAX_UNCLEAR = 3

CHOOSE, CONFIRM, DONE, CLOSED = "choose", "confirm", "done", "closed"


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
        self.result: str | None = None
        self.selected_unit_id: str | None = None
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
            self.result, self.step = "human_requested", CLOSED
            return Reply(
                "Of course. I'll ask a colleague to call you back shortly. Thank you for your time.",
                transfer={"reason": "caller_requested_human", "priority": "normal"},
            )
        if self.step in (DONE, CLOSED):
            return Reply("Thank you for your time. Goodbye!")
        if plan.not_interested(text) and self.step == CHOOSE:
            return await self._not_interested()
        if plan.is_busy(text):
            self.result, self.step = "busy", CLOSED
            return Reply("Sure, no problem. I'll try you again another time. Thank you, goodbye.")
        if plan.wants_repeat(text):
            return Reply(self._current_prompt())
        if self.step == CHOOSE:
            return await self._choose(text)
        return await self._confirm(text)

    def _current_prompt(self) -> str:
        if self.step == CONFIRM and self.pending_index is not None:
            return plan.confirm_text(self.offers[self.pending_index])
        return plan.options_text(self.offers)

    def _not_understood(self, retry_text: str) -> Reply:
        self.unclear += 1
        if self.unclear >= MAX_UNCLEAR:
            self.result, self.step = "unclear", CLOSED
            return Reply("I'm having trouble catching that. I'll send you the details by message instead. Thank you, goodbye.")
        return Reply(retry_text)

    async def _choose(self, text: str) -> Reply:
        idx = plan.parse_choice(text, self.offers)
        if idx is None:
            if len(self.offers) == 1 and plan.is_yes(text):
                return await self._commit(0)        # the one question asked was "shall we go ahead with it?"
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
            return await self._commit(self.pending_index)
        if plan.is_no(text):
            self.pending_index, self.step, self.unclear = None, CHOOSE, 0
            return Reply("No problem. " + plan.options_text(self.offers))
        return self._not_understood(f"Sorry, shall I go ahead with {plan.describe(self.offers[self.pending_index])}? Please say yes or no.")

    async def _commit(self, idx: int) -> Reply:
        """Save the choice the way the email link does (same writer, same email), then finish."""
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
        try:  # the written record of the choice must never undo the choice (best-effort, sent once per home)
            await send_selection_email(self.db, self.lead_id, self.deal_id, offer.unit_id)
        except Exception:
            log.exception("Selection email for lead %s failed after a call", self.lead_id)
        self.selected_unit_id, self.result, self.step = offer.unit_id, "selected", DONE
        return Reply(
            plan.selected_text(offer),
            payload={"type": "PROPERTY_SELECTED", "unit_id": offer.unit_id, "project": offer.project},
        )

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
        """Call ended (hang-up or finished). Idempotent. Returns the summary stored on the call record."""
        if not self._closed:
            self._closed = True
            if self.result is None:
                self.result = "hung_up"
        return self.summary()

    def summary(self) -> dict:
        return {
            "result": self.result,
            "step": self.step,
            "selected_unit_id": self.selected_unit_id,
            "offers": [o.unit_id for o in self.offers],
        }
