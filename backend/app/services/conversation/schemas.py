"""Conversation Brain schemas.

The brain is channel-agnostic: it takes the lead's words as text and returns
the agent's words as text. A voice layer (speech-to-text in, text-to-speech
out) or a chat widget can sit on either side without the brain changing.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from app.services.knowledge.schemas import Configuration


class Interest(str, Enum):
    INTERESTED = "interested"
    NOT_INTERESTED = "not_interested"
    CALL_BACK = "call_back"
    UNKNOWN = "unknown"


class ConversationStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"


class ConversationOutcome(str, Enum):
    QUALIFIED = "qualified"            # interested + at least one preference captured
    ENGAGED = "engaged"                # talked, but not qualified yet
    NOT_INTERESTED = "not_interested"  # → Nurturing
    DO_NOT_CONTACT = "do_not_contact"  # asked to stop → consent revoked, Lost
    NO_RESPONSE = "no_response"        # the lead never replied


class ExtractedPreferences(BaseModel):
    """What the model heard so far. Every field optional — a missing value
    means "not said", never "zero"."""

    budget_min: float | None = Field(default=None, ge=0)
    budget_max: float | None = Field(default=None, ge=0)
    configuration_preference: Configuration | None = None
    location_preference: str | None = Field(default=None, max_length=100)
    timeline: str | None = Field(default=None, max_length=100)
    site_visit_date: str | None = Field(default=None, max_length=100)
    site_visit_time: str | None = Field(default=None, max_length=100)
    quotation_preferences: str | None = Field(default=None, max_length=500)

    @field_validator("configuration_preference", mode="before")
    @classmethod
    def _unknown_config_is_none(cls, v):
        # A model may say "2 BHK" or "flat"; anything outside the closed set
        # is dropped rather than failing the whole turn.
        if v is None:
            return None
        normalised = str(v).replace(" ", "").upper()
        for c in Configuration:
            if c.value.upper() == normalised:
                return c
        return None

    @field_validator("location_preference", "timeline", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        if v is None:
            return None
        v = str(v).strip()
        return v[:100] or None

    @field_validator("budget_min", "budget_max", mode="before")
    @classmethod
    def _bad_number_is_none(cls, v):
        if v is None or isinstance(v, bool):
            return None
        try:
            n = float(v)
        except (TypeError, ValueError):
            return None
        return n if n >= 0 else None


class TurnAnalysis(BaseModel):
    """The one JSON object the model returns per turn."""

    reply: str = Field(min_length=1, max_length=600)
    extracted: ExtractedPreferences = Field(default_factory=ExtractedPreferences)
    interest: Interest = Interest.UNKNOWN
    wants_stop: bool = False
    conversation_complete: bool = False
    summary: str = Field(default="", max_length=500)

    @field_validator("interest", mode="before")
    @classmethod
    def _unknown_interest(cls, v):
        try:
            return Interest(str(v).lower())
        except ValueError:
            return Interest.UNKNOWN


class Turn(BaseModel):
    role: str  # "agent" | "lead"
    text: str
    at: datetime


class ConversationStart(BaseModel):
    lead_id: str
    channel: str = "chat"  # chat | voice — informational; the brain behaves the same


class TurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ConversationOut(BaseModel):
    id: str
    lead_id: str
    channel: str
    status: ConversationStatus
    turns: list[Turn]
    extracted: ExtractedPreferences
    interest: Interest = Interest.UNKNOWN
    summary: str = ""
    outcome: ConversationOutcome | None = None
    stage_before: str | None = None
    stage_after: str | None = None
    governance_decision: str
    started_at: datetime
    ended_at: datetime | None = None


class TurnOut(BaseModel):
    """What a channel layer needs after each turn: the words to say, and
    whether the call is over (so a voice layer knows to hang up)."""

    reply: str
    ended: bool
    conversation: ConversationOut
