"""Agent Runtime schemas — Agent_Architecture_V1.md sections 2-4,
Database_Design_V1.md section 4.12 (CallRecord).

This is the first, deliberately narrow slice of the Agent Runtime
(Project_Plan_V1.md Sprint 5): a Qualification Agent whose "call" is
mocked — there is no real telephony or LLM integration yet (that's
Sprint 6, once voice/LLM provider keys are configured in
app/core/config.py). Every mocked call still goes through the real,
already-tested Governance checkpoint; nothing here fabricates a
governance decision or a transcript.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class NBAAction(str, Enum):
    """Closed set per Agent_Architecture_V1.md §3.3. Only QUALIFY and
    NO_ACTION are meaningful in this slice — the other NBA outputs
    (retry_call, send_followup_whatsapp/email, book_site_visit, reengage,
    escalate_to_manager) belong to agents that don't exist yet (Follow-Up,
    Site Visit, ...) and are deliberately NOT included here so this
    runtime never claims a decision it can't act on."""

    QUALIFY = "qualify"
    NO_ACTION = "no_action"


class CallOutcome(str, Enum):
    MOCK_QUALIFICATION_COMPLETED = "mock_qualification_completed"
    BLOCKED_BY_GOVERNANCE = "blocked_by_governance"
    ESCALATED_BY_GOVERNANCE = "escalated_by_governance"


class MatchedUnit(BaseModel):
    """Property Matching Agent output — Agent_Architecture_V1.md §2,
    FR-INV-006. A deterministic structured-attribute score (configuration/
    budget/location), not the Qdrant semantic search the RAG Pipeline
    Design envisions (see agent_runtime/matching.py for why)."""

    unit_id: str
    project_name: str
    project_location: str
    configuration: str
    base_price: float
    match_score: float
    match_reasons: list[str]


class CallRecord(BaseModel):
    """A narrowed CallRecord (Database_Design_V1.md §4.12) — fields that
    require a real voice pipeline (recordingRef, transcript, sentiment,
    extractedFields, qaSampled) are omitted rather than faked."""

    id: str
    lead_id: str
    direction: str = "outbound"
    nba_action: NBAAction
    disclosure_confirmed: bool
    outcome: CallOutcome
    mocked: bool = True
    governance_decision: str
    matched_units: list[MatchedUnit] = []
    started_at: datetime
    ended_at: datetime
    created_at: datetime
