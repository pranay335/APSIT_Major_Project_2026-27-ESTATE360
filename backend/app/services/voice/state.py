"""Voice Conversation State, Slot Tracking & Question Ledger.
Phase 3 — Deterministic conversational state management for the Estate360 Voice AI pipeline.
"""
from enum import Enum
import re
from typing import Any

from pydantic import BaseModel, Field

from app.services.lead.schemas import LeadStage
from app.services.voice.vocabulary import (
    fuzzy_location,
    hinglish_to_digits,
    infer_asked_slot,
    match_location_alias,
    normalise_units,
    pick_bhk_by_ordinal,
    strip_fillers,
)


class QualificationSlot(str, Enum):
    """Core qualification slots for the Estate360 conversation flow."""
    CONFIGURATION = "configuration"
    BUDGET = "budget"
    LOCATION = "location"
    TIMELINE = "timeline"


CORE_QUALIFICATION_SLOTS: list[str] = [
    QualificationSlot.CONFIGURATION.value,
    QualificationSlot.BUDGET.value,
    QualificationSlot.LOCATION.value,
    QualificationSlot.TIMELINE.value,
]


class ConversationGoal(str, Enum):
    """High-level conversation goals."""
    QUALIFICATION = "qualification"
    PROPERTY_DISCOVERY = "property_discovery"
    SITE_VISIT = "site_visit"
    HUMAN_ESCALATION = "human_escalation"
    RESEARCH_REQUIREMENTS_CHANGED = "research_requirements_changed"
    CLOSING = "closing"



class SlotStatus(BaseModel):
    """Tracks state and history for an individual qualification slot."""
    slot: str
    asked: bool = False
    answered: bool = False
    attempts: int = 0
    last_asked_turn: int | None = None
    last_answered_turn: int | None = None


class QuestionLedger(BaseModel):
    """Application-managed ledger tracking qualification questions asked and answered."""
    configuration: SlotStatus = Field(default_factory=lambda: SlotStatus(slot=QualificationSlot.CONFIGURATION.value))
    budget: SlotStatus = Field(default_factory=lambda: SlotStatus(slot=QualificationSlot.BUDGET.value))
    location: SlotStatus = Field(default_factory=lambda: SlotStatus(slot=QualificationSlot.LOCATION.value))
    timeline: SlotStatus = Field(default_factory=lambda: SlotStatus(slot=QualificationSlot.TIMELINE.value))

    def get_status(self, slot_name: str) -> SlotStatus:
        name = slot_name.lower().strip()
        if hasattr(self, name):
            return getattr(self, name)
        raise KeyError(f"Unknown slot: {slot_name}")

    def __getitem__(self, slot_name: str) -> SlotStatus:
        return self.get_status(slot_name)

    def record_question_asked(self, slot_name: str, turn: int | None = None) -> None:
        slot = self.get_status(slot_name)
        slot.asked = True
        slot.attempts += 1
        slot.last_asked_turn = turn

    def record_answer_received(self, slot_name: str, turn: int | None = None) -> None:
        slot = self.get_status(slot_name)
        slot.answered = True
        slot.last_answered_turn = turn

    def is_asked(self, slot_name: str) -> bool:
        return self.get_status(slot_name).asked

    def is_answered(self, slot_name: str) -> bool:
        return self.get_status(slot_name).answered


