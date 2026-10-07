"""Telephony models for call transfer and agent handoff.
Phase 14 — Telephony transfer provider boundary.
"""
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class TransferStatus(str, Enum):
    REQUESTED = "REQUESTED"
    TRANSFER_IN_PROGRESS = "TRANSFER_IN_PROGRESS"
    TRANSFERRED = "TRANSFERRED"
    TRANSFER_FAILED = "TRANSFER_FAILED"
    PENDING_OPERATOR = "PENDING_OPERATOR"


class TelephonyTransferRequest(BaseModel):
    """Payload to request an operator or specialist telephony transfer."""
    session_id: str | None = None
    call_sid: str | None = None
    target_destination: str = "property_specialist"
    caller_phone: str | None = None
    caller_name: str | None = None
    lead_id: str | None = None
    reason: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TelephonyTransferResult(BaseModel):
    """Structured result returned by TelephonyTransferProvider."""
    success: bool
    status: TransferStatus
    provider: str = "mock"
    transfer_id: str | None = None
    message: str | None = None
    error: str | None = None
    destination_routed: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
