"""Governance audit log — Database_Design_V1.md §4.11, FR-GOV-009/010.

Insert-only by design: this module intentionally exposes no update or
delete function. If a correction is ever needed, write a new compensating
entry — never edit history. This is what makes immutability enforceable at
the data-access layer, not just by convention (per Database Design's own
note on this collection).
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.governance.schemas import (
    AuditLogEntry,
    Decision,
    GovernanceSummary,
    RuleCheckResult,
    RuleFailureCount,
)


async def write_entry(
    db: AsyncIOMotorDatabase,
    *,
    action_type: str,
    proposed_by: str,
    decision: Decision,
    rules_checked: list[RuleCheckResult],
    human_approval_required: bool,
    subject_lead_id: str | None = None,
    subject_deal_id: str | None = None,
    subject_campaign_id: str | None = None,
    approver_id: str | None = None,
    approval_decision: str | None = None,
) -> AuditLogEntry:
    now = datetime.now(timezone.utc)
    doc = {
        "action_type": action_type,
        "proposed_by": proposed_by,
        "subject_lead_id": subject_lead_id,
        "subject_deal_id": subject_deal_id,
        "subject_campaign_id": subject_campaign_id,
        "rules_checked": [r.model_dump() for r in rules_checked],
        "decision": decision.value,
        "human_approval_required": human_approval_required,
        "approver_id": approver_id,
        "approval_decision": approval_decision,
        "timestamp": now,
    }
    result = await db.governance_audit_log.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _to_entry(doc)


async def list_entries(
    db: AsyncIOMotorDatabase,
    *,
    lead_id: str | None = None,
    campaign_id: str | None = None,
    decision: str | None = None,
    limit: int = 50,
) -> list[AuditLogEntry]:
    query: dict = {}
    if lead_id:
        query["subject_lead_id"] = lead_id
    if campaign_id:
        query["subject_campaign_id"] = campaign_id
    if decision:
        query["decision"] = decision
    cursor = db.governance_audit_log.find(query).sort("timestamp", -1).limit(limit)
    return [_to_entry(doc) async for doc in cursor]


async def get_summary(db: AsyncIOMotorDatabase) -> GovernanceSummary:
    """Aggregate stats over the FULL audit log (not the 50-row page
    `list_entries` returns) — powers the Governance dashboard's KPI cards
    and rule-failure breakdown. Counts only, never fabricated."""
    total = await db.governance_audit_log.count_documents({})
    allowed = await db.governance_audit_log.count_documents({"decision": Decision.ALLOWED.value})
    blocked = await db.governance_audit_log.count_documents({"decision": Decision.BLOCKED.value})
    escalated = await db.governance_audit_log.count_documents({"decision": Decision.ESCALATED.value})
    pending = await db.governance_audit_log.count_documents(
        {"human_approval_required": True, "approval_decision": None}
    )

    rule_failure_counts: dict[str, int] = {}
    cursor = db.governance_audit_log.find({}, {"rules_checked": 1})
    async for doc in cursor:
        for rule in doc.get("rules_checked", []):
            if not rule.get("result"):
                rule_failure_counts[rule["rule"]] = rule_failure_counts.get(rule["rule"], 0) + 1

    return GovernanceSummary(
        total_entries=total,
        allowed_count=allowed,
        blocked_count=blocked,
        escalated_count=escalated,
        pending_human_approval_count=pending,
        rule_failure_counts=[
            RuleFailureCount(rule=rule, failure_count=count)
            for rule, count in sorted(rule_failure_counts.items(), key=lambda kv: -kv[1])
        ],
    )


def _to_entry(doc: dict) -> AuditLogEntry:
    return AuditLogEntry(
        id=str(doc["_id"]),
        action_type=doc["action_type"],
        proposed_by=doc["proposed_by"],
        subject_lead_id=doc.get("subject_lead_id"),
        subject_deal_id=doc.get("subject_deal_id"),
        subject_campaign_id=doc.get("subject_campaign_id"),
        rules_checked=[RuleCheckResult(**r) for r in doc["rules_checked"]],
        decision=Decision(doc["decision"]),
        human_approval_required=doc["human_approval_required"],
        approver_id=doc.get("approver_id"),
        approval_decision=doc.get("approval_decision"),
        timestamp=doc["timestamp"],
    )
