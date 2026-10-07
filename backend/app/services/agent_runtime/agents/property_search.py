"""Property Search Agent Implementation.
Phase 10 — Conversational agent for deterministic property inventory search.
Converts verified customer qualification state into a structured PropertySearchRequest,
executes the PropertySearchService, and yields structured results alongside conversational voice events.
"""
import asyncio
from typing import AsyncIterator

from motor.motor_asyncio import AsyncIOMotorDatabase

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
from app.services.property_search.models import (
    PropertySearchRequest,
    PropertySearchResult,
)
from app.services.property_search.service import PropertySearchService
from app.services.voice.intelligence import (
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.state import ConversationState


class PropertySearchAgent:
    """Agent that performs deterministic property inventory search for qualified leads."""

    definition = AgentDefinition(
        agent_id="property_search",
        name="Property Search Agent",
        description="Executes deterministic queries against property inventory based on customer requirements.",
        capabilities=[AgentCapability.SEARCH_PROPERTY, AgentCapability.PROPERTY_SEARCH],
        allowed_tools=["property_search"],
        supported_goals=["property_search", "property_discovery"],
    )

    def __init__(
        self,
        db: AsyncIOMotorDatabase | None = None,
        search_service: PropertySearchService | None = None,
        provider: IntelligenceProvider | None = None,
    ):
        self._search_service = search_service or PropertySearchService(db=db)
        self._provider = provider

    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Translates conversation state to PropertySearchRequest, queries inventory, and streams events."""
        try:
            state = request.conversation_state or ConversationState()

            # 1. Construct deterministic search request from qualified state
            limit = request.metadata.get("limit", 5)
            search_req = PropertySearchRequest(
                configuration=state.configuration,
                budget_min=state.budget_min,
                budget_max=state.budget_max,
                location=state.location,
                timeline=state.timeline,
                limit=limit,
            )

            # 2. Execute deterministic inventory search tool
            search_result: PropertySearchResult = await self._search_service.search(search_req)

            # 3. Generate spoken conversational response
            seq = 0
            speech_text = self._build_spoken_response(search_req, search_result)

            # If an intelligence provider is configured and not bypassed, stream voice tokens
            if self._provider is not None:
                try:
                    if request.conversation_context:
                        conv_ctx = request.conversation_context
                    else:
                        from app.services.voice.context import ContextManager
                        mgr = ContextManager()
                        conv_ctx = mgr.build_context(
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
                    async for chunk in self._provider.stream(intel_req):
                        if chunk.text_delta:
                            yield AgentRuntimeEvent(
                                event_type=AgentRuntimeEventType.TEXT_DELTA,
                                text=chunk.text_delta,
                                session_id=request.session_id,
                                sequence_number=seq,
                                is_final=False,
                            )
                            seq += 1
                except Exception:
                    # Provider fallback: yield the deterministic speech text
                    yield AgentRuntimeEvent(
                        event_type=AgentRuntimeEventType.TEXT_DELTA,
                        text=speech_text,
                        session_id=request.session_id,
                        sequence_number=seq,
                        is_final=False,
                    )
                    seq += 1
            else:
                # Direct spoken response without LLM
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.TEXT_DELTA,
                    text=speech_text,
                    session_id=request.session_id,
                    sequence_number=seq,
                    is_final=False,
                )
                seq += 1

            # 4. Emit terminal FINAL event with structured result payload and handoff
            state.goal = "property_recommendation"
            handoff = AgentHandoff(
                from_agent="property_search",
                to_agent="property_recommendation",
                reason="search_complete",
                qualification_complete=True,
                state_snapshot=state.to_customer_state_dict(),
                metadata={
                    "search_result": search_result.model_dump(),
                    "search_request": search_req.model_dump(),
                    "count": search_result.count,
                    "properties": [p.model_dump() for p in search_result.properties],
                },
            )

            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.FINAL,
                text="",
                session_id=request.session_id,
                payload={
                    "type": "PROPERTY_SEARCH_RESULT",
                    "search_request": search_req.model_dump(),
                    "count": search_result.count,
                    "properties": [p.model_dump() for p in search_result.properties],
                    "reason": search_result.reason,
                    "result": search_result.model_dump(),
                    "handoff": handoff.model_dump(),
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

    def _build_spoken_response(
        self, request: PropertySearchRequest, result: PropertySearchResult
    ) -> str:
        """Deterministic, hallucination-free speech representation for property results."""
        if result.count == 0:
            loc = request.location or "your preferred area"
            cfg = request.configuration or "matching"
            return (
                f"I checked our inventory for a {cfg} in {loc}, but we currently have no available "
                "units matching your exact criteria."
            )

        top = result.properties[0]
        count_str = f"{result.count} matching properties" if result.count > 1 else "1 matching property"
        loc_str = f" in {top.location}" if top.location else ""
        return (
            f"I found {count_str}{loc_str}. For example, {top.project_name} offers a "
            f"{top.configuration} starting at ₹{top.price:,.0f}."
        )
