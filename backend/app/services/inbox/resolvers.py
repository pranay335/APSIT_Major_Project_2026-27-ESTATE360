"""Resolvers: what each inbox decision actually does. Later phases register
theirs here (confirm a quotation PDF, confirm a booking, review mismatch …)."""
from app.services.inbox.service import register_resolver
from app.services.lead.schemas import LeadStage
from app.services.lead.stage_actions import change_lead_stage

FOLLOWUPS_EXHAUSTED = "followups_exhausted"


async def _followups_exhausted(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "mark_lost":
        await change_lead_stage(db, str(esc["lead_id"]), LeadStage.LOST, actor=actor)
        return "Lead marked as Lost."
    return "Left in Nurturing; no more automatic follow-ups."


register_resolver(FOLLOWUPS_EXHAUSTED, _followups_exhausted)
