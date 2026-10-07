"""Orchestrator schemas — the single central agent of the multi-agent
architecture (Agent_Architecture_V1.md §2/§3.3). It reads a lead's state and
picks exactly ONE action from a closed set, names the specialist agent that
owns it, and says whether that action can run automatically or needs a person.
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class Action(str, Enum):
    QUALIFY = "qualify"
    MATCH_PROPERTIES = "match_properties"
    SCHEDULE_SITE_VISIT = "schedule_site_visit"
    RECORD_VISIT_OUTCOME = "record_visit_outcome"
    SEND_QUOTATION = "send_quotation"
    CONFIRM_QUOTATION = "confirm_quotation"
    ESCALATE_TO_MANAGER = "escalate_to_manager"
    AWAIT_BUYER_APPROVAL = "await_buyer_approval"
    CREATE_BOOKING = "create_booking"
    CONFIRM_BOOKING = "confirm_booking"
    COLLECT_PAYMENT = "collect_payment"
    FOLLOW_UP = "follow_up"
    REVIEW_FOLLOW_UP_DRAFT = "review_follow_up_draft"
    NO_ACTION = "no_action"


class Agent(str, Enum):
    QUALIFICATION = "Qualification Agent"
    PROPERTY_MATCHING = "Property Matching Agent"
    SITE_VISIT = "Site Visit Agent"
    QUOTATION = "Quotation Agent"
    BOOKING = "Booking Agent"
    FOLLOW_UP = "Follow-up Agent"
    HUMAN = "Sales team"
    NONE = "—"


class RunStatus(str, Enum):
    EXECUTED = "executed"            # the orchestrator ran the action itself
    NEEDS_HUMAN = "needs_human"      # a person must do it — nothing was run
    BLOCKED = "blocked"              # governance would refuse it right now
    NOT_AVAILABLE = "not_available"  # the specialist agent isn't built yet
    NOTHING_TO_DO = "nothing_to_do"


class GovernanceCheck(BaseModel):
    rule: str
    passed: bool
    reason: str


class NextAction(BaseModel):
    lead_id: str
    stage: str
    action: Action
    agent: Agent
    reason: str
    auto_executable: bool            # the orchestrator can run it without a person
    agent_available: bool = True     # False → the specialist doesn't exist yet
    governance: list[GovernanceCheck] = []   # dry-run, nothing is written
    governance_ok: bool = True
    blocked_reason: str | None = None


class RunResult(BaseModel):
    status: RunStatus
    decision: NextAction
    message: str
    conversation_id: str | None = None   # set when a qualification conversation was opened
    attached_units: bool | None = None
    at: datetime
