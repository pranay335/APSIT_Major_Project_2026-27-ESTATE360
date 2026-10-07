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
_INTENT_ADJUSTMENT = {"interested": 5, "not_interested": -5}

# Nothing is known about a lead until someone has actually spoken to them, so
# Lead Score and Win Probability stay hidden until the first contact.
PRE_CONTACT_STAGES = {LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED}


def scores_unlocked(stage: LeadStage) -> bool:
    return stage not in PRE_CONTACT_STAGES


def win_probability_factors(
    stage: LeadStage, feedback_interest_level: str | None = None, intent: str | None = None
) -> list[dict]:
    """Each factor: label, points, detail. Points sum (clamped 0-100) to the
    Win Probability; a Lost lead is always 0."""
    if stage == LeadStage.LOST:
        return [{"key": "stage", "label": "Pipeline stage", "points": 0, "detail": "Lead is Lost"}]
    factors = [{"key": "stage", "label": "Pipeline stage", "points": STAGE_WIN_PROBABILITY[stage], "detail": f"Base rate for {stage.value}"}]
    level = (feedback_interest_level or "").lower()
    if level in _INTEREST_LEVEL_ADJUSTMENT:
        factors.append({
            "key": "site_visit_interest", "label": "Site-visit interest",
            "points": _INTEREST_LEVEL_ADJUSTMENT[level], "detail": f"Buyer showed {level} interest at the visit",
        })
    if intent in _INTENT_ADJUSTMENT:
        factors.append({
            "key": "conversation_intent", "label": "Conversation intent",
            "points": _INTENT_ADJUSTMENT[intent], "detail": "Said they were " + intent.replace("_", " ") + " in the AI conversation",
        })
    return factors


def compute_win_probability(
    stage: LeadStage, feedback_interest_level: str | None = None, intent: str | None = None
) -> int:
    total = sum(f["points"] for f in win_probability_factors(stage, feedback_interest_level, intent))
    return max(0, min(100, total))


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


_INTENT_SCORE = {"interested": 10, "call_back": 5}


def lead_score_factors(
    stage: LeadStage, *, has_any_consent: bool, has_any_preference: bool, pre_lead_count: int, intent: str | None = None
) -> list[dict]:
    """Each factor: label, points, max, detail. Points sum (clamped 0-100)
    to the Lead Score; a Lost lead is always 0."""
    if stage == LeadStage.LOST:
        return [{"key": "stage", "label": "Pipeline stage", "points": 0, "max": 100, "detail": "Lead is Lost"}]
    touch = min(_MAX_TOUCHPOINT_BONUS, pre_lead_count * 3)
    return [
        {"key": "stage", "label": "Pipeline stage", "points": _STAGE_SCORE_POINTS[stage], "max": 100,
         "detail": f"Lead is at {stage.value}"},
        {"key": "touchpoints", "label": "Engagement touchpoints", "points": touch, "max": _MAX_TOUCHPOINT_BONUS,
         "detail": f"{pre_lead_count} tagged touchpoint(s), 3 points each"},
        {"key": "consent", "label": "Contact consent", "points": _CONSENT_BONUS if has_any_consent else 0, "max": _CONSENT_BONUS,
         "detail": "Consent granted on at least one channel" if has_any_consent else "No consent captured"},
        {"key": "preferences", "label": "Preferences shared", "points": _PREFERENCES_BONUS if has_any_preference else 0,
         "max": _PREFERENCES_BONUS,
         "detail": "Budget, configuration or location captured" if has_any_preference else "No preferences captured yet"},
        {"key": "conversation_intent", "label": "Conversation intent", "points": _INTENT_SCORE.get(intent or "", 0), "max": 10,
         "detail": f"Said {intent.replace('_', ' ')} in the AI conversation" if intent in _INTENT_SCORE else "No positive intent recorded"},
    ]


def compute_lead_score(
    stage: LeadStage, *, has_any_consent: bool, has_any_preference: bool, pre_lead_count: int, intent: str | None = None
) -> int:
    total = sum(
        f["points"]
        for f in lead_score_factors(
            stage, has_any_consent=has_any_consent, has_any_preference=has_any_preference,
            pre_lead_count=pre_lead_count, intent=intent,
        )
    )
    return max(0, min(100, total))
