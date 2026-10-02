"""Lead Score (FR-LEAD-006) and Win Probability (FR-LEAD-007) —
deterministic, explainable functions over real signals already captured
elsewhere in the system (stage, consent, touchpoint count, preferences,
site-visit feedback). No LLM is configured, so this is not a learned
model — every input is a fact already on the Lead/Deal record, never a
guess, and the mapping itself is a fixed, documented table rather than a
black box.
"""
from app.services.lead.schemas import LeadStage

# Recomputed on every stage transition or site visit outcome per
# FR-LEAD-007. A monotonically increasing base rate through the pipeline,
# zeroed out once Lost.
STAGE_WIN_PROBABILITY: dict[LeadStage, int] = {
    LeadStage.NEW: 5,
    LeadStage.CONTACT_ATTEMPTED: 8,
    LeadStage.CONTACTED: 15,
    LeadStage.QUALIFIED: 25,
    LeadStage.SITE_VISIT_SCHEDULED: 35,
    LeadStage.SITE_VISIT_COMPLETED: 45,
    LeadStage.QUOTATION_SENT: 62,
    LeadStage.QUOTATION_APPROVED: 78,
    LeadStage.BOOKED: 90,
    LeadStage.WON: 100,
    LeadStage.NURTURING: 10,
    LeadStage.LOST: 0,
}

_INTEREST_LEVEL_ADJUSTMENT = {"high": 15, "medium": 0, "low": -15}


def compute_win_probability(stage: LeadStage, feedback_interest_level: str | None = None) -> int:
    base = STAGE_WIN_PROBABILITY[stage]
    if stage == LeadStage.LOST:
        return 0
    adjustment = _INTEREST_LEVEL_ADJUSTMENT.get((feedback_interest_level or "").lower(), 0)
    return max(0, min(100, base + adjustment))


# FR-LEAD-006 — recomputed after every logged interaction (a qualification
# call attempt, a new touchpoint, a site visit outcome). Stage carries most
# of the signal (a Lead further into the funnel is more engaged, by
# definition); consent/preferences/touchpoints are real evidence of intent
# on top of that, each capped so no single factor can dominate.
_STAGE_SCORE_POINTS: dict[LeadStage, int] = {
    LeadStage.NEW: 5,
    LeadStage.CONTACT_ATTEMPTED: 15,
    LeadStage.CONTACTED: 30,
    LeadStage.QUALIFIED: 45,
    LeadStage.SITE_VISIT_SCHEDULED: 55,
    LeadStage.SITE_VISIT_COMPLETED: 65,
    LeadStage.QUOTATION_SENT: 80,
    LeadStage.QUOTATION_APPROVED: 88,
    LeadStage.BOOKED: 95,
    LeadStage.WON: 100,
    LeadStage.NURTURING: 20,
    LeadStage.LOST: 0,
}
_MAX_TOUCHPOINT_BONUS = 15
_CONSENT_BONUS = 10
_PREFERENCES_BONUS = 10


def compute_lead_score(
    stage: LeadStage, *, has_any_consent: bool, has_any_preference: bool, pre_lead_count: int
) -> int:
    if stage == LeadStage.LOST:
        return 0
    score = _STAGE_SCORE_POINTS[stage]
    score += min(_MAX_TOUCHPOINT_BONUS, pre_lead_count * 3)
    if has_any_consent:
        score += _CONSENT_BONUS
    if has_any_preference:
        score += _PREFERENCES_BONUS
    return max(0, min(100, score))
