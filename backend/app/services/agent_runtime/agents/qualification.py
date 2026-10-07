"""Qualification Agent Implementation.
Phase 9 — Dedicated conversational agent for prospective lead qualification.
Orchestrates slot extraction, question ledger tracking, structured context assembly,
and handoff preparation upon complete customer qualification.
"""
import asyncio
from typing import AsyncIterator

from app.services.agent_runtime.models import (
    AgentCapability,
    AgentDefinition,
    AgentHandoff,
    AgentRequest,
)
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
)
from app.services.lead.schemas import LeadStage
from app.services.voice.context import ContextManager, ConversationContext
from app.services.voice.intelligence import (
    IntelligenceProvider,
    IntelligenceRequest,
    create_intelligence_provider,
)
from app.services.voice.state import (
    ConversationState,
    apply_state_patch,
    extract_slots_from_text,
    get_missing_slots,
    get_next_question_target,
)


class QualificationAgent:
    """Agent responsible for eliciting and confirming lead preferences (configuration, budget, location, timeline)."""

    definition = AgentDefinition(
        agent_id="qualification",
        name="Lead Qualification Agent",
        description="Qualifies prospective real estate leads by identifying configuration, budget, location, and timeline preferences.",
        capabilities=[AgentCapability.QUALIFY_CUSTOMER],
        allowed_tools=[],
        supported_goals=["qualification"],
    )

    def __init__(
        self,
        provider: IntelligenceProvider | None = None,
        context_manager: ContextManager | None = None,
        target_agent: str = "property_recommendation",
    ):
        self._provider = provider or create_intelligence_provider()
        self._context_manager = context_manager or ContextManager(max_recent_turns=6)
        self._target_agent = target_agent

    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Executes a single conversational qualification turn."""
        state = request.conversation_state or ConversationState(
            session_id=request.session_id or request.call_id or "default"
        )
        state.last_user_utterance = request.user_utterance

        # Step 1: Authoritative deterministic slot extraction (Phase 3)
        patch = extract_slots_from_text(request.user_utterance)
        apply_state_patch(state, patch)

        # Step 2: Determine missing slots and next target
        missing = get_missing_slots(state)
        is_complete = (len(missing) == 0)

        next_target = get_next_question_target(state)
        state.current_question = next_target
        if next_target:
            state.question_ledger.record_question_asked(next_target, state.turn_count)

        # Step 3: Structured Context assembly (Phase 4)
        if request.conversation_context:
            conv_ctx = request.conversation_context
        else:
            conv_ctx = self._context_manager.build_context(
                state=state,
                recent_messages=[],
                current_user_utterance=request.user_utterance,
            )

        intel_req = IntelligenceRequest(
            session_id=request.session_id or request.call_id or "unknown",
            turn_id=request.turn_id,
            user_utterance=request.user_utterance,
            conversation_context=conv_ctx,
            conversation_state=state,
        )

        # Step 4: Stream response tokens from IntelligenceProvider
        seq = 0
        full_text_parts: list[str] = []

        try:
            async for chunk in self._provider.stream(intel_req):
                if chunk.text_delta:
                    full_text_parts.append(chunk.text_delta)
                    yield AgentRuntimeEvent(
                        event_type=AgentRuntimeEventType.TEXT_DELTA,
                        text=chunk.text_delta,
                        session_id=request.session_id,
                        sequence_number=seq,
                        is_final=False,
                    )
                    seq += 1

            full_reply = "".join(full_text_parts).strip()
            state.last_assistant_response = full_reply
            state.turn_count += 1

            # Step 5: Check qualification completion and emit terminal events
            if is_complete:
                state.stage = LeadStage.QUALIFIED
                state.goal = self._target_agent

                handoff = AgentHandoff(
                    from_agent="qualification",
                    to_agent=self._target_agent,
                    reason="qualification_complete",
                    qualification_complete=True,
                    state_snapshot=state.to_customer_state_dict(),
                    metadata={
                        "configuration": state.configuration,
                        "budget_min": state.budget_min,
                        "budget_max": state.budget_max,
                        "location": state.location,
                        "timeline": state.timeline,
                    },
                )

                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.FINAL,
                    text="",
                    session_id=request.session_id,
                    payload={
                        "type": "HANDOFF",
                        "full_text": full_reply,
                        "qualification_complete": True,
                        "from_agent": "qualification",
                        "to_agent": self._target_agent,
                        "reason": "qualification_complete",
                        "handoff": handoff.model_dump(),
                    },
                    sequence_number=seq,
                    is_final=True,
                )
            else:
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.FINAL,
                    text="",
                    session_id=request.session_id,
                    payload={
                        "full_text": full_reply,
                        "qualification_complete": False,
                        "missing_slots": missing,
                        "next_target": next_target,
                    },
                    sequence_number=seq,
                    is_final=True,
                )

        except asyncio.CancelledError:
            raise
        except Exception as e:
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.ERROR,
                text=str(e),
                session_id=request.session_id,
                is_final=True,
                metadata={"error_type": type(e).__name__},
            )
