"""Reading the site head's review and the lead's feedback together — pure,
deterministic, no LLM. The LLM only writes the human-readable summary; this
decides what the reviews MEAN.

Scale: both reviewers are mapped to -2 … +2. Disagreement is never guessed
away — it goes to a person.
"""
from dataclasses import dataclass

HEAD_SCORE = {"loved": 2, "went_well": 1, "neutral": 0, "may_revisit": 0, "didnt_go_well": -2}


def lead_signal(rating: int | None, intent: str | None) -> int | None:
    """The lead's reading, -2 … +2, from their star rating nudged by whether
    they say they're likely to move forward. None if they gave no feedback."""
    if rating is None:
        return None
    base = {5: 2, 4: 1, 3: 0, 2: -1, 1: -2}.get(int(rating), 0)
    if intent == "yes":
        base += 1
    elif intent == "no":
        base -= 1
    return max(-2, min(2, base))


@dataclass(frozen=True)
class Evaluation:
    outcome: str   # positive | neutral | negative | revisit | conflict
    method: str    # both | site_head_only
    reason: str


def evaluate_reviews(head_outcome: str, lead_rating: int | None, lead_intent: str | None) -> Evaluation:
    hs = HEAD_SCORE[head_outcome]
    ls = lead_signal(lead_rating, lead_intent)
    method = "site_head_only" if ls is None else "both"

    if head_outcome == "may_revisit":
        return Evaluation("revisit", method, "The site head thinks the lead may want to visit again.")
    if ls is not None and ((hs >= 1 and ls <= -1) or (hs <= -1 and ls >= 1)):
        return Evaluation("conflict", method, "The site head's and the lead's views of the visit disagree.")
    if hs <= -1 and (ls is None or ls <= 0):
        return Evaluation("negative", method, "The visit did not go well" + (" for either side." if ls is not None else " (site head's view)."))
    if ls is not None and ls <= -1 and hs <= 0:
        return Evaluation("negative", method, "The lead was not happy with the visit.")
    if (hs >= 1 and (ls is None or ls >= 0)) or (hs >= 0 and ls is not None and ls >= 1):
        return Evaluation("positive", method, "Both views are positive." if ls is not None else "The site head's view is positive.")
    return Evaluation("neutral", method, "The visit was lukewarm — no clear interest either way.")
