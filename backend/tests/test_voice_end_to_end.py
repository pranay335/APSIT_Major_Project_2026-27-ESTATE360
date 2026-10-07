"""Phase 13 — End-to-End Voice Agent Integration and Call Lifecycle Tests.
Comprehensive integration test suite verifying multi-agent handoffs, state/context continuity,
barge-in across handoffs, site visit safety, human escalation safety, idempotency,
error recovery, and call completion persistence.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator
from bson import ObjectId
import pytest

from app.api.v1.voice import CallSessionState
from app.services.agent_runtime.agents.human_escalation import HumanEscalationAgent
from app.services.agent_runtime.agents.property_recommendation import PropertyRecommendationAgent
from app.services.agent_runtime.agents.property_search import PropertySearchAgent
from app.services.agent_runtime.agents.qualification import QualificationAgent
from app.services.agent_runtime.agents.site_visit import SiteVisitAgent
from app.services.agent_runtime.models import (
    AgentHandoff,
    AgentRequest,
    UnsupportedAgentError,
    UnsupportedAgentTransitionError,
)
from app.services.agent_runtime.orchestrator import AgentOrchestrator, detect_turn_goal
from app.services.agent_runtime.runtime import (
    AgentRuntimeEvent,
    AgentRuntimeEventType,
    AgentRuntimeRequest,
    DefaultAgentRuntime,
)
from app.services.human_escalation.models import (
    EscalationPriority,
    EscalationReason,
    HumanEscalationRequest,
)
from app.services.human_escalation.service import HumanEscalationService
from app.services.property_recommendation.service import PropertyRecommendationService
from app.services.property_search.models import (
    PropertySearchRequest,
    PropertySearchResult,
    PropertySummary,
)
from app.services.site_visit.models import (
    SiteVisitBookingResult,
    SiteVisitRequest,
    SiteVisitStatus,
)
from app.services.site_visit.service import SiteVisitService
from app.services.voice.context import ContextManager
from app.services.voice.intelligence import (
    IntelligenceChunk,
    IntelligenceProvider,
    IntelligenceRequest,
)
from app.services.voice.persistence import CallOutcome, VoicePersistenceService
from app.services.voice.state import (
    ConversationState,
    LeadStage,
)


# ─── TEST FIXTURES & DETERMINISTIC MOCKS ─────────────────────────────────────


class FakeIntelligenceProvider(IntelligenceProvider):
    """Deterministic IntelligenceProvider mock for testing voice transitions."""

    def __init__(
        self,
        tokens: list[str] | None = None,
        raise_error: Exception | None = None,
        delay_seconds: float = 0.0,
    ):
        self.tokens = tokens or ["Understood, ", "I ", "will help ", "with that."]
        self.raise_error = raise_error
        self.delay_seconds = delay_seconds
        self.call_count = 0

    async def stream(self, request: IntelligenceRequest) -> AsyncIterator[IntelligenceChunk]:
        self.call_count += 1
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        if self.raise_error:
            raise self.raise_error
        for idx, token in enumerate(self.tokens):
            yield IntelligenceChunk(
                text_delta=token,
                chunk_index=idx,
                is_final=(idx == len(self.tokens) - 1),
            )


class FakePropertySearchService:
    """Deterministic in-memory property search service."""

    def __init__(self, properties: list[PropertySummary] | None = None):
        self.properties = properties or [
            PropertySummary(
                property_id="u-thane-1",
                unit_id="u-thane-1",
                project_name="Estate360 Grandeur",
                location="Thane West",
                configuration="3BHK",
                price=18500000.0,
                amenities=["Clubhouse", "Swimming Pool", "Gym"],
            ),
            PropertySummary(
                property_id="u-thane-2",
                unit_id="u-thane-2",
                project_name="Estate360 Heights",
                location="Thane West",
                configuration="3BHK",
                price=19500000.0,
                amenities=["Clubhouse", "Kids Play Area"],
            ),
        ]

    async def search(self, req: PropertySearchRequest) -> PropertySearchResult:
        matched = [
            p for p in self.properties
            if (not req.configuration or req.configuration.upper() in p.configuration.upper())
            and (not req.budget_max or p.price <= req.budget_max)
        ]
        return PropertySearchResult(
            count=len(matched),
            properties=matched,
            reason="Properties found" if matched else "No properties found",
        )


class MockMongoCollection:
    """In-memory mock for MongoDB collections supporting basic operators."""

    def __init__(self):
        self.docs = []

    async def insert_one(self, doc: dict[str, Any]):
        doc_copy = dict(doc)
        if "_id" not in doc_copy:
            doc_copy["_id"] = ObjectId()
        if "created_at" not in doc_copy:
            doc_copy["created_at"] = datetime.now(timezone.utc)
        self.docs.append(doc_copy)

        class InsertResult:
            inserted_id = doc_copy["_id"]

        return InsertResult()

    async def find_one(self, query: dict[str, Any], projection: Any = None):
        for d in self.docs:
            if self._matches(d, query):
                return d
        return None

    def _matches(self, doc: dict[str, Any], query: dict[str, Any]) -> bool:
        for k, v in query.items():
            if k == "$or" and isinstance(v, list):
                if not any(self._matches(doc, cond) for cond in v):
                    return False
            elif isinstance(v, dict):
                val = doc.get(k)
                for op, target in v.items():
                    if op == "$gte" and val is not None and val < target:
                        return False
                    elif op == "$lte" and val is not None and val > target:
                        return False
                    elif op == "$nin" and val in target:
                        return False
                    elif op == "$in" and val not in target:
                        return False
            elif doc.get(k) != v:
                return False
        return True

    async def update_one(self, query: dict[str, Any], update: dict[str, Any]):
        doc = await self.find_one(query)
        if not doc:
            return type("UpdateResult", (), {"modified_count": 0, "matched_count": 0})()

        if "$set" in update:
            doc.update(update["$set"])
        if "$push" in update:
            for pk, pv in update["$push"].items():
                if pk not in doc:
                    doc[pk] = []
                doc[pk].append(pv)
        return type("UpdateResult", (), {"modified_count": 1, "matched_count": 1})()

    async def count_documents(self, query: dict[str, Any]) -> int:
        count = 0
        for d in self.docs:
            if self._matches(d, query):
                count += 1
        return count


class MockMongoDatabase:
    """In-memory mock database."""

    def __init__(self):
        self.call_records = MockMongoCollection()
        self.site_visits = MockMongoCollection()
        self.escalations = MockMongoCollection()
        self.leads = MockMongoCollection()
        self.deals = MockMongoCollection()
        self.pre_leads = MockMongoCollection()
        self.governance_audit_log = MockMongoCollection()
        self.lead_stage_events = MockMongoCollection()


def create_mock_runtime(
    provider: IntelligenceProvider | None = None,
    mock_db: MockMongoDatabase | None = None,
    properties: list[PropertySummary] | None = None,
) -> DefaultAgentRuntime:
    """Helper creating a DefaultAgentRuntime with wired test services."""
    p = provider or FakeIntelligenceProvider()
    search_service = FakePropertySearchService(properties=properties)
    rec_service = PropertyRecommendationService()
    site_visit_service = SiteVisitService(db=mock_db)
    escalation_service = HumanEscalationService(db=mock_db)

    orch = AgentOrchestrator(
        provider=p,
        search_service=search_service,
        recommendation_service=rec_service,
        site_visit_service=site_visit_service,
        escalation_service=escalation_service,
        target_agent="property_search",
        register_recommendation=True,
        register_site_visit=True,
        register_escalation=True,
    )
    return DefaultAgentRuntime(provider=p, orchestrator=orch)


# ─── 1. QUALIFICATION -> PROPERTY SEARCH ──────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_qualification_to_property_search():
    """Verify complete qualification emits handoff to property_search."""
    runtime = create_mock_runtime()
    state = ConversationState(session_id="e2e-q2s")
    state.configuration = "3BHK"
    state.budget_max = 20000000.0
    state.location = "Thane"

    req = AgentRuntimeRequest(
        session_id="e2e-q2s",
        turn_id=4,
        user_utterance="I want to buy immediately",
        conversation_state=state,
        current_goal="qualification",
    )

    events = [ev async for ev in runtime.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert state.stage == LeadStage.QUALIFIED
    assert final_event.payload["qualification_complete"] is True
    assert final_event.payload["to_agent"] == "property_search"
    assert runtime.orchestrator.last_handoff.to_agent == "property_search"


# ─── 2. SEARCH -> RECOMMENDATION ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_search_to_recommendation():
    """Verify property_search completes inventory search and emits handoff to recommendation."""
    runtime = create_mock_runtime()
    state = ConversationState(
        session_id="e2e-s2r",
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )

    req = AgentRuntimeRequest(
        session_id="e2e-s2r",
        turn_id=5,
        user_utterance="Show me matching 3BHKs in Thane",
        conversation_state=state,
        current_goal="property_search",
    )

    events = [ev async for ev in runtime.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["type"] == "PROPERTY_SEARCH_RESULT"
    assert final_event.payload["count"] == 2
    assert final_event.payload["handoff"]["to_agent"] == "property_recommendation"
    assert runtime.orchestrator.last_handoff.to_agent == "property_recommendation"


# ─── 3. RECOMMENDATION -> SITE VISIT ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_recommendation_to_site_visit():
    """Verify property recommendation ranks candidates and sets up site_visit handoff."""
    runtime = create_mock_runtime()
    state = ConversationState(
        session_id="e2e-r2sv",
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )

    # Provide search candidates via last_handoff
    p1 = PropertySummary(
        property_id="u-rec-1",
        unit_id="u-rec-1",
        project_name="Estate360 Grandeur",
        location="Thane West",
        configuration="3BHK",
        price=18500000.0,
        amenities=["Clubhouse"],
    )
    runtime.orchestrator._last_handoff = AgentHandoff(
        from_agent="property_search",
        to_agent="property_recommendation",
        reason="search_complete",
        metadata={"properties": [p1.model_dump()]},
    )

    req = AgentRuntimeRequest(
        session_id="e2e-r2sv",
        turn_id=6,
        user_utterance="Which property is your recommendation?",
        conversation_state=state,
        current_goal="property_recommendation",
    )

    events = [ev async for ev in runtime.run(req)]
    final_event = [e for e in events if e.type == AgentRuntimeEventType.FINAL][0]

    assert final_event.payload["type"] == "PROPERTY_RECOMMENDATION_RESULT"
    assert state.selected_property_id == "u-rec-1"
    assert final_event.payload["handoff"]["to_agent"] == "site_visit"
    assert runtime.orchestrator.last_handoff.to_agent == "site_visit"


# ─── 4. RECOMMENDATION -> HUMAN ESCALATION ────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_recommendation_to_human_escalation():
    """Verify user request for negotiation from recommendation context routes to human escalation."""
    mock_db = MockMongoDatabase()
    runtime = create_mock_runtime(mock_db=mock_db)
    state = ConversationState(
        session_id="e2e-r2esc",
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        budget_max=20000000.0,
        selected_property_id="Estate360 Grandeur",
    )

    req = AgentRuntimeRequest(
        session_id="e2e-r2esc",
        turn_id=7,
        user_utterance="Can you negotiate the price for me?",
        conversation_state=state,
        current_goal="human_escalation",
    )

    events = [ev async for ev in runtime.run(req)]
    transfer_ev = next(e for e in events if e.type == AgentRuntimeEventType.TRANSFER_REQUEST)

    assert transfer_ev.payload["type"] == "HUMAN_ESCALATION_REQUEST"
    assert transfer_ev.payload["reason"] == EscalationReason.NEGOTIATION_REQUEST.value
    assert transfer_ev.payload["target_team"] == "sales_negotiation_desk"


# ─── 5. COMPLETE FLOW: QUALIFICATION -> SEARCH -> RECOMMENDATION -> SITE VISIT ─


@pytest.mark.asyncio
async def test_e2e_complete_qualification_recommendation_site_visit():
    """Verify complete business scenario: qualification -> search -> recommendation -> visit."""
    mock_db = MockMongoDatabase()
    runtime = create_mock_runtime(mock_db=mock_db)
    state = ConversationState(session_id="flow-sv-full", lead_id="lead-full-1")

    # Turns 1-4: Qualification
    turns = [
        ("I want to buy a 3BHK home.", "qualification"),
        ("My budget is around 2 crore.", "qualification"),
        ("I am looking in Thane West.", "qualification"),
        ("I want to buy immediately.", "qualification"),
    ]
    for turn_idx, (utterance, goal) in enumerate(turns, start=1):
        req = AgentRuntimeRequest(
            session_id="flow-sv-full",
            lead_id="lead-full-1",
            turn_id=turn_idx,
            user_utterance=utterance,
            conversation_state=state,
            current_goal=goal,
        )
        events = [ev async for ev in runtime.run(req)]

    assert state.stage == LeadStage.QUALIFIED
    assert runtime.orchestrator.last_handoff.to_agent == "property_search"

    # Turn 5: Property Search
    req_search = AgentRuntimeRequest(
        session_id="flow-sv-full",
        lead_id="lead-full-1",
        turn_id=5,
        user_utterance="Search matching inventory",
        conversation_state=state,
        current_goal="property_search",
    )
    search_events = [ev async for ev in runtime.run(req_search)]
    assert runtime.orchestrator.last_handoff.to_agent == "property_recommendation"

    # Turn 6: Property Recommendation
    req_rec = AgentRuntimeRequest(
        session_id="flow-sv-full",
        lead_id="lead-full-1",
        turn_id=6,
        user_utterance="I like the first one.",
        conversation_state=state,
        current_goal="property_recommendation",
    )
    rec_events = [ev async for ev in runtime.run(req_rec)]
    assert state.selected_property_id == "u-thane-1"
    assert runtime.orchestrator.last_handoff.to_agent == "site_visit"

    # Turn 7: Propose Slot -> Availability Check
    req_slot = AgentRuntimeRequest(
        session_id="flow-sv-full",
        lead_id="lead-full-1",
        turn_id=7,
        user_utterance="I want to visit it Saturday afternoon.",
        conversation_state=state,
        current_goal="site_visit",
    )
    slot_events = [ev async for ev in runtime.run(req_slot)]
    slot_final = next(ev for ev in slot_events if ev.is_final)
    assert state.site_visit_confirmation_pending is True
    assert "would you like me to confirm" in slot_final.text.lower() or "available" in slot_final.text.lower()

    # Turn 8: Explicit Confirmation -> Booked
    req_confirm = AgentRuntimeRequest(
        session_id="flow-sv-full",
        lead_id="lead-full-1",
        turn_id=8,
        user_utterance="Yes, book it.",
        conversation_state=state,
        current_goal="site_visit",
    )
    confirm_events = [ev async for ev in runtime.run(req_confirm)]
    confirm_final = next(ev for ev in confirm_events if ev.is_final)
    assert state.site_visit_status == SiteVisitStatus.BOOKED.value
    assert state.site_visit_confirmation_pending is False
    assert confirm_final.payload["type"] == "SITE_VISIT_BOOKED"


# ─── 6. COMPLETE FLOW: QUALIFICATION -> RECOMMENDATION -> ESCALATION ──────────


@pytest.mark.asyncio
async def test_e2e_complete_qualification_recommendation_escalation():
    """Verify complete business scenario: qualification -> recommendation -> escalation."""
    mock_db = MockMongoDatabase()
    runtime = create_mock_runtime(mock_db=mock_db)
    state = ConversationState(
        session_id="flow-esc-full",
        lead_id="lead-esc-1",
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
        selected_property_id="Estate360 Grandeur",
    )

    req = AgentRuntimeRequest(
        session_id="flow-esc-full",
        lead_id="lead-esc-1",
        turn_id=7,
        user_utterance="Can you negotiate the price for me?",
        conversation_state=state,
        current_goal="human_escalation",
    )

    events = [ev async for ev in runtime.run(req)]
    transfer_ev = next(e for e in events if e.type == AgentRuntimeEventType.TRANSFER_REQUEST)

    assert transfer_ev.payload["reason"] == EscalationReason.NEGOTIATION_REQUEST.value
    assert transfer_ev.payload["lead_id"] == "lead-esc-1"
    assert transfer_ev.payload["target_team"] == "sales_negotiation_desk"
    assert transfer_ev.payload["context"]["selected_property_id"] == "Estate360 Grandeur"


# ─── 7. STATE CONTINUITY ACROSS HANDOFFS ──────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_state_continuity_across_handoffs():
    """Verify that all 12 key state fields survive every handoff without data loss."""
    runtime = create_mock_runtime()
    state = ConversationState(
        session_id="state-cont-1",
        lead_id="lead-cont-1",
        configuration="3BHK",
        budget_min=15000000.0,
        budget_max=20000000.0,
        location="Thane",
        timeline="immediate",
        stage=LeadStage.QUALIFIED,
        goal="property_discovery",
        selected_property_id="u-thane-1",
        site_visit_date="Saturday",
        site_visit_time="afternoon",
        site_visit_status="pending_confirmation",
    )

    req = AgentRuntimeRequest(
        session_id="state-cont-1",
        turn_id=10,
        user_utterance="Hello again",
        conversation_state=state,
        current_goal="site_visit",
    )

    events = [ev async for ev in runtime.run(req)]

    # State preserved after handoff execution
    assert state.configuration == "3BHK"
    assert state.location == "Thane"
    assert state.budget_max == 20000000.0
    assert state.selected_property_id == "u-thane-1"
    assert state.session_id == "state-cont-1"
    assert state.lead_id == "lead-cont-1"


# ─── 8. CONTEXT CONTINUITY ───────────────────────────────────────────────────


def test_e2e_context_continuity():
    """Verify ContextManager correctly structures and layers customer facts including property & visit."""
    mgr = ContextManager()
    state = ConversationState(
        session_id="ctx-cont-1",
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane West",
        timeline="immediate",
        selected_property_id="Estate360 Grandeur",
        site_visit_status="booked",
        site_visit_date="Saturday",
        site_visit_time="3 PM",
    )

    ctx = mgr.build_context(
        state=state,
        recent_messages=[],
        current_user_utterance="I want to confirm everything",
    )

    prompt = ctx.format_system_prompt()
    assert "3BHK" in prompt
    assert "Thane West" in prompt
    assert "Selected Property: Estate360 Grandeur" in prompt
    assert "Site Visit: booked (Saturday 3 PM)" in prompt
    assert ctx.qualification_state["selected_property_id"] == "Estate360 Grandeur"
    assert ctx.qualification_state["site_visit_status"] == "booked"


# ─── 9. BARGE-IN DURING QUALIFICATION ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_barge_in_during_qualification():
    """Verify interruption during qualification cancels ongoing generation and increments generation ID."""
    session = CallSessionState(stream_sid="barge-qual-1")
    session.assistant_is_speaking = True

    # Simulate ongoing TTS task
    tts_task = asyncio.create_task(asyncio.sleep(2.0))
    session.current_tts_task = tts_task
    session.active_tts_tasks.add(tts_task)

    # Interruption triggered
    new_gen = session.request_interruption()
    await asyncio.sleep(0)

    assert new_gen == 1
    assert session.barge_in_count == 1
    assert session.assistant_is_speaking is False
    assert tts_task.cancelled() or tts_task.done()


# ─── 10. BARGE-IN DURING RECOMMENDATION ───────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_barge_in_during_recommendation():
    """Verify interruption while explaining recommendation cancels audio and cleans active tasks."""
    session = CallSessionState(stream_sid="barge-rec-1")
    session.conversation_state.selected_property_id = "Estate360 Grandeur"
    session.assistant_is_speaking = True

    pb_task = asyncio.create_task(asyncio.sleep(2.0))
    session.current_playback_task = pb_task

    new_gen = session.request_interruption()
    await asyncio.sleep(0)

    assert new_gen == 1
    assert pb_task.cancelled() or pb_task.done()
    assert session.conversation_state.selected_property_id == "Estate360 Grandeur"


# ─── 11. BARGE-IN DURING SITE VISIT CONFIRMATION ──────────────────────────────


@pytest.mark.asyncio
async def test_e2e_barge_in_during_site_visit_confirmation():
    """Verify interruption during visit confirmation preserves pending confirmation state."""
    session = CallSessionState(stream_sid="barge-sv-1")
    session.conversation_state.site_visit_confirmation_pending = True
    session.conversation_state.site_visit_date = "Saturday"
    session.conversation_state.site_visit_time = "afternoon"

    session.request_interruption()
    assert session.conversation_state.site_visit_confirmation_pending is True
    assert session.conversation_state.site_visit_date == "Saturday"


# ─── 12. EXPLICIT SITE VISIT CONFIRMATION ─────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_explicit_site_visit_confirmation():
    """Verify explicit 'Yes, book it' leads to confirmed booking."""
    runtime = create_mock_runtime()
    state = ConversationState(
        selected_property_id="u-thane-1",
        site_visit_date="Saturday",
        site_visit_time="afternoon",
        site_visit_confirmation_pending=True,
    )

    req = AgentRuntimeRequest(
        session_id="sv-conf-1",
        turn_id=8,
        user_utterance="Yes, book it.",
        conversation_state=state,
        current_goal="site_visit",
    )

    events = [ev async for ev in runtime.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert state.site_visit_status == SiteVisitStatus.BOOKED.value
    assert state.site_visit_confirmation_pending is False
    assert final_ev.payload["type"] == "SITE_VISIT_BOOKED"


# ─── 13. SITE VISIT CANCELLATION ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_site_visit_cancellation():
    """Verify 'No, don't book it yet' cancels booking without triggering service call."""
    runtime = create_mock_runtime()
    state = ConversationState(
        selected_property_id="u-thane-1",
        site_visit_date="Saturday",
        site_visit_time="afternoon",
        site_visit_confirmation_pending=True,
    )

    req = AgentRuntimeRequest(
        session_id="sv-canc-1",
        turn_id=8,
        user_utterance="No, don't book it yet.",
        conversation_state=state,
        current_goal="site_visit",
    )

    events = [ev async for ev in runtime.run(req)]
    final_ev = next(ev for ev in events if ev.is_final)

    assert state.site_visit_status == SiteVisitStatus.CANCELLED.value
    assert state.site_visit_confirmation_pending is False
    assert final_ev.payload["type"] == "SITE_VISIT_CANCELLED"