class ConversationState(BaseModel):
    """Structured voice conversation state managed by application logic."""
    session_id: str | None = None
    lead_id: str | None = None
    stage: LeadStage = LeadStage.NEW
    goal: str = ConversationGoal.QUALIFICATION.value
    budget_min: float | None = None
    budget_max: float | None = None
    configuration: str | None = None
    location: str | None = None
    timeline: str | None = None
    disclosure_confirmed: bool = False
    current_question: str | None = None
    last_user_utterance: str | None = None
    last_assistant_response: str | None = None
    turn_count: int = 0
    question_ledger: QuestionLedger = Field(default_factory=QuestionLedger)
    uncertainty_detected: bool = False
    conversation_summary: str | None = None
    # Phase 12 — Site visit state
    selected_property_id: str | None = None
    site_visit_date: str | None = None
    site_visit_time: str | None = None
    site_visit_status: str | None = None
    site_visit_confirmation_pending: bool = False
    # Phase 14 — Requirement changes & re-search state
    requirements_changed: bool = False
    not_interested: bool = False
    opt_out: bool = False
    # Phase 15 - Closing line deduplication guard
    brochure_dispatched: bool = False
    # Per-turn idempotency: the same caller turn must update slots and the ask-ledger once, however many layers
    # (voice handler, agent, CLI) ask for it.
    ingested_turn_key: str | None = None
    question_turn_key: str | None = None

    def invalidate_for_requirement_change(self) -> None:
        """Controlled invalidation when customer changes requirements during later conversation stages.
        Invalidates stale recommendations, clears selected property and pending site visits,
        and sets goal to property_search.
        """
        self.selected_property_id = None
        self.site_visit_date = None
        self.site_visit_time = None
        self.site_visit_status = None
        self.site_visit_confirmation_pending = False
        self.requirements_changed = True
        self.goal = "property_search"


    def to_customer_state_dict(self) -> dict[str, Any]:
        """Maps conversation state to Estate360 CustomerState fields."""
        config_pref = None
        if self.configuration:
            try:
                from app.services.knowledge.schemas import Configuration
                config_pref = Configuration(self.configuration)
            except Exception:
                config_pref = None

        return {
            "stage": self.stage,
            "budget_min": self.budget_min,
            "budget_max": self.budget_max,
            "configuration_preference": config_pref,
            "location_preference": self.location,
            "memory_summary": (
                f"Requirements: {self.configuration or 'any'} home in {self.location or 'any area'}, "
                f"budget {self.format_budget_display()}, timeline {self.timeline or 'unspecified'}."
            ),
        }

    def format_budget_display(self) -> str:
        """User-friendly INR budget representation."""
        if self.budget_min and self.budget_max:
            min_str = f"₹{self.budget_min/1e7:.2g} crore" if self.budget_min >= 1e7 else f"₹{self.budget_min/1e5:.0f} lakh"
            max_str = f"₹{self.budget_max/1e7:.2g} crore" if self.budget_max >= 1e7 else f"₹{self.budget_max/1e5:.0f} lakh"
            return f"{min_str} to {max_str}"
        elif self.budget_max:
            if self.budget_max >= 1e7:
                cr = self.budget_max / 1e7
                cr_str = f"{cr:.2g}" if cr != int(cr) else f"{int(cr)}"
                return f"up to ₹{cr_str} crore"
            else:
                return f"up to ₹{int(self.budget_max/1e5)} lakh"
        elif self.budget_min:
            if self.budget_min >= 1e7:
                cr = self.budget_min / 1e7
                cr_str = f"{cr:.2g}" if cr != int(cr) else f"{int(cr)}"
                return f"from ₹{cr_str} crore"
            else:
                return f"from ₹{int(self.budget_min/1e5)} lakh"
        return "unknown"


# ─── Common Mumbai / MMR Locality Keywords (sorted longest first to avoid partial matches) ──
_KNOWN_LOCATIONS = sorted([
    "Thane", "Mumbai", "Powai", "Andheri", "Bandra", "Kalyan", "Dombivli",
    "Navi Mumbai", "Borivali", "Goregaon", "Malad", "Mulund", "Kandivali",
    "Chembur", "Ghatkopar", "Worli", "Dadar", "BKC", "Kurla", "Colaba",
    "Khar", "Santacruz", "Vile Parle", "Jogeshwari", "Mira Road", "Bhayandar",
    "Panvel", "Vashi", "Airoli", "Ghansoli", "Kopar Khairane", "Nerul",
    "Belapur", "Kharghar", "Ulwe", "Dronagiri", "Taloja", "Badlapur",
    "Ambernath", "Bhiwandi", "Vasai", "Virar", "Palghar", "Lower Parel",
    "Mahalaxmi", "Prabhadevi", "Parel", "Byculla", "South Mumbai", "Central Mumbai"
], key=len, reverse=True)

KNOWN_LOCATIONS = _KNOWN_LOCATIONS  # public name, for the speech-to-text keyword list


MAX_ASKS_PER_SLOT = 3

