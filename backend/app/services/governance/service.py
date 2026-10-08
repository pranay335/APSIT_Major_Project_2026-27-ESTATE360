"""Governance Service — the L5 layer (System_Architecture_V1.md §2).

evaluate() is the single mandatory checkpoint every proposed customer-facing
action must pass through before Tool Execution (L6). No agent may call an
external system (telephony, WhatsApp, email) directly — Agent_Architecture_V1.md
§4's tool registry marks every such tool "Governance-gated" for exactly this
reason.

Every call to evaluate() writes an audit log entry regardless of outcome
(FR-GOV-009) — allowed, blocked, AND escalated all get logged.
"""
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.governance.audit_log import write_entry
from app.services.governance.mock_registries import MOCK_DLT_TEMPLATE_REGISTRY, MOCK_DNC_REGISTRY
from app.services.governance.rules import (
    check_calling_hours,
    check_consent,
    check_discount_threshold,
    check_dlt_template,
    check_dnc,
    check_high_value_deal,
    check_rera_disclosure,
)
from app.services.governance.schemas import (
    ActionType,
    Decision,
    GovernanceCheckRequest,
    GovernanceDecision,
    RuleCheckResult,
)

# Action types whose relevant hard rules are always evaluated together.
_CALL_ACTIONS = {ActionType.OUTBOUND_CALL}
_MESSAGE_ACTIONS = {ActionType.WHATSAPP_SEND, ActionType.EMAIL_SEND}
# The Tool Registry (Agent_Architecture_V1.md §4) marks calendar.book_slot
# "Governance-gated (office hours)" — reusing check_calling_hours rather
# than a near-duplicate function, since it's the same real constraint (a
# proposed time must fall in a permissible business-hours window), just
# applied to a site visit slot instead of a phone call.
_OFFICE_HOURS_ACTIONS = {ActionType.SITE_VISIT_BOOKING}


async def evaluate(db: AsyncIOMotorDatabase, req: GovernanceCheckRequest, consent: dict | None = None) -> GovernanceDecision:
    checks: list[RuleCheckResult] = []

    if req.action_type in _CALL_ACTIONS:
        checks.append(check_dnc(req.phone, MOCK_DNC_REGISTRY))
        checks.append(check_calling_hours(req.scheduled_at))
        checks.append(check_consent(req.channel or "call", consent or {}))

    if req.action_type in _MESSAGE_ACTIONS:
        checks.append(check_consent(req.channel, consent or {}))
        if req.action_type == ActionType.WHATSAPP_SEND:
            checks.append(check_dlt_template(req.template_id, MOCK_DLT_TEMPLATE_REGISTRY))
        if req.projects_missing_rera is not None:
            checks.append(check_rera_disclosure(req.projects_missing_rera))

    if req.action_type == ActionType.QUOTATION_DISPATCH:
        checks.append(check_discount_threshold(req.discount_pct))

    if req.action_type == ActionType.DEAL_STAGE_CHANGE:
        checks.append(check_high_value_deal(req.deal_value))

    if req.action_type in _OFFICE_HOURS_ACTIONS:
        checks.append(check_calling_hours(req.scheduled_at))

    decision, human_approval_required = _assemble_decision(req.action_type, checks)

    entry = await write_entry(
        db,
        action_type=req.action_type.value,
        proposed_by=req.proposed_by,
        decision=decision,
        rules_checked=checks,
        human_approval_required=human_approval_required,
        subject_lead_id=req.lead_id,
        subject_deal_id=req.deal_id,
    )

    return GovernanceDecision(
        decision=decision,
        rules_checked=checks,
        human_approval_required=human_approval_required,
        audit_log_entry_id=entry.id,
    )


# Rules whose failure means "needs a human decision", not "permanently blocked" —
# distinct from a hard rule like DNC, which is a flat block with no override.
_ESCALATABLE_RULES = {"discount_threshold", "high_value_deal_gate"}


def _assemble_decision(action_type: ActionType, checks: list[RuleCheckResult]) -> tuple[Decision, bool]:
    failed = [c for c in checks if not c.result]
    if not failed:
        return Decision.ALLOWED, False

    if all(f.rule in _ESCALATABLE_RULES for f in failed):
        return Decision.ESCALATED, True

    return Decision.BLOCKED, False
