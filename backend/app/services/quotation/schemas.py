"""Quotation — Database_Design_V1.md §4.7, FR-QUO-001 through FR-QUO-003.

`charges` (GST/registration/parking/amenity) is entered directly by
whoever creates the quotation rather than computed from an assumed
statutory percentage — a guessed rate would be fabricated data, worse
than requiring a real figure.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class QuotationStatus(str, Enum):
    DRAFT = "Draft"
    SENT = "Sent"
    ACCEPTED = "Accepted"
    EXPIRED = "Expired"


class Charges(BaseModel):
    gst: float = 0
    registration: float = 0
    parking: float = 0
    amenity: float = 0


class QuotationCreate(BaseModel):
    deal_id: str
    lead_id: str
    unit_id: str
    base_price: float
    charges: Charges = Field(default_factory=Charges)
    discount_pct: float = 0
    proposed_by: str = "system"


class QuotationApprove(BaseModel):
    approver_id: str


class QuotationAccept(BaseModel):
    """POST /quotations/{id}/accept — the buyer approved the quotation we sent."""
    actor: str = "Manual"


class QuotationOut(BaseModel):
    id: str
    deal_id: str
    lead_id: str
    unit_id: str
    base_price: float
    charges: Charges
    discount_pct: float
    discount_applied_amount: float
    total_amount: float
    approval_ref: str | None = None
    human_approval_required: bool
    approved: bool
    version: int
    kind: str | None = None  # "estimate" (before the visit) or "final" (after it)
    status: QuotationStatus
    sent_at: datetime | None = None
    buyer_response: str | None = None
    agent_generated: bool = False
    awaiting_confirmation: bool = False   # drafted by the agent, waiting for a person to confirm
    has_pdf: bool = False
    quotation_no: str = ""                # the reference printed on the PDF, e.g. Q-A1B2C3
    delivery_channels: list[str] = Field(default_factory=list)  # where it was sent: email / whatsapp
    delivered_at: datetime | None = None  # when it was forwarded to the lead
    change_note: str | None = None        # what the lead asked to change
    created_at: datetime
    updated_at: datetime