_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split()
)}
_TENS = {w: 10 * i for i, w in enumerate(
    "x x twenty thirty forty fifty sixty seventy eighty ninety".split()
) if w != "x"}
_DIGIT_WORDS = "zero|one|two|three|four|five|six|seven|eight|nine"
_WORD_NUMBER = re.compile(
    r"\b(?:(?P<tens>" + "|".join(_TENS) + r")(?:[\s-]+(?P<tone>one|two|three|four|five|six|seven|eight|nine))?"
    r"|(?P<ones>" + "|".join(sorted(_ONES, key=len, reverse=True)) + r"))\b"
    r"(?:\s+point(?P<dec>(?:\s+(?:" + _DIGIT_WORDS + r"))+))?",
    re.IGNORECASE,
)
_AMOUNT = re.compile(
    r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(cr|crore|crores|lakh|lakhs|lac|lacs)\b", re.IGNORECASE
)
_YEARS = re.compile(r"\b(?:within|in|next)\s+(?:the\s+next\s+)?(\d+)\s+years?\b", re.IGNORECASE)
_MIN_CUES = re.compile(r"\b(above|over|at least|minimum|min|starts? from|starting from)\b", re.IGNORECASE)
_MAX_CUES = re.compile(
    r"\b(under|below|up to|upto|within|max|maximum|go up to|not more than|no more than|at most)\b", re.IGNORECASE
)


def _word_number_to_digits(match: re.Match) -> str:
    if match.group("tens"):
        value = _TENS[match.group("tens").lower()] + (_ONES[match.group("tone").lower()] if match.group("tone") else 0)
    else:
        value = _ONES[match.group("ones").lower()]
    if match.group("dec"):
        return f"{value}." + "".join(str(_ONES[w.lower()]) for w in match.group("dec").split())
    return str(value)


def normalize_spoken_numbers(text: str) -> str:
    """Speech-to-text gives 'three crore', 'one point two crore', 'six core' (sic), 'two c r', 'two b h k', 'do crore'
    rather than '3 crore' / '2 BHK'.

    Rewrites number words (English and Hinglish) as digits and mis-heard or spelled-out units as crore / BHK so the
    regex slot extractors below work on spoken input. The unit tables live in vocabulary.py."""
    text = hinglish_to_digits(text)
    text = _WORD_NUMBER.sub(_word_number_to_digits, text)
    text = re.sub(r"(\d+)\s+and\s+a\s+half\b", lambda m: f"{m.group(1)}.5", text, flags=re.IGNORECASE)
    return normalise_units(text)


def _extract_budget(raw_text: str) -> dict[str, Any]:
    """Classifies each stated amount as a minimum, maximum or plain figure from the words just before it."""
    found: list[tuple[str, float]] = []
    prev_end = 0
    for m in _AMOUNT.finditer(raw_text):
        context = raw_text[max(prev_end, m.start() - 40):m.start()]
        prev_end = m.end()
        min_cue = [c.start() for c in _MIN_CUES.finditer(context)]
        max_cue = [c.start() for c in _MAX_CUES.finditer(context)]
        kind = "plain"
        if min_cue or max_cue:
            kind = "min" if (max(min_cue, default=-1) > max(max_cue, default=-1)) else "max"
        value = float(m.group(1)) * (1e7 if "cr" in m.group(2).lower() else 1e5)
        found.append((kind, value))

    mins = [v for k, v in found if k == "min"]
    maxs = [v for k, v in found if k == "max"]
    plain = [v for k, v in found if k == "plain"]
    patch: dict[str, Any] = {}
    if mins:
        patch["budget_min"] = mins[-1]
    if maxs:
        patch["budget_max"] = maxs[-1]
        if not mins:
            patch["budget_min"] = None  # a stated ceiling replaces any earlier floor
    if plain and not mins and not maxs:
        if len(plain) >= 2:
            patch["budget_min"], patch["budget_max"] = min(plain[:2]), max(plain[:2])
        else:
            patch["budget_max"] = plain[0]
    return patch