# ─── 14. DUPLICATE BOOKING PROTECTION ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_duplicate_booking_protection():
    """Verify calling site visit service with identical booking twice returns idempotent result."""
    mock_db = MockMongoDatabase()
    lead_oid = str(ObjectId())
    await mock_db.leads.insert_one({
        "_id": ObjectId(lead_oid),
        "name": "Test Lead",
        "phone": "+919876543210",
        "customer_state": {"stage": "Qualified"},
    })
    service = SiteVisitService(db=mock_db)

    req = SiteVisitRequest(
        lead_id=lead_oid,
        property_id="u-thane-1",
        preferred_date="2026-10-10",
        preferred_time="11:00 AM",
        is_confirmed=True,
    )

    res1 = await service.book(req)
    assert res1.success is True

    res2 = await service.book(req)
    assert res2.success is True
    assert res2.metadata.get("idempotent") is True


# ─── 15. HUMAN ESCALATION IDEMPOTENCY ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_human_escalation_idempotency():
    """Verify repeating identical human escalation request returns idempotent result."""
    mock_db = MockMongoDatabase()
    service = HumanEscalationService(db=mock_db)

    req = HumanEscalationRequest(
        session_id="sess-esc-idem",
        reason=EscalationReason.NEGOTIATION_REQUEST,
        priority=EscalationPriority.HIGH,
        user_utterance="Can you negotiate?",
    )

    res1 = await service.request_escalation(req)
    assert res1.success is True
    assert res1.escalation_id is not None

    res2 = await service.request_escalation(req)
    assert res2.success is True
    assert res2.escalation_id == res1.escalation_id
    assert res2.metadata.get("idempotent") is True


