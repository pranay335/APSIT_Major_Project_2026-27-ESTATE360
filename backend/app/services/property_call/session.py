"""Property call — the conversation itself.

The lead has been rung about their matched properties. This is a small, fully deterministic state machine
(no language model): present the options → they pick one → offer three real visit times → they pick one →
confirm → book. It speaks only text built from the database, understands the answers with the rules in
`plan.py`, and makes the same governed bookings the slot link makes.

It exposes `run(request)` yielding the same events as the general voice agent runtime, so the call loop can
use it unchanged.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import AsyncIterator

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.runtime import AgentRuntimeEvent, AgentRuntimeEventType
from app.services.deal.service import UnitSelectionError, select_unit
from app.services.lead.lifecycle import set_lead_stage
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadStage
from app.services.lead.service import update_consent
from app.services.property_call import plan
from app.services.visit_agent.service import (
    VisitAgentError,
    book_from_invitation,
    create_invitation,
    decline_invitation,
)
from app.services.visit_agent.slots import label

log = logging.getLogger(__name__)

ACTOR = "VoiceAgent"
MAX_UNCLEAR = 3

CHOOSE, SLOT, CONFIRM, DONE, CLOSED = "choose", "slot", "confirm", "done", "closed"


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
        self.selected_index = selected_index
        self.step = SLOT if selected_index is not None else CHOOSE
        self.invitation: dict | None = None
        self.slots: list[datetime] = []
        self.chosen: datetime | None = None
        self.unclear = 0
        self.result: str | None = None
        self.visit_id: str | None = None
        self.selected_unit_id: str | None = self.offers[selected_index].unit_id if selected_index is not None else None
        self._closed = False

    # ---- what the agent says first -----------------------------------------------------------------

    def disclosure(self) -> str:
        return plan.disclosure_text(self.first_name)

    async def opening(self) -> str:
        """The pitch that follows the disclosure. If the lead already picked a flat on an earlier call, go
        straight to choosing a time for it."""
        if self.selected_index is not None:
            line = await self._offer_slots()
            if line:
                return f"You liked {plan.describe(self.offers[self.selected_index])} earlier. {line}"
            self.selected_index, self.selected_unit_id, self.step = None, None, CHOOSE  # nothing free: pitch them all again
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
            await self._release_invitation()
            return Reply("Sure, no problem. I'll try you again another time. Thank you, goodbye.")
        if plan.wants_repeat(text):
            return Reply(self._current_prompt())
        if self.step == CHOOSE:
            return await self._choose(text)
        if self.step == SLOT:
            return await self._pick_slot(text)
        return await self._confirm(text)

    def _current_prompt(self) -> str:
        if self.step == CHOOSE:
            return plan.options_text(self.offers)
        if self.step == SLOT:
            return plan.slots_text(self.slots)
        if self.step == CONFIRM and self.chosen:
            return f"{label(self.chosen)}. Shall I confirm that visit for you?"
        return "Thank you."

    def _not_understood(self, retry_text: str) -> Reply:
        self.unclear += 1
        if self.unclear >= MAX_UNCLEAR:
            self.result, self.step = "unclear", CLOSED
            return Reply("I'm having trouble catching that. I'll send you the details by message instead. Thank you, goodbye.")
        return Reply(retry_text)

    async def _choose(self, text: str) -> Reply:
        idx = plan.parse_choice(text, self.offers)
        if idx is None:
            hint = "Sorry, which one would you like to visit? You can say the first, the second, or the third." if len(self.offers) > 1 \
                else "Sorry, would you like to visit it? Please say yes or no."
            if len(self.offers) == 1 and plan.is_yes(text):
                idx = 0
            elif len(self.offers) == 1 and plan.is_no(text):
                return await self._not_interested()
            else:
                return self._not_understood(hint)
        offer = self.offers[idx]
        try:
            await select_unit(self.db, self.deal_id, offer.unit_id, actor=ACTOR)
        except UnitSelectionError:
            self.offers.pop(idx)
            if not self.offers:
                self.result, self.step = "no_slots", CLOSED
                return Reply("Sorry, those homes were just taken. Our team will message you with other options. Goodbye.")
            return Reply("Sorry, that one has just been taken. " + plan.options_text(self.offers))
        self.selected_index, self.selected_unit_id, self.unclear = idx, offer.unit_id, 0
        slots_line = await self._offer_slots()
        if slots_line is None:
            self.result, self.step = "no_slots", CLOSED
            return Reply(f"Great choice, {offer.project}. I couldn't find a free time right now, so our team will message you shortly. Thank you, goodbye.")
        return Reply(f"Great choice, {offer.project}. {slots_line}")

    async def _offer_slots(self) -> str | None:
        """Offer three real free times (the same ones the slot link would). None when there are none."""
        await self._release_invitation()
        inv = await create_invitation(self.db, self.lead_id, attempt=1, now=datetime.now(timezone.utc))
        if not inv:
            return None
        self.invitation, self.slots, self.step, self.unclear = inv, list(inv["slots"]), SLOT, 0
        return plan.slots_text(self.slots)

    async def _pick_slot(self, text: str) -> Reply:
        if plan.none_fit(text):
            inv_id = str(self.invitation["_id"]) if self.invitation else None
            if inv_id:
                try:
                    await decline_invitation(self.db, inv_id)
                except Exception:
                    log.exception("Could not record that no offered time suits lead %s", self.lead_id)
            self.invitation = None
            self.result, self.step = "none_fit", CLOSED
            return Reply("No problem. I'll ask my colleague to find a time that suits you and message you. Thank you, goodbye.")
        idx = plan.parse_slot_choice(text, self.slots)
        if idx is None:
            return self._not_understood("Sorry, which time suits you? " + plan.slots_text(self.slots))
        self.chosen, self.step, self.unclear = self.slots[idx], CONFIRM, 0
        return Reply(f"{label(self.chosen)}. Shall I confirm that visit for you?")

    async def _confirm(self, text: str) -> Reply:
        if plan.is_yes(text):
            return await self._book()
        if plan.is_no(text):
            self.chosen, self.step = None, SLOT
            return Reply("No problem. " + plan.slots_text(self.slots))
        return self._not_understood("Sorry, shall I confirm that visit? Please say yes or no.")

    async def _book(self) -> Reply:
        inv_id = str(self.invitation["_id"])
        when = self.chosen
        try:
            await book_from_invitation(self.db, inv_id, when.isoformat())
        except VisitAgentError:
            self.invitation = None
            again = await self._offer_slots()
            if again is None:
                self.result, self.step = "no_slots", CLOSED
                return Reply("Sorry, that time was just taken and I have no other free times right now. Our team will message you. Goodbye.")
            return Reply("Sorry, that time was just taken. " + again)
        inv = await self.db.visit_invitations.find_one({"_id": ObjectId(inv_id)}) or {}
        self.visit_id = str(inv["visit_id"]) if inv.get("visit_id") else None
        self.result, self.step = "booked", DONE
        return Reply(
            f"Done. Your site visit is booked for {label(when)}. You'll get a confirmation message shortly. Thank you, and see you there!",
            payload={"type": "SITE_VISIT_BOOKED", "status": "booked", "visit_id": self.visit_id, "slot": when.isoformat()},
        )

    async def _opt_out(self) -> Reply:
        self.result, self.step = "opt_out", CLOSED
        await self._release_invitation()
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

    async def _release_invitation(self) -> None:
        """Offered times the lead never took must not stay open — an open invitation makes the scheduler wait."""
        if self.invitation and self.result != "booked":
            try:
                await self.db.visit_invitations.update_one(
                    {"_id": self.invitation["_id"], "status": "pending"}, {"$set": {"status": "closed"}}
                )
            except Exception:
                log.exception("Could not close the open invitation for lead %s", self.lead_id)
        self.invitation = None

    async def close(self) -> dict:
        """Call ended (hang-up or finished). Idempotent. Returns the summary stored on the call record."""
        if not self._closed:
            self._closed = True
            if self.result is None:
                self.result = "hung_up"
            await self._release_invitation()
        return self.summary()

    def summary(self) -> dict:
        return {
            "result": self.result,
            "step": self.step,
            "selected_unit_id": self.selected_unit_id,
            "visit_id": self.visit_id,
            "slot": self.chosen.isoformat() if self.chosen and self.result == "booked" else None,
            "offers": [o.unit_id for o in self.offers],
        }
