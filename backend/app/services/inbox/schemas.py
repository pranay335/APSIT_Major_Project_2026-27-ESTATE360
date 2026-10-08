"""The escalation inbox — "Needs your attention".

Everything the autonomous system will not decide on its own lands here as an
item with a reason and a small set of decisions. It also hosts the mandatory
human confirmations (a quotation PDF, a booking) before they go to the lead.
"""
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel


class EscalationStatus(str, Enum):
    OPEN = "open"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class DecisionOption(BaseModel):
    key: str
    label: str
    style: Literal["primary", "secondary", "danger"] = "secondary"


class EscalationOut(BaseModel):
    id: str
    type: str
    title: str
    reason: str
    lead_id: str | None = None
    lead_name: str | None = None
    ref_type: str | None = None
    ref_id: str | None = None
    status: EscalationStatus
    options: list[DecisionOption]
    created_at: datetime
    resolved_at: datetime | None = None
    resolution: str | None = None
    resolved_by: str | None = None
    resolution_note: str | None = None


class ResolveIn(BaseModel):
    decision: str
    actor: str = "Manual"
    note: str | None = None
