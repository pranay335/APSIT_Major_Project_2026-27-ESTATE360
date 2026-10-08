"""Follow-up / Nurture Agent schemas.

The agent re-engages leads parked in Nurturing: it decides WHEN (a fixed
cadence), on WHICH channel (only one the lead consented to), and drafts WHAT
to say (LLM for the wording, with a rule-based template as the fallback).
There is no real WhatsApp/email delivery in this project, so the output is a
draft that a person sends and then records the result of.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class FollowUpChannel(str, Enum):
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    CALL = "call"


class FollowUpStatus(str, Enum):
    DRAFT = "draft"
    SENT = "sent"
    DISCARDED = "discarded"


class ResponseOutcome(str, Enum):
    INTERESTED = "interested"          # lead re-engages → back into the pipeline
    NOT_INTERESTED = "not_interested"  # stays in Nurturing, counts as a touch
    OPT_OUT = "opt_out"                # asked to stop → channel consent revoked, Lost
    NO_RESPONSE = "no_response"


class FollowUpOut(BaseModel):
    id: str
    lead_id: str
    channel: FollowUpChannel
    status: FollowUpStatus
    sequence: int                      # 1 = first follow-up in this Nurturing spell
    subject: str | None = None
    message: str
    source: str                        # "llm" | "template"
    reason: str
    created_at: datetime
    sent_at: datetime | None = None
    response_outcome: ResponseOutcome | None = None
    responded_at: datetime | None = None


class FollowUpPlan(BaseModel):
    """Where this lead stands in its follow-up cadence."""
    eligible: bool                     # only Nurturing leads are followed up
    stage: str
    touches_sent: int
    max_touches: int
    exhausted: bool
    due_at: datetime | None = None
    due: bool = False
    channel: FollowUpChannel | None = None
    blocked_reason: str | None = None  # e.g. no consent on any channel
    pending_draft_id: str | None = None
    summary: str


class ResponseIn(BaseModel):
    outcome: ResponseOutcome


class DraftEdit(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    subject: str | None = Field(default=None, max_length=200)