def extract_slots_from_text(
    text: str, pending: str | None = None, previous_assistant: str | None = None,
) -> dict[str, Any]:
    """Fast, deterministic slot extraction from user utterances.

    Extracts configuration, budget (min/max), location, and timeline without blocking
    on an external LLM request. Avoids hardcoding vague/uncertain expressions as hard constraints.

    `pending` is the slot the agent asked about last turn and `previous_assistant` what it said: a bare "1.5",
    "two" or "the first" is the answer to that question, and is read as such.
    """
    patch: dict[str, Any] = {}
    if not text:
        return patch

    raw_text = strip_fillers(normalize_spoken_numbers(text.strip()))

    # 0. Disinterest and Opt-out Detection
    if re.search(r"\b(stop calling|don'?t call|do not call|remove my number|delete my number|unsubscribe|leave me alone)\b", raw_text, re.IGNORECASE):
        patch["opt_out"] = True
        patch["not_interested"] = True
        return patch
    elif re.search(r"\b(not interested|no interest|no need|not looking|already bought|already purchased|wrong number|don'?t want|dont want|not required|no thank you|no thanks)\b", raw_text, re.IGNORECASE):
        patch["not_interested"] = True
        return patch

    # 1. Configuration (e.g. 1BHK, 2 BHK, 3 bedroom, Studio, Villa, Penthouse)
    bhk_match = re.search(r'(?<![\d.])\b([1-5])\s*(?:bhk|b\.h\.k|bedroom|bed)\b', raw_text, re.IGNORECASE)
    if bhk_match:
        patch["configuration"] = f"{bhk_match.group(1)}BHK"
    elif re.search(r'\bstudio\b', raw_text, re.IGNORECASE):
        patch["configuration"] = "Studio"
    elif re.search(r'\bvilla\b', raw_text, re.IGNORECASE):
        patch["configuration"] = "Villa"
    elif re.search(r'\bpenthouse\b', raw_text, re.IGNORECASE):
        patch["configuration"] = "Penthouse"

    # 2. Location
    for loc in _KNOWN_LOCATIONS:
        pattern = rf'\b{re.escape(loc)}\b'
        if re.search(pattern, raw_text, re.IGNORECASE):
            patch["location"] = loc
            break
    if "location" not in patch:
        alias = match_location_alias(raw_text)
        if alias:
            patch["location"] = alias
    if "location" not in patch:
        near = fuzzy_location(raw_text, _KNOWN_LOCATIONS, pending_location=(pending == "location"))
        if near:
            patch["location"] = near
    if "location" not in patch:
        loc_prep_match = re.search(r'\b(?:in|at|near|around)\s+([A-Z][a-zA-Z]+)\b', raw_text)
        if loc_prep_match:
            candidate = loc_prep_match.group(1)
            stop_words = {"Estate360", "NEXUS", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"}
            if candidate not in stop_words:
                patch["location"] = candidate

    # 3. Budget & Uncertainty
    # If the user expresses uncertainty (e.g. "maybe around 1 crore", "not sure"),
    # do NOT falsely mark it as a hard confirmed constraint.
    is_uncertain = bool(re.search(r'\b(maybe|perhaps|not sure|might be|guessing)\b', raw_text, re.IGNORECASE))
    if is_uncertain:
        patch["uncertainty_detected"] = True

    if not is_uncertain:
        # Range: e.g. "80 lakh to 1 crore", "between 80 lakhs and 1.2 cr", "80 to 90 lakh"
        range_match = re.search(
            r'(?:between\s+)?(\d+(?:\.\d+)?)\s*(cr|crore|crores|lakh|lakhs|lac|lacs)?\s*(?:to|-|and)\s*(\d+(?:\.\d+)?)\s*(cr|crore|crores|lakh|lakhs|lac|lacs)',
            raw_text,
            re.IGNORECASE,
        )
        if range_match:
            val1 = float(range_match.group(1))
            unit1 = range_match.group(2)
            val2 = float(range_match.group(3))
            unit2 = range_match.group(4)

            # If unit1 omitted (e.g. "80 to 90 lakh"), inherit from unit2
            if not unit1:
                unit1 = unit2

            mult1 = 1e7 if unit1 and "cr" in unit1.lower() else 1e5
            mult2 = 1e7 if unit2 and "cr" in unit2.lower() else 1e5

            b1 = val1 * mult1
            b2 = val2 * mult2
            patch["budget_min"] = min(b1, b2)
            patch["budget_max"] = max(b1, b2)

        else:
            # "under 1.2 crore" / "at least 80 lakh" / "minimum 3 crore and maximum 6 crore" / "around 1 crore"
            patch.update(_extract_budget(raw_text))

    # 4. Timeline
    timeline_match = re.search(
        r'\bwithin\s+(?:the\s+next\s+)?(\d+|a|one)\s+months?\b',
        raw_text,
        re.IGNORECASE,
    )
    if timeline_match:
        val = timeline_match.group(1).lower()
        num_m = "1" if val in ("a", "one") else val
        patch["timeline"] = f"within {num_m} months"
    elif re.search(r'\b(\d+\s*[-–]\s*\d+\s+months?)\b', raw_text, re.IGNORECASE):
        m = re.search(r'\b(\d+\s*[-–]\s*\d+\s+months?)\b', raw_text, re.IGNORECASE)
        patch["timeline"] = m.group(1) if m else None
    elif re.search(r'\bnext\s+(\d+)\s+months?\b', raw_text, re.IGNORECASE):
        m = re.search(r'\bnext\s+(\d+)\s+months?\b', raw_text, re.IGNORECASE)
        patch["timeline"] = f"within {m.group(1)} months" if m else None
    elif re.search(r'\bin\s+(\d+)\s+months?\b', raw_text, re.IGNORECASE):
        m = re.search(r'\bin\s+(\d+)\s+months?\b', raw_text, re.IGNORECASE)
        patch["timeline"] = f"within {m.group(1)} months" if m else None
    elif years_match := _YEARS.search(raw_text):
        years = int(years_match.group(1))
        patch["timeline"] = "within 1 year" if years == 1 else f"within {years} years"
    elif re.search(r'\b(immediately|asap|ready to move(?: in)?)\b', raw_text, re.IGNORECASE):
        patch["timeline"] = "immediately"
    elif re.search(r'\b(just exploring|exploring|not in a hurry|casual)\b', raw_text, re.IGNORECASE):
        patch["timeline"] = "just exploring"
    elif re.search(r'\b(?:within\s+(?:a|1)\s+year|next\s+year)\b', raw_text, re.IGNORECASE):
        patch["timeline"] = "within 1 year"
    elif re.search(r'\bcouple of months\b', raw_text, re.IGNORECASE):
        patch["timeline"] = "within 2 months"
    elif bare_months := re.search(r'(?<![\d.])\b(\d{1,2})\s+months?\b', raw_text, re.IGNORECASE):
        patch["timeline"] = f"within {bare_months.group(1)} months"
    elif re.search(r'\bthis year\b', raw_text, re.IGNORECASE):
        patch["timeline"] = "within 1 year"
    elif by_month := re.search(
        r'\bby\s+(january|february|march|april|may|june|july|august|september|october|november|december)\b',
        raw_text, re.IGNORECASE,
    ):
        patch["timeline"] = f"by {by_month.group(1).capitalize()}"

    # 5. Site Visit Date/Time
    day_match = re.search(r'\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|this weekend|next weekend|weekend)\b', raw_text, re.IGNORECASE)
    if day_match:
        patch["site_visit_date"] = day_match.group(1).capitalize()
    
    # A bare digit is NOT a time ("1.5 crore", "2 BHK", "6 months" used to set site_visit_time and mark the visit
    # booked): it needs am/pm, a colon, or "at N" next to a day word.
    time_match = re.search(r'\b(\d{1,2}(?::\d{2})?\s*(?:am|pm)|\d{1,2}:\d{2}|morning|afternoon|evening)\b', raw_text, re.IGNORECASE)
    if not time_match and day_match:
        time_match = re.search(r'\bat\s+(\d{1,2})\b(?![\d.]|\s*(?:crore|lakh|months?|years?|bhk))', raw_text, re.IGNORECASE)
    if time_match and any(c.isdigit() for c in time_match.group(1)):
        patch["site_visit_time"] = time_match.group(1).upper()
    elif time_match and time_match.group(1).lower() in ("morning", "afternoon", "evening"):
        patch["site_visit_time"] = time_match.group(1).capitalize()

    # 6. Selected Property
    if re.search(r'\b(?:sea breeze|kharghar)\b', raw_text, re.IGNORECASE):
        patch["selected_property_id"] = "Estate360 Sea Breeze"
    elif re.search(r'\b(?:palm meadows|vashi)\b', raw_text, re.IGNORECASE):
        patch["selected_property_id"] = "Estate360 Palm Meadows"
    elif re.search(r'\b(?:grandeur|thane)\b', raw_text, re.IGNORECASE):
        patch["selected_property_id"] = "Estate360 Grandeur Thane"
    elif re.search(r'\b(?:skyline|powai)\b', raw_text, re.IGNORECASE):
        patch["selected_property_id"] = "Estate360 Skyline Towers"
    elif re.search(r'\b(?:prime vista|andheri)\b', raw_text, re.IGNORECASE):
        patch["selected_property_id"] = "Estate360 Prime Vista"

    if pending:
        _answer_pending_slot(patch, raw_text, pending, previous_assistant)

    return patch


_BARE_NUMBER = re.compile(
    r"\W*(?:(?:it'?s|its|it is|about|around|approximately|roughly|the|option)\s+)*(\d+(?:\.\d+)?)\W*", re.IGNORECASE
)


def _answer_pending_slot(patch: dict[str, Any], raw_text: str, pending: str, previous_assistant: str | None) -> None:
    """Read a short reply as the answer to the question just asked: a bare number, or 'the first one'.

    Only fills a slot the normal patterns left empty, so an explicit '2 crore' always wins."""
    bare = _BARE_NUMBER.fullmatch(raw_text.strip())
    value = float(bare.group(1)) if bare else None

    if pending == QualificationSlot.BUDGET.value and "budget_min" not in patch and "budget_max" not in patch:
        if value is not None:
            # Home prices here are quoted in crore, and in lakh below that: 1.5 -> 1.5 crore, 80 -> 80 lakh.
            if value < 20:
                patch["budget_max"] = value * 1e7
            elif value < 1000:
                patch["budget_max"] = value * 1e5
            elif value >= 100000:
                patch["budget_max"] = value
    elif pending == QualificationSlot.CONFIGURATION.value and "configuration" not in patch:
        if value is not None and value == int(value) and 1 <= value <= 5:
            patch["configuration"] = f"{int(value)}BHK"
        else:
            picked = pick_bhk_by_ordinal(raw_text, previous_assistant)
            if picked:
                patch["configuration"] = picked
    elif pending == QualificationSlot.TIMELINE.value and "timeline" not in patch:
        if value is not None and value == int(value) and 1 <= value <= 36:
            patch["timeline"] = f"within {int(value)} months"


def apply_state_patch(state: ConversationState, patch: dict[str, Any]) -> ConversationState:
    """Deterministically applies an extracted patch to the conversation state and updates the ledger."""
    if not patch:
        return state

    if patch.get("opt_out"):
        state.opt_out = True
        state.not_interested = True
    elif patch.get("not_interested"):
        state.not_interested = True

    if patch.get("configuration") is not None:
        state.configuration = patch["configuration"]
        state.question_ledger.record_answer_received(QualificationSlot.CONFIGURATION.value, state.turn_count)

    if patch.get("location") is not None:
        state.location = patch["location"]
        state.question_ledger.record_answer_received(QualificationSlot.LOCATION.value, state.turn_count)

    budget_updated = False
    if "budget_min" in patch:
        state.budget_min = patch["budget_min"]
        budget_updated = True
    if "budget_max" in patch and patch["budget_max"] is not None:
        state.budget_max = patch["budget_max"]
        budget_updated = True

    if budget_updated or (state.budget_min is not None or state.budget_max is not None):
        if budget_updated:
            state.question_ledger.record_answer_received(QualificationSlot.BUDGET.value, state.turn_count)
    if state.budget_min is not None and state.budget_max is not None and state.budget_min > state.budget_max:
        state.budget_min = None  # the newer figure wins; a floor above the ceiling is a stale leftover

    if patch.get("timeline") is not None:
        state.timeline = patch["timeline"]
        state.question_ledger.record_answer_received(QualificationSlot.TIMELINE.value, state.turn_count)

    if "uncertainty_detected" in patch:
        state.uncertainty_detected = bool(patch["uncertainty_detected"])
        
    if patch.get("selected_property_id"):
        state.selected_property_id = patch["selected_property_id"]
    if patch.get("site_visit_date"):
        state.site_visit_date = patch["site_visit_date"]
        state.site_visit_status = "booked"
    if patch.get("site_visit_time"):
        state.site_visit_time = patch["site_visit_time"]
        state.site_visit_status = "booked" 

    if patch.get("stage") is not None:
        state.stage = patch["stage"]
    if patch.get("goal") is not None:
        state.goal = patch["goal"]
    if patch.get("disclosure_confirmed") is not None:
        state.disclosure_confirmed = patch["disclosure_confirmed"]

    return state


def detect_requirement_change(text: str, state: ConversationState) -> bool:
    """Deterministically detects if the user is changing their previous search requirements or asking to re-search."""
    if not text:
        return False
    lower = text.strip().lower()

    # Explicit change phrasing
    if re.search(
        r'\b(actually|instead|change (?:my|the)?\s*(?:budget|requirement|configuration|location|preference)|'
        r'search again|look again|find something else|different configuration|different property|'
        r'different location|another location|show me .* instead|forget the|not looking for)\b',
        lower,
    ):
        return True

    # If already qualified and user specifies a new configuration, location, or budget
    if state.stage == LeadStage.QUALIFIED:
        # Check if text contains a configuration different from current
        bhk_match = re.search(r'\b([1-5])\s*(?:bhk|b\.h\.k|bedroom|bed)\b', lower)
        if bhk_match:
            new_conf = f"{bhk_match.group(1)}BHK"
            if state.configuration and state.configuration.upper() != new_conf.upper():
                return True
        elif "studio" in lower and state.configuration != "Studio":
            return True
        elif "villa" in lower and state.configuration != "Villa":
            return True
        elif "penthouse" in lower and state.configuration != "Penthouse":
            return True

        # Check if text mentions a known location different from current
        for loc in _KNOWN_LOCATIONS:
            if re.search(rf'\b{re.escape(loc)}\b', lower, re.IGNORECASE):
                if state.location and state.location.lower() != loc.lower():
                    return True

        # Check if budget change is stated (e.g. "budget is only 1.5 crore", "budget is 80 lakh now")
        if re.search(r'\b(?:budget is|budget now|only|max budget|reduce budget to|increase budget to)\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(cr|crore|crores|lakh|lakhs|lac|lacs)\b', lower):
            return True

    return False



def get_missing_slots(state: ConversationState) -> list[str]:
    """Deterministically returns remaining unanswered qualification slots."""
    missing: list[str] = []

    if state.configuration is None and not state.question_ledger.is_answered(QualificationSlot.CONFIGURATION.value):
        missing.append(QualificationSlot.CONFIGURATION.value)

    budget_known = (state.budget_min is not None or state.budget_max is not None) or state.question_ledger.is_answered(QualificationSlot.BUDGET.value)
    if not budget_known:
        missing.append(QualificationSlot.BUDGET.value)

    if state.location is None and not state.question_ledger.is_answered(QualificationSlot.LOCATION.value):
        missing.append(QualificationSlot.LOCATION.value)

    if state.timeline is None and not state.question_ledger.is_answered(QualificationSlot.TIMELINE.value):
        missing.append(QualificationSlot.TIMELINE.value)

    return missing


def get_next_question_target(state: ConversationState, ledger: QuestionLedger | None = None) -> str | None:
    """Selects the next missing qualification slot according to priority order.

    Ensures that already answered slots are NEVER re-asked.
    """
    active_ledger = ledger if ledger is not None else state.question_ledger
    missing = get_missing_slots(state)

    for slot in missing:
        if active_ledger.is_answered(slot):
            continue
        # A caller who has not answered after several asks (noisy line, evasive) is moved on,
        # not interrogated; a human can follow up on the gap.
        if active_ledger.get_status(slot).attempts >= MAX_ASKS_PER_SLOT:
            continue
        return slot

    return None


def get_exhausted_slots(state: ConversationState) -> list[str]:
    """Slots still missing that the agent has asked about MAX_ASKS_PER_SLOT times and is moving on from."""
    return [
        slot for slot in get_missing_slots(state)
        if state.question_ledger.get_status(slot).attempts >= MAX_ASKS_PER_SLOT
    ]


def _turn_key(state: ConversationState, utterance: str | None) -> str:
    return f"{state.turn_count}|{(utterance or '').strip()}"


def ingest_user_utterance(state: ConversationState, utterance: str, *, extract: bool = True) -> dict[str, Any]:
    """Read the caller's words into the state, once per turn. Returns the patch that was applied.

    The voice handler, the qualification agent and the CLI all used to run their own copy of
    extract -> patch -> ask-ledger for every turn, so each turn was counted twice and slots hit the ask cap in
    two turns. Calling this again for the same turn is a no-op. `extract=False` is for scripted calls (a property
    call) where what the lead says must not rewrite their stored preferences.
    The reply is read against the question asked last turn (`current_question`) and what the agent said.
    """
    state.last_user_utterance = utterance
    key = _turn_key(state, utterance)
    if state.ingested_turn_key == key:
        return {}
    state.ingested_turn_key = key
    # What the agent actually asked last turn: read from its words, else what the plan said it would ask.
    # The ledger counts THAT. Counting the planned slot charged asks that never happened (the agent asked about
    # area and budget while the plan said configuration), so a slot hit the cap before it was ever asked.
    asked = infer_asked_slot(state.last_assistant_response) or state.current_question
    if asked and (state.last_assistant_response or state.turn_count):
        state.question_ledger.record_question_asked(asked, state.turn_count)
    if not extract:
        return {}
    pending = asked
    patch = extract_slots_from_text(utterance, pending=pending, previous_assistant=state.last_assistant_response)
    apply_state_patch(state, patch)
    return patch


def question_target_for_prompt(state: ConversationState) -> str | None:
    """The target to put in the prompt: the one this turn already chose, else a fresh pick.

    Recomputing after `advance_question_target` recorded the ask is off by one (the slot can hit the cap just
    by being asked) and used to make the prompt claim nothing was left to ask."""
    if state.question_turn_key == _turn_key(state, state.last_user_utterance):
        return state.current_question
    return get_next_question_target(state)


def advance_question_target(state: ConversationState) -> str | None:
    """Pick what the agent should ask next, once per turn. Does not count an ask: asks are counted from what
    the agent actually said (see `ingest_user_utterance`), not from this plan.

    Safe to call from several layers: the second call for the same turn returns the same target."""
    key = _turn_key(state, state.last_user_utterance)
    if state.question_turn_key == key:
        return state.current_question
    state.question_turn_key = key
    target = get_next_question_target(state)
    state.current_question = target
    return target


def build_state_context_prompt(state: ConversationState) -> str:
    """Generates a compact, bounded structured state context for the LLM prompt.

    Ensures the LLM is explicitly informed of what information is known, what is answered,
    and what specific slot (if any) should be addressed next.
    """
    answered_slots: list[str] = []
    if state.configuration or state.question_ledger.is_answered(QualificationSlot.CONFIGURATION.value):
        answered_slots.append(QualificationSlot.CONFIGURATION.value)
    if state.location or state.question_ledger.is_answered(QualificationSlot.LOCATION.value):
        answered_slots.append(QualificationSlot.LOCATION.value)
    if (state.budget_min is not None or state.budget_max is not None) or state.question_ledger.is_answered(QualificationSlot.BUDGET.value):
        answered_slots.append(QualificationSlot.BUDGET.value)
    if state.timeline or state.question_ledger.is_answered(QualificationSlot.TIMELINE.value):
        answered_slots.append(QualificationSlot.TIMELINE.value)

    missing_slots = get_missing_slots(state)
    next_target = get_next_question_target(state)

    config_str = state.configuration or "unknown"
    loc_str = state.location or "unknown"
    budget_str = state.format_budget_display()
    timeline_str = state.timeline or "unknown"

    answered_block = "\n".join(f"- {slot}" for slot in answered_slots) if answered_slots else "- none"
    needed_block = f"- {next_target}" if next_target else "- none (all core qualification information collected)"

    guidance = (
        "IMPORTANT:\n"
        "Do not ask for information already present above.\n"
        "If the user has already provided multiple qualification fields in one message, "
        "acknowledge them naturally and ask only for the remaining relevant information."
    )
    if state.opt_out or state.not_interested:
        guidance = (
            "CRITICAL:\n"
            "The customer has stated they are NOT interested or requested to stop calling.\n"
            "Acknowledge politely: 'Understood, thank you so much for your time. I will update our records so you won't be contacted again. Have a great day!'\n"
            "Do NOT ask for any more information, do NOT offer any properties, and close the call immediately."
        )
    elif not next_target:
        guidance += "\nAll core qualification criteria are satisfied. Summarize what you have understood and propose matching options."

    return (
        f"KNOWN CUSTOMER INFORMATION:\n"
        f"- Configuration: {config_str}\n"
        f"- Location: {loc_str}\n"
        f"- Budget: {budget_str}\n"
        f"- Timeline: {timeline_str}\n\n"
        f"ALREADY ANSWERED:\n"
        f"{answered_block}\n\n"
        f"CURRENT INFORMATION NEEDED:\n"
        f"{needed_block}\n\n"
        f"{guidance}"
    )
