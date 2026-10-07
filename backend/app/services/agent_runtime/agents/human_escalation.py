"""Human Escalation Agent Implementation.
Phase 12 — Conversational agent that manages controlled handoff and escalation
to human property specialists and supervisors.
"""
import asyncio
import logging
import re
from typing import AsyncIterator

from app.services.agent_runtime.models import (
    AgentCapability,
    AgentDefinition,
    AgentRequest,
)
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
)
from app.services.human_escalation.models import (
    EscalationPriority,
    EscalationReason,
    HumanEscalationRequest,
)
from app.services.human_escalation.service import HumanEscalationService
from app.services.voice.intelligence import IntelligenceProvider
from app.services.voice.state import ConversationState

logger = logging.getLogger(__name__)


def detect_escalation_reason(utterance: str, state: ConversationState) -> EscalationReason:
    """Deterministically identifies the escalation trigger from customer utterance and conversation state."""
    if not utterance:
        return EscalationReason.CUSTOMER_REQUESTED_HUMAN

    text = utterance.strip().lower()

    # 1. Negotiation keywords
    if re.search(r'\b(negotiat\w*|discount\w*|cheaper|lower price|reduce price|best price|bargain\w*|deal on price|special price)\b', text):
        return EscalationReason.NEGOTIATION_REQUEST

    # 2. Customer frustration
    if re.search(r'\b(angry|annoyed|frustrated|useless|terrible|horrible|stop repeating|ridiculous|shut up|idiot|stupid)\b', text):
        return EscalationReason.CUSTOMER_FRUSTRATION

    # 3. Complex legal / tax / paperwork query
    if re.search(r'\b(legal|litigation|court|dispute|title deed|encumbrance|stamp duty legal|rera legal|advocate|lawyer)\b', text):
        return EscalationReason.COMPLEX_QUERY

    # 4. No suitable property
    if re.search(r'\b(nothing matched|no suitable|no options|can\'t find|none of these|didn\'t like any)\b', text):
        return EscalationReason.NO_SUITABLE_PROPERTY

    # 5. High-value lead (> 1 Cr) requesting assistance
    if state.budget_max and state.budget_max >= 10_000_000:
        if re.search(r'\b(human|person|agent|representative|specialist|advisor|manager)\b', text):
            return EscalationReason.HIGH_VALUE_LEAD

    # 6. Explicit human request (default trigger)
    return EscalationReason.CUSTOMER_REQUESTED_HUMAN


class HumanEscalationAgent:
    """Agent that creates controlled, auditable escalation requests for human property specialists."""

    definition = AgentDefinition(
        agent_id="human_escalation",
        name="Human Escalation Agent",
        description="Handles controlled escalation and transfer requests to human specialists.",
        capabilities=[AgentCapability.TRANSFER_HUMAN],
        allowed_tools=["human_escalation"],
        supported_goals=["human_escalation"],
    )

    def __init__(
        self,
        escalation_service: HumanEscalationService | None = None,
        provider: IntelligenceProvider | None = None,
    ):
        self._escalation_service = escalation_service or HumanEscalationService()
        self._provider = provider

    def _build_spoken_response(self, reason: EscalationReason) -> str:
        """Deterministic, honest spoken responses that do not fabricate staff names or transfer completions."""
        if reason == EscalationReason.NEGOTIATION_REQUEST:
            return "Absolutely. I'll request a human property specialist to assist you with the negotiation."
        elif reason == EscalationReason.CUSTOMER_FRUSTRATION:
            return "I apologize for the frustration. I am escalating your request directly to a customer supervisor."
        elif reason == EscalationReason.COMPLEX_QUERY:
            return "That involves specialized advisory details. I am connecting you with a senior property advisor."
        elif reason == EscalationReason.NO_SUITABLE_PROPERTY:
            return "I understand our current recommendations didn't fully match. I am connecting you with a specialist who has access to upcoming and off-market inventory."
        elif reason == EscalationReason.HIGH_VALUE_LEAD:
            return "Certainly. As a priority client, I am connecting you directly with our premium relationship specialist."
        else:
            return "Certainly. I am requesting a human property specialist to assist you right away."

    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Processes escalation request, preserves context, and emits structured transfer event."""
        seq = 0
        try:
            state = request.conversation_state or ConversationState()
            utterance = (request.user_utterance or "").strip()

            # 1. Determine structured escalation reason
            reason_str = request.metadata.get("reason")
            if reason_str:
                try:
                    reason = EscalationReason(reason_str)
                except ValueError:
                    reason = detect_escalation_reason(utterance, state)
            else:
                reason = detect_escalation_reason(utterance, state)

            priority_str = request.metadata.get("priority", "normal")
            try:
                priority = EscalationPriority(priority_str)
            except ValueError:
                priority = EscalationPriority.NORMAL

            # 2. Build structured escalation request with preserved context
            esc_req = HumanEscalationRequest(
                lead_id=request.lead_id or state.lead_id,
                reason=reason,
                priority=priority,
                user_utterance=utterance,
                selected_property_id=state.selected_property_id or request.metadata.get("property_id"),
                qualification=state.to_customer_state_dict(),
                context={
                    "session_id": request.session_id,
                    "turn_id": request.turn_id,
                    "conversation_summary": state.conversation_summary,
                    "location": state.location,
                    "budget_display": state.format_budget_display(),
                    "selected_property_id": state.selected_property_id,
                },
                session_id=request.session_id,
                call_id=request.call_id,
            )

            # 3. Request escalation via service
            esc_result = await self._escalation_service.request_escalation(esc_req)

            # 4. Spoken acknowledgment — truthful about live connection status (Phase 15 State Machine)
            if esc_result.status == "TRANSFER_FAILED":
                spoken_text = "I couldn't connect you to a specialist right now, but I've recorded your request for a property specialist."
            elif esc_result.status == "PENDING_OPERATOR":
                spoken_text = "All property specialists are currently busy, but your request is priority-queued. An advisor will reach out promptly."
            elif esc_result.status == "TRANSFERRED":
                spoken_text = "Connecting you with a property specialist now. Please hold for just a moment."
            else:
                spoken_text = self._build_spoken_response(reason)


            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.TEXT_DELTA,
                text=spoken_text,
                session_id=request.session_id,
                sequence_number=seq,
                is_final=False,
            )
            seq += 1


            # 5. Emit structured TRANSFER_REQUEST runtime event
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.TRANSFER_REQUEST,
                text=spoken_text,
                session_id=request.session_id,
                payload={
                    "type": "HUMAN_ESCALATION_REQUEST",
                    "reason": esc_result.reason.value,
                    "priority": esc_result.priority.value,
                    "lead_id": esc_result.lead_id,
                    "escalation_id": esc_result.escalation_id,
                    "target_team": esc_result.target_team,
                    "status": esc_result.status,
                    "context": esc_result.context,
                },
                sequence_number=seq,
                is_final=True,
            )

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("HumanEscalationAgent error: %s", e, exc_info=True)
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.ERROR,
                text=str(e),
                session_id=request.session_id,
                is_final=True,
                metadata={"error_type": type(e).__name__},
            )