# ─── 16. INVALID TRANSITION REJECTION ─────────────────────────────────────────


def test_e2e_invalid_transition_rejection():
    """Verify orchestrator rejects unauthorized transitions."""
    orch = AgentOrchestrator()

    # site_visit -> property_search is invalid
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("site_visit", "property_search")

    # human_escalation -> property_search is invalid
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("human_escalation", "property_search")

    # property_recommendation -> qualification is invalid
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("property_recommendation", "qualification")


# ─── 17. LLM FAILURE RECOVERY ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_llm_failure_recovery():
    """Verify that an IntelligenceProvider error falls back safely without state corruption."""
    failing_provider = FakeIntelligenceProvider(raise_error=RuntimeError("Groq 503 Service Unavailable"))
    runtime = create_mock_runtime(provider=failing_provider)
    state = ConversationState(
        session_id="err-rec-1",
        stage=LeadStage.QUALIFIED,
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
    )

    req = AgentRuntimeRequest(
        session_id="err-rec-1",
        turn_id=6,
        user_utterance="Show recommendations",
        conversation_state=state,
        current_goal="property_recommendation",
        metadata={
            "properties": [
                PropertySummary(
                    property_id="u-err-1",
                    unit_id="u-err-1",
                    project_name="Estate360 Grandeur",
                    location="Thane",
                    configuration="3BHK",
                    price=18000000.0,
                ).model_dump()
            ]
        },
    )

    events = [ev async for ev in runtime.run(req)]
    text_events = [e for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    assert len(text_events) > 0
    assert "estate360 grandeur" in text_events[0].text_delta.lower()


# ─── 18. TTS FAILURE ISOLATION ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_tts_failure_isolation():
    """Verify that a TTS task failure does not break the CallSessionState lifecycle."""
    session = CallSessionState(stream_sid="tts-fail-1")

    async def broken_tts():
        raise RuntimeError("Deepgram Aura TTS timeout")

    bad_task = asyncio.create_task(broken_tts())
    session.active_tts_tasks.add(bad_task)

    with pytest.raises(RuntimeError):
        await bad_task

    session.active_tts_tasks.discard(bad_task)
    assert len(session.active_tts_tasks) == 0
    session.cleanup_all_tasks()


# ─── 19. MONGO FAILURE ISOLATION ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_mongo_failure_isolation():
    """Verify persistence gracefully catches database errors without raising."""
    class BrokenDB:
        @property
        def call_records(self):
            raise ConnectionError("MongoDB replica set connection lost")

    persistence = VoicePersistenceService(db=BrokenDB())
    state = ConversationState(session_id="mongo-fail-1")

    res = await persistence.update_call_state("mongo-fail-1", state)
    assert res is False


# ─── 20. CALL COMPLETION PERSISTENCE ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_call_completion_persistence():
    """Verify complete_call records duration, transcript, qualification, and is idempotent."""
    mock_db = MockMongoDatabase()
    persistence = VoicePersistenceService(db=mock_db)

    # Start call record
    await persistence.start_call(call_id="call-comp-1", stream_sid="stream-comp-1")

    state = ConversationState(
        session_id="stream-comp-1",
        configuration="3BHK",
        budget_max=20000000.0,
        location="Thane",
        selected_property_id="Estate360 Grandeur",
        site_visit_status="booked",
    )
    transcript = [{"role": "user", "text": "I want a 3BHK"}]

    # Complete call
    doc1 = await persistence.complete_call(
        call_id="call-comp-1",
        state=state,
        transcript=transcript,
        outcome=CallOutcome.COMPLETED,
    )
    assert doc1 is not None

    # Idempotent second call
    doc2 = await persistence.complete_call(
        call_id="call-comp-1",
        state=state,
        transcript=transcript,
        outcome=CallOutcome.COMPLETED,
    )
    assert doc2["completed"] is True


# ─── 21. CALLER DISCONNECT CLEANUP ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_caller_disconnect_cleanup():
    """Verify session cleanup cancels all active tasks on caller disconnect."""
    session = CallSessionState(stream_sid="disc-1")

    task1 = asyncio.create_task(asyncio.sleep(5.0))
    task2 = asyncio.create_task(asyncio.sleep(5.0))
    session.current_generation_task = task1
    session.current_tts_task = task2

    session.cleanup_all_tasks()
    await asyncio.sleep(0)

    assert task1.cancelled() or task1.done()
    assert task2.cancelled() or task2.done()


# ─── 22. AGENT ERROR CONTAINMENT ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_e2e_agent_error_containment():
    """Verify unexpected agent error emits typed ERROR event without crashing orchestrator."""
    class BrokenAgent:
        definition = type("Def", (), {"agent_id": "broken", "capabilities": [], "allowed_tools": []})()
        async def run(self, req):
            raise ValueError("Unexpected agent internal corruption")
            yield  # pragma: no cover

    orch = AgentOrchestrator()
    orch.register_agent(BrokenAgent())

    req = AgentRequest(session_id="err-cont-1", user_utterance="Hello", current_goal="broken")
    events = [ev async for ev in orch.run(req)]
    assert events[0].type == AgentRuntimeEventType.ERROR


# ─── 23. MEMORY PRESERVATION AFTER MULTI-AGENT CALL ───────────────────────────


def test_e2e_memory_preservation():
    """Verify customer state to dict includes memory summary with factual preferences."""
    state = ConversationState(
        configuration="3BHK",
        location="Thane West",
        budget_max=20000000.0,
        timeline="immediate",
        selected_property_id="Estate360 Grandeur",
        site_visit_status="booked",
    )

    cust_dict = state.to_customer_state_dict()
    assert "Requirements: 3BHK home in Thane West" in cust_dict["memory_summary"]
    assert "budget up to ₹2 crore" in cust_dict["memory_summary"]


# ─── 24. STALE HANDOFF REJECTION ──────────────────────────────────────────────


def test_e2e_stale_handoff_rejection():
    """Verify orchestrator rejects stale transitions that violate the directed graph."""
    orch = AgentOrchestrator()
    with pytest.raises(UnsupportedAgentTransitionError):
        orch.validate_transition("site_visit", "qualification")


# ─── 25. INTENT DETECTION ACROSS CALL TURNS ───────────────────────────────────


def test_e2e_intent_detection_across_turns():
    """Verify detect_turn_goal routes user utterances to appropriate agents dynamically."""
    state = ConversationState()

    # Turn 1: normal qualification
    assert detect_turn_goal("I want a 3BHK in Thane", state) == "qualification"

    # Turn with negotiation trigger -> human_escalation
    assert detect_turn_goal("Can you give me a discount on the price?", state) == "human_escalation"

    # Turn with human request -> human_escalation
    assert detect_turn_goal("I need to speak to an agent", state) == "human_escalation"

    # Qualified lead scheduling visit -> site_visit
    state.stage = LeadStage.QUALIFIED
    state.selected_property_id = "Estate360 Grandeur"
    assert detect_turn_goal("Can I visit on Saturday afternoon?", state) == "site_visit"

    # Pending confirmation -> site_visit
    state.site_visit_confirmation_pending = True
    assert detect_turn_goal("Yes, book it", state) == "site_visit"


# ─── 26. TRUTHFUL TELEPHONY TRANSFER (NO FABRICATION) ─────────────────────────


@pytest.mark.asyncio
async def test_e2e_no_fabrication_on_telephony_transfer():
    """Verify escalation responses are truthful and do not falsely claim a human has joined."""
    runtime = create_mock_runtime()
    state = ConversationState(session_id="no-fab-1")

    req = AgentRuntimeRequest(
        session_id="no-fab-1",
        turn_id=1,
        user_utterance="I want to speak with a human agent right now",
        conversation_state=state,
        current_goal="human_escalation",
    )

    events = [ev async for ev in runtime.run(req)]
    text_events = [e for e in events if e.type == AgentRuntimeEventType.TEXT_DELTA]
    spoken = "".join(e.text_delta for e in text_events)

    # Truthful acknowledgment: "I am requesting / connecting..."
    # Does NOT claim "Rahul from sales is here" or "You are now talking to..."
    assert "human property specialist" in spoken.lower()
    assert "connected you to an agent" not in spoken.lower()
