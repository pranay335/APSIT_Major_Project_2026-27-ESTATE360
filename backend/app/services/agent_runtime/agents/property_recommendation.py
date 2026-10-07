"""Property Recommendation Agent Implementation.
Phase 11 — Conversational agent that ranks and explains property candidates.
Consumes structured PropertySearchResult, executes deterministic scoring,
and uses IntelligenceProvider strictly for factual natural-language presentation.
"""
import asyncio
import logging
from typing import Any, AsyncIterator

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
from app.services.property_recommendation.models import (
    PropertyRecommendationResult,
    RecommendationRequest,
    RecommendedProperty,
)
from app.services.property_recommendation.service import PropertyRecommendationService
from app.services.property_search.models import PropertySearchResult, PropertySummary
from app.services.voice.intelligence import (
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.state import ConversationState

logger = logging.getLogger(__name__)


class PropertyRecommendationAgent:
    """Agent that performs deterministic ranking and natural-language explanation over search candidates."""

    definition = AgentDefinition(
        agent_id="property_recommendation",
        name="Property Recommendation Agent",
        description="Ranks and explains property candidates based on customer qualification criteria.",
        capabilities=[AgentCapability.RECOMMEND_PROPERTY],
        allowed_tools=["property_recommendation"],
        supported_goals=["property_recommendation", "property_discovery"],
    )

    def __init__(
        self,
        recommendation_service: PropertyRecommendationService | None = None,
        provider: IntelligenceProvider | None = None,
    ):
        self._recommendation_service = recommendation_service or PropertyRecommendationService()
        self._provider = provider

    def _extract_candidates(self, request: AgentRequest) -> list[PropertySummary]:
        """Extracts PropertySummary objects from request metadata without database queries."""
        meta = request.metadata or {}
        raw_candidates: list[Any] = []

        if "search_result" in meta:
            sr = meta["search_result"]
            if isinstance(sr, PropertySearchResult):
                return sr.properties
            elif isinstance(sr, dict) and "properties" in sr:
                raw_candidates = sr["properties"]
        elif "properties" in meta and isinstance(meta["properties"], list):
            raw_candidates = meta["properties"]
        elif "handoff" in meta and isinstance(meta["handoff"], dict):
            h_meta = meta["handoff"].get("metadata", {})
            if "search_result" in h_meta:
                sr = h_meta["search_result"]
                if isinstance(sr, dict) and "properties" in sr:
                    raw_candidates = sr["properties"]
                elif isinstance(sr, PropertySearchResult):
                    return sr.properties
            elif "properties" in h_meta:
                raw_candidates = h_meta["properties"]

        parsed_summaries: list[PropertySummary] = []
        for item in raw_candidates:
            if isinstance(item, PropertySummary):
                parsed_summaries.append(item)
            elif isinstance(item, dict):
                try:
                    parsed_summaries.append(PropertySummary.model_validate(item))
                except Exception as e:
                    logger.warning("Skipping unparseable candidate summary: %s", e)

        return parsed_summaries

    async def run(
        self,
        request: AgentRequest,
    ) -> AsyncIterator[AgentRuntimeEvent]:
        """Executes deterministic candidate ranking and streams natural language recommendations."""
        try:
            state = request.conversation_state or ConversationState()

            # 1. Extract candidates directly from search results
            candidates = self._extract_candidates(request)

            # 2. Build RecommendationRequest
            rec_limit = request.metadata.get("limit", 3)
            rec_req = RecommendationRequest(
                configuration=state.configuration,
                budget_min=state.budget_min,
                budget_max=state.budget_max,
                location=state.location,
                timeline=state.timeline,
                properties=candidates,
                limit=rec_limit,
            )

            # 3. Deterministic candidate ranking
            rec_result: PropertyRecommendationResult = self._recommendation_service.recommend(rec_req)

            # 4. Generate spoken conversational presentation
            seq = 0
            speech_text = self._build_spoken_response(rec_req, rec_result)

            if self._provider is not None and rec_result.count > 0:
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
                yield AgentRuntimeEvent(
                    event_type=AgentRuntimeEventType.TEXT_DELTA,
                    text=speech_text,
                    session_id=request.session_id,
                    sequence_number=seq,
                    is_final=False,
                )
                seq += 1

            # 5. Emit terminal FINAL event with structured recommendation payload and handoff
            top_rec = rec_result.recommendations[0] if rec_result.count > 0 else None
            top_prop_id = (top_rec.property_id or top_rec.unit_id or top_rec.project_name) if top_rec else None
            if top_prop_id and not state.selected_property_id:
                state.selected_property_id = top_prop_id
            if rec_result.count > 0:
                state.goal = "property_recommendation"

            handoff = None
            if rec_result.count > 0:
                handoff = AgentHandoff(
                    from_agent="property_recommendation",
                    to_agent="site_visit",
                    reason="recommendation_complete",
                    qualification_complete=True,
                    state_snapshot=state.to_customer_state_dict(),
                    metadata={
                        "recommendations": [r.model_dump() for r in rec_result.recommendations],
                        "selected_property_id": state.selected_property_id,
                    },
                )

            final_payload = {
                "type": "PROPERTY_RECOMMENDATION_RESULT",
                "count": rec_result.count,
                "recommendations": [r.model_dump() for r in rec_result.recommendations],
                "reason": rec_result.reason,
                "result": rec_result.model_dump(),
                "selected_property_id": state.selected_property_id,
            }
            if handoff:
                final_payload["handoff"] = handoff.model_dump()

            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.FINAL,
                text="",
                session_id=request.session_id,
                payload=final_payload,
                sequence_number=seq,
                is_final=True,
            )

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("PropertyRecommendationAgent error: %s", e, exc_info=True)
            yield AgentRuntimeEvent(
                event_type=AgentRuntimeEventType.ERROR,
                text=str(e),
                session_id=request.session_id,
                is_final=True,
                metadata={"error_type": type(e).__name__},
            )

    def _build_spoken_response(
        self, request: RecommendationRequest, result: PropertyRecommendationResult
    ) -> str:
        """Deterministic speech representation for property recommendations."""
        if result.count == 0:
            return (
                "I reviewed the available options, but currently there are no candidates matching "
                "your exact criteria for a strong recommendation."
            )

        top = result.recommendations[0]
        count_str = f"{result.count} recommended properties" if result.count > 1 else "1 recommended property"
        reasons_summary = "; ".join(top.match_reasons[:2]) if top.match_reasons else "it matches your requirements"

        return (
            f"I found {count_str}. The strongest match is {top.project_name} in {top.location}, "
            f"offering a {top.configuration} at ₹{top.price:,.0f} because {reasons_summary.lower()}."
        )
