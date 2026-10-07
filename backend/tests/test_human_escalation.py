"""Tests for Human Escalation Service & Domain (Phase 12).
Verifies structured escalation requests, priority resolution, target desk assignment,
context preservation, idempotency, and failure isolation.
"""
from datetime import datetime, timezone
import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.human_escalation.models import (
    EscalationPriority,
    EscalationReason,
    HumanEscalationRequest,
    HumanEscalationResult,
)
from app.services.human_escalation.service import HumanEscalationService


@pytest.fixture
def mock_db():
    client = AsyncMongoMockClient()
    return client["estate360_escalation_test"]


# ─── PART 1: Models & Priority Routing ───────────────────────────────────────

def test_escalation_reason_enum():
    """Verify all required structured escalation reasons are supported."""
    reasons = [
        EscalationReason.CUSTOMER_REQUESTED_HUMAN,
        EscalationReason.NEGOTIATION_REQUEST,
        EscalationReason.COMPLEX_QUERY,
        EscalationReason.CUSTOMER_FRUSTRATION,
        EscalationReason.NO_SUITABLE_PROPERTY,
        EscalationReason.HIGH_VALUE_LEAD,
        EscalationReason.SYSTEM_FAILURE,
    ]
    assert len(reasons) == 7


def test_priority_resolution_automatic_promotion():
    """Verify high severity reasons elevate priority."""
    service = HumanEscalationService()

    # System failure promotes to URGENT
    assert service._resolve_priority(EscalationReason.SYSTEM_FAILURE, EscalationPriority.NORMAL) == EscalationPriority.URGENT

    # Frustration promotes to HIGH
    assert service._resolve_priority(EscalationReason.CUSTOMER_FRUSTRATION, EscalationPriority.NORMAL) == EscalationPriority.HIGH

    # High-value lead promotes to HIGH
    assert service._resolve_priority(EscalationReason.HIGH_VALUE_LEAD, EscalationPriority.NORMAL) == EscalationPriority.HIGH

    # Standard human request keeps NORMAL
    assert service._resolve_priority(EscalationReason.CUSTOMER_REQUESTED_HUMAN, EscalationPriority.NORMAL) == EscalationPriority.NORMAL


def test_target_team_routing():
    """Verify appropriate team routing per escalation reason."""
    service = HumanEscalationService()
    assert service._resolve_target_team(EscalationReason.NEGOTIATION_REQUEST) == "sales_negotiation_desk"
    assert service._resolve_target_team(EscalationReason.COMPLEX_QUERY) == "legal_and_advisory_desk"
    assert service._resolve_target_team(EscalationReason.HIGH_VALUE_LEAD) == "premium_relationship_desk"
    assert service._resolve_target_team(EscalationReason.CUSTOMER_FRUSTRATION) == "customer_success_supervisor"
    assert service._resolve_target_team(EscalationReason.CUSTOMER_REQUESTED_HUMAN) == "property_specialist"


# ─── PART 2: Service Execution & Context Preservation ─────────────────────────

@pytest.mark.asyncio
async def test_escalation_request_in_memory():
    """Verify escalation creation in memory without external dependencies."""
    service = HumanEscalationService()
    req = HumanEscalationRequest(
        lead_id="lead_999",
        reason=EscalationReason.NEGOTIATION_REQUEST,
        selected_property_id="prop_grandeur",
        qualification={"budget_max": 15000000, "location": "Thane"},
        user_utterance="Can we negotiate the price?",
    )

    result = await service.request_escalation(req)
    assert result.success is True
    assert result.status == "transfer_requested"
    assert result.reason == EscalationReason.NEGOTIATION_REQUEST
    assert result.target_team == "sales_negotiation_desk"
    assert result.context["selected_property_id"] == "prop_grandeur"
    assert result.context["qualification"]["budget_max"] == 15000000
    assert result.metadata.get("in_memory") is True


@pytest.mark.asyncio
async def test_escalation_request_with_database(mock_db):
    """Verify durable persistence in MongoDB when available."""
    service = HumanEscalationService(db=mock_db)
    req = HumanEscalationRequest(
        lead_id="507f1f77bcf86cd799439011",
        session_id="call-sess-100",
        reason=EscalationReason.CUSTOMER_FRUSTRATION,
        user_utterance="This is annoying, connect me to someone",
    )

    result = await service.request_escalation(req)
    assert result.success is True
    assert result.priority == EscalationPriority.HIGH
    assert result.escalation_id is not None

    # Check Mongo record
    from bson import ObjectId
    doc = await mock_db.escalations.find_one({"_id": ObjectId(result.escalation_id)})
    assert doc is not None
    assert doc["reason"] == "customer_frustration"
    assert doc["priority"] == "high"


@pytest.mark.asyncio
async def test_escalation_idempotency(mock_db):
    """Verify duplicate escalation requests within short window return existing ID."""
    service = HumanEscalationService(db=mock_db)
    req = HumanEscalationRequest(
        session_id="call-sess-dup-1",
        reason=EscalationReason.CUSTOMER_REQUESTED_HUMAN,
        user_utterance="I want to speak with an agent",
    )

    first = await service.request_escalation(req)
    second = await service.request_escalation(req)

    assert first.escalation_id == second.escalation_id
    assert second.metadata.get("idempotent") is True


@pytest.mark.asyncio
async def test_escalation_failure_isolation():
    """Verify service is resilient to missing lead or partial parameters."""
    service = HumanEscalationService()
    req = HumanEscalationRequest(
        lead_id=None,
        reason=EscalationReason.SYSTEM_FAILURE,
        notes="Internal service timeout",
    )
    result = await service.request_escalation(req)
    assert result.success is True
    assert result.priority == EscalationPriority.URGENT
    assert result.escalation_id is not None
