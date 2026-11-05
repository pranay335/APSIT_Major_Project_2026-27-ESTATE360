"""How callers really speak: noisy speech-to-text forms, Hinglish, unit-less numbers, "the first one".

Every phrase in the parametrised tables was heard on a real call or is a close variant of one. The golden replay
at the bottom feeds the actual seven-turn call, with the agent's real replies, through the same per-turn functions
the voice handler uses and checks that the state fills and no answered question is asked again.
"""
import pytest

from app.api.v1 import voice
from app.core.config import settings
from app.db.init_db import DEMO_PROJECTS
from app.services.voice.state import (
    KNOWN_LOCATIONS,
    MAX_ASKS_PER_SLOT,
    ConversationState,
    advance_question_target,
    apply_state_patch,
    extract_slots_from_text as extract,
    get_exhausted_slots,
    get_missing_slots,
    ingest_user_utterance,
    normalize_spoken_numbers as normalise,
    question_target_for_prompt,
)
from app.services.voice.vocabulary import (
    LOCATION_ALIASES,
    PROJECT_NAMES,
    fuzzy_location,
    infer_asked_slot,
    listed_bhk_options,
    match_location_alias,
    pick_bhk_by_ordinal,
    stt_keywords,
    stt_keywords_query,
)

CRORE, LAKH = 1e7, 1e5
OFFER = "To help me find the best match, what type of apartment are you looking for, such as a 2BHK or 3BHK?"


# ─── Units and numbers as speech-to-text writes them ────────────────────────────────────────────────────────

@pytest.mark.parametrize("heard, clean", [
    ("Two c r", "2 crore"),
    ("two C R.", "2 crore."),
    ("1.5 crs", "1.5 crore"),
    ("two core", "2 crore"),
    ("Two b h k", "2 BHK"),
    ("three b.h.k", "3 BHK"),
    ("two bee aitch kay", "2 BHK"),
    ("do crore", "2 crore"),
    ("dedh crore", "1.5 crore"),
    ("dhai crore", "2.5 crore"),
    ("saade teen crore", "3.5 crore"),
    ("teen bedroom", "3 bedroom"),
    ("chhe mahine", "6 months"),
    ("ek karod", "1 crore"),
])
def test_noisy_units_and_hinglish_become_clean_forms(heard, clean):
    assert normalise(heard) == clean


@pytest.mark.parametrize("sentence", [
    "do you have anything in Thane", "I do not know", "ek dum sure", "I am a teen", "char dham", "what do crowds want",
])
def test_ordinary_words_that_sound_like_hinglish_numbers_are_left_alone(sentence):
    """'do', 'ek', 'teen' only count as numbers when a unit follows."""
    assert normalise(sentence) == sentence


# ─── The extractor, phrase by phrase ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("heard, pending, expected", [
    ("Two c r.", "budget", {"budget_max": 2 * CRORE}),
    ("Two b h k.", "configuration", {"configuration": "2BHK"}),
    ("Within, like, six months.", "timeline", {"timeline": "within 6 months"}),
    ("Within, uh, like, 3 months", None, {"timeline": "within 3 months"}),
    ("six months", None, {"timeline": "within 6 months"}),
    ("around a couple of months", None, {"timeline": "within 2 months"}),
    ("by December", None, {"timeline": "by December"}),
    ("this year", None, {"timeline": "within 1 year"}),
    ("dedh crore ka budget hai", None, {"budget_max": 1.5 * CRORE}),
    ("do bedroom chahiye", None, {"configuration": "2BHK"}),
    ("chhe mahine mein", None, {"timeline": "within 6 months"}),
    ("2.5 crore", None, {"budget_max": 2.5 * CRORE}),
    ("one point five crore", None, {"budget_max": 1.5 * CRORE}),
    ("Central Mumbai or Tani. Central Mumbai.", None, {"location": "Central Mumbai"}),
    ("I am looking in Tani", None, {"location": "Thane"}),
    ("Pawai side", None, {"location": "Powai"}),
    ("somewhere in Karghar", None, {"location": "Kharghar"}),
    ("Bombay", None, {"location": "Mumbai"}),
])
def test_phrases_from_real_calls_fill_the_right_slot(heard, pending, expected):
    patch = extract(heard, pending=pending)
    assert expected.items() <= patch.items(), patch


@pytest.mark.parametrize("heard, pending, expected", [
    # A bare number answers the question that was just asked.
    ("About 1.5.", "budget", {"budget_max": 1.5 * CRORE}),
    ("Around 2", "budget", {"budget_max": 2 * CRORE}),
    ("80", "budget", {"budget_max": 80 * LAKH}),
    ("12000000", "budget", {"budget_max": 12_000_000}),
    ("Two.", "configuration", {"configuration": "2BHK"}),
    ("3", "configuration", {"configuration": "3BHK"}),
    ("6", "timeline", {"timeline": "within 6 months"}),
])
def test_a_bare_number_answers_the_pending_question(heard, pending, expected):
    assert expected.items() <= extract(heard, pending=pending).items()


@pytest.mark.parametrize("heard, pending", [
    ("About 1.5.", None),            # no question pending: a lone number means nothing
    ("About 1.5.", "location"),      # ...and not for a question about somewhere else
    ("1.5", "configuration"),        # a fraction is not a BHK count
    ("1500", "budget"),              # between lakh and rupees: ambiguous, so not guessed
])
def test_a_bare_number_is_not_guessed_when_it_does_not_fit(heard, pending):
    patch = extract(heard, pending=pending)
    assert not {"budget_max", "budget_min", "configuration", "timeline"} & patch.keys()


def test_an_explicit_value_beats_the_pending_guess():
    """Asked for the timeline, they say a budget: the budget is kept, nothing invented for the timeline."""
    patch = extract("two crore", pending="timeline")
    assert patch["budget_max"] == 2 * CRORE and "timeline" not in patch


def test_the_first_and_second_option_resolve_against_what_the_agent_offered():
    assert extract("The first.", pending="configuration", previous_assistant=OFFER)["configuration"] == "2BHK"
    assert extract("the second one", pending="configuration", previous_assistant=OFFER)["configuration"] == "3BHK"
    assert extract("last", pending="configuration", previous_assistant=OFFER)["configuration"] == "3BHK"
    assert "configuration" not in extract("The first.", pending="configuration", previous_assistant="Which area?")
    assert "configuration" not in extract("the third", pending="configuration", previous_assistant=OFFER)


@pytest.mark.parametrize("heard", ["under 1.2 crore", "at least 80 lakh", "1.5 crore", "2 BHK", "6 months", "about 1.5"])
def test_a_number_is_never_mistaken_for_a_site_visit_time(heard):
    """'1.5' used to set site_visit_time='1' and mark a visit booked (and broke tests/test_voice_spoken_numbers)."""
    patch = extract(heard, pending="budget")
    assert "site_visit_time" not in patch and "site_visit_date" not in patch


@pytest.mark.parametrize("heard, date, time", [
    ("tomorrow at 11 am", "Tomorrow", "11 AM"),
    ("Saturday 4 pm", "Saturday", "4 PM"),
    ("this weekend at 5", "This weekend", "5"),
    ("tomorrow morning", "Tomorrow", "Morning"),
])
def test_real_site_visit_times_still_work(heard, date, time):
    patch = extract(heard)
    assert patch["site_visit_date"] == date and patch["site_visit_time"] == time


def test_2_5_bhk_is_not_a_5_bhk():
    assert "configuration" not in extract("2.5 BHK")


def test_a_plain_corrected_amount_drops_a_stale_higher_floor():
    state = ConversationState()
    apply_state_patch(state, {"budget_min": 3 * CRORE})
    apply_state_patch(state, {"budget_max": 1.5 * CRORE})
    assert state.budget_max == 1.5 * CRORE and state.budget_min is None


# ─── Places: curated aliases always, fuzzy matching only where it cannot misfire ─────────────────────────────

def test_a_misheard_place_is_recovered_from_the_curated_list():
    assert match_location_alias("let's say tani") == "Thane"
    assert match_location_alias("ghod bunder road") == "Ghodbunder"
    assert match_location_alias("nothing here") is None


def test_fuzzy_matching_catches_a_typo_but_only_in_a_place_position():
    assert fuzzy_location("somewhere near Kharghr", KNOWN_LOCATIONS, pending_location=False) == "Kharghar"
    assert fuzzy_location("Kharghr", KNOWN_LOCATIONS, pending_location=True) == "Kharghar"
    # The same word with no preposition and no question about location is left alone.
    assert fuzzy_location("Kharghr is nice", KNOWN_LOCATIONS, pending_location=False) is None


@pytest.mark.parametrize("sentence", ["I would rather than that", "more than that", "thank you so much", "in time for the move"])
def test_common_words_close_to_a_place_name_never_become_a_location(sentence):
    assert "location" not in extract(sentence, pending="location")


def test_every_demo_project_location_is_a_place_the_agent_can_recognise():
    """Fails when inventory gains a project in a place the vocabulary does not know."""
    known = [k.lower() for k in KNOWN_LOCATIONS] + [k.lower() for k in LOCATION_ALIASES]
    for project in DEMO_PROJECTS:
        place = project["location"].lower()
        assert any(k in place for k in known), f"{project['location']} is not in the voice vocabulary"
        short = project["name"].removeprefix("Estate360 ")
        assert any(n.lower() in short.lower() or short.lower() in n.lower() for n in PROJECT_NAMES), project["name"]


# ─── Which question was the caller answering? ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("agent_said, slot", [
    ("Great choice. In Central Mumbai we have Skyline Towers. What is your approximate budget for this purchase?", "budget"),
    ("Thank you. " + OFFER, "configuration"),
    ("Great, a 2BHK it is. When do you plan to make this purchase, such as immediately or within six months?", "timeline"),
    ("That is wonderful! Which area in Mumbai are you most interested in?", "location"),
    ("Hello! This is NEXUS from Estate360. Are you currently exploring or looking to purchase a property?", None),
    (None, None),
])
def test_the_slot_being_answered_is_read_from_the_agents_last_question(agent_said, slot):
    assert infer_asked_slot(agent_said) == slot


def test_the_offered_bhk_options_keep_the_order_the_agent_said_them():
    assert listed_bhk_options("a 3BHK or a 2 BHK, maybe 3 bedroom") == ["3", "2"]
    assert pick_bhk_by_ordinal("the first", "2BHK or 3BHK") == "2BHK"


# ─── Once per turn: the ledger stops over-counting ──────────────────────────────────────────────────────────

def test_a_turn_is_read_and_counted_once_however_many_layers_ask():
    state = ConversationState()
    ingest_user_utterance(state, "I want a villa")
    first = advance_question_target(state)
    state.last_assistant_response = OFFER          # the agent asks the planned question
    state.turn_count += 1
    ingest_user_utterance(state, "hmm let me think")
    advance_question_target(state)
    # the agent layer runs the same two steps for the same turn
    assert ingest_user_utterance(state, "hmm let me think") == {}
    assert advance_question_target(state) == first
    assert state.question_ledger.get_status("configuration").attempts == 1  # one ask, not two


def test_a_slot_takes_three_real_asks_to_reach_the_cap():
    """The ledger counts what the agent actually asked, one per turn - not the plan, and not twice."""
    state = ConversationState()
    for asks_heard in range(MAX_ASKS_PER_SLOT + 1):
        ingest_user_utterance(state, "let me think")          # counts the agent's PREVIOUS question, if any
        advance_question_target(state)
        assert state.question_ledger.get_status("configuration").attempts == asks_heard
        assert (get_exhausted_slots(state) == ["configuration"]) == (asks_heard >= MAX_ASKS_PER_SLOT)
        state.last_assistant_response = OFFER                  # the agent asks configuration again
        state.turn_count += 1


def test_the_ledger_counts_the_question_the_agent_asked_not_the_one_the_plan_chose():
    """In the real call the plan said configuration while the agent asked area, then budget."""
    state = ConversationState()
    ingest_user_utterance(state, "Yes. I want to buy apartment.")
    advance_question_target(state)                          # the plan says: configuration
    state.last_assistant_response = "Which area in Mumbai are you most interested in?"
    state.turn_count += 1
    ingest_user_utterance(state, "Thane")
    assert state.question_ledger.get_status("location").attempts == 1
    assert state.question_ledger.get_status("configuration").attempts == 0


def test_the_prompt_never_claims_everything_is_collected_while_slots_are_open():
    from app.services.voice.context import ContextManager

    state = ConversationState()
    for turn in range(MAX_ASKS_PER_SLOT * 8):
        ingest_user_utterance(state, f"mumble {turn}")
        advance_question_target(state)
        state.turn_count += 1
    assert get_missing_slots(state)  # nothing was ever understood
    prompt = ContextManager().build_context(state=state, current_user_utterance="mumble").format_system_prompt()
    assert "all core qualification information collected" not in prompt
    assert "Do NOT ask about them again" in prompt


def test_the_prompt_names_what_the_agent_last_said_and_what_is_still_needed():
    from app.services.voice.context import ContextManager

    state = ConversationState(last_assistant_response=OFFER)
    ingest_user_utterance(state, "Central Mumbai")
    advance_question_target(state)
    prompt = ContextManager().build_context(state=state, current_user_utterance="Central Mumbai").format_system_prompt()
    assert f'You last said: "{OFFER}"' in prompt
    assert "Still needed, in order (ask ONLY the first): configuration, budget, timeline" in prompt
    assert question_target_for_prompt(state) == "configuration"


# ─── Speech-to-text keyword boost ───────────────────────────────────────────────────────────────────────────

def test_the_keyword_list_covers_places_projects_and_units_once_each():
    terms = stt_keywords(KNOWN_LOCATIONS)
    assert {"crore", "lakh", "BHK", "Thane", "Powai", "Skyline", "Prime Vista", "Sea Breeze"} <= set(terms)
    assert len(terms) == len(set(terms))


def test_the_deepgram_url_carries_the_keywords_encoded():
    query = stt_keywords_query(KNOWN_LOCATIONS)
    assert "&keywords=Thane:2" in query and "&keywords=Prime%20Vista:2" in query and " " not in query
    if settings.estate360_deepgram_keywords_enabled:
        assert "keywords=Thane:2" in voice.DG_STT_URL
    assert len(voice.DG_STT_URL) < 4000  # well inside what a WebSocket handshake line allows


# ─── The real call, end to end ──────────────────────────────────────────────────────────────────────────────

REAL_CALL = [
    # (what the caller said, what the agent said next - exactly as heard in the log)
    ("Yes. I want to buy apartment.", "That is wonderful to hear! Which area in Mumbai are you most interested in?"),
    ("Central Mumbai or Tani. Central Mumbai.",
     "Great choice. In Central Mumbai, we have Estate360 Skyline Towers in Powai and Prime Vista in Andheri East. "
     "What is your approximate budget for this purchase?"),
    ("About 1.5.", "Thank you, that helps. To finalize the best options for you, " + OFFER.split(", ", 1)[1]),
    ("Two c r.", "Thank you, that clarifies your budget. " + OFFER),
    ("The first.", "Great, a 2BHK it is. When do you plan to make this purchase, such as immediately or within the next six months?"),
    ("Two b h k.", "I have noted your preference for a 2BHK in Central Mumbai. When do you plan to make this purchase, such as immediately or within the next six months?"),
    ("Within, like, six months.", "That timeline works well for us."),
]


def _play(state, caller, agent):
    """One turn exactly as the voice handler runs it: read the caller, pick the target, then the agent speaks."""
    ingest_user_utterance(state, caller)
    target = advance_question_target(state)
    state.last_assistant_response = agent
    state.turn_count += 1
    return target


def test_the_real_call_fills_every_slot_and_never_re_asks_an_answered_one():
    state = ConversationState()
    answered_before_target: list[tuple[int, str]] = []
    snapshots = []
    for turn, (caller, agent) in enumerate(REAL_CALL, 1):
        answered = {s for s in ("configuration", "budget", "location", "timeline") if s not in get_missing_slots(state)}
        target = _play(state, caller, agent)
        if target in answered:
            answered_before_target.append((turn, target))
        snapshots.append((state.configuration, state.budget_max, state.location, state.timeline, target))

    # "About 1.5" was read as the budget the agent had just asked about.
    assert snapshots[2][1] == 1.5 * CRORE
    # "Two c r" corrected it rather than being lost; configuration was still open, so it is the target.
    assert snapshots[3][1] == 2 * CRORE and snapshots[3][0] is None and snapshots[3][4] == "configuration"
    # "The first" resolved against the 2BHK / 3BHK the agent offered: the target moves on to the timeline.
    assert snapshots[4][0] == "2BHK" and snapshots[4][4] == "timeline"
    # Restating "two b h k" changes nothing and the question is not repeated.
    assert snapshots[5][0] == "2BHK" and snapshots[5][4] == "timeline"
    # The last answer closes the qualification.
    assert snapshots[6] == ("2BHK", 2 * CRORE, "Central Mumbai", "within 6 months", None)

    assert answered_before_target == []        # no slot was targeted after it had been answered
    assert get_missing_slots(state) == [] and get_exhausted_slots(state) == []
    assert state.site_visit_time is None and state.site_visit_status is None  # no number became a visit


# ─── "When would you like to visit?" ───────────────────────────────────────────────────────────────────────

from datetime import datetime, timedelta, timezone  # noqa: E402

from app.services.visit_agent.slots import IST, nearest_free_slot  # noqa: E402
from app.services.voice.vocabulary import parse_visit_preference, resolve_visit_preference  # noqa: E402

THU_10AM_IST = datetime(2026, 11, 5, 4, 30, tzinfo=timezone.utc)   # Thursday 5 November 2026, 10:00 IST


def _when(text):
    at = resolve_visit_preference(parse_visit_preference(text, THU_10AM_IST), THU_10AM_IST)
    return at.astimezone(IST).strftime("%a %d %b %H:%M") if at else None


@pytest.mark.parametrize("said, expected", [
    ("Saturday at 11", "Sat 07 Nov 11:00"),
    ("Saturday at eleven", "Sat 07 Nov 11:00"),
    ("tomorrow evening", "Fri 06 Nov 17:00"),
    ("kal shaam", "Fri 06 Nov 17:00"),
    ("kal subah", "Fri 06 Nov 11:00"),
    ("14 November at 4 pm", "Sat 14 Nov 16:00"),
    ("next Monday morning", "Mon 09 Nov 11:00"),
    ("day after tomorrow 10:30", "Sat 07 Nov 10:30"),
    ("Friday afternoon", "Fri 06 Nov 15:00"),
    ("Saturday around 4 in the evening", "Sat 07 Nov 16:00"),
    ("today at 5 pm", "Thu 05 Nov 17:00"),
    ("five pm", "Thu 05 Nov 17:00"),
    ("around three o'clock", "Thu 05 Nov 15:00"),     # no am/pm: 1-7 means afternoon for a daytime visit
    ("11 am", "Fri 06 Nov 11:00"),                      # today 11 is under the 3-hour notice, so the next one
])
def test_a_spoken_visit_day_and_time_becomes_a_real_moment(said, expected):
    assert _when(said) == expected


def test_a_day_alone_or_a_time_alone_is_understood_for_what_it_is():
    day_only = parse_visit_preference("Sunday", THU_10AM_IST)
    assert day_only.day.isoformat() == "2026-11-08" and day_only.at is None
    assert resolve_visit_preference(day_only, THU_10AM_IST) is None       # the call asks "what time on Sunday?"
    assert parse_visit_preference("this weekend", THU_10AM_IST).day.isoformat() == "2026-11-07"
    time_only = parse_visit_preference("at 5", THU_10AM_IST)
    assert time_only.day is None and time_only.at.hour == 17


@pytest.mark.parametrize("said", ["2 crore", "I want a 2BHK", "within 6 months", "yes", "no thanks", "", "hmm let me think"])
def test_things_that_are_not_a_visit_time_are_ignored(said):
    assert parse_visit_preference(said, THU_10AM_IST).empty


def test_the_weekday_you_name_today_means_next_week_unless_you_say_this():
    thursday = parse_visit_preference("Thursday", THU_10AM_IST)
    assert thursday.day.isoformat() == "2026-11-12"
    assert parse_visit_preference("this Thursday", THU_10AM_IST).day.isoformat() == "2026-11-05"


def test_the_nearest_free_slot_is_found_and_flagged_as_close_enough_or_not():
    ten = datetime(2026, 11, 7, 4, 30, tzinfo=timezone.utc)   # Sat 10:00 IST
    slots = [ten, ten + timedelta(hours=1), ten + timedelta(hours=6)]
    assert nearest_free_slot(slots, ten + timedelta(minutes=50)) == (ten + timedelta(hours=1), True)
    best, close = nearest_free_slot(slots, ten + timedelta(hours=3))
    assert best == ten + timedelta(hours=1) and close is False        # the closest, but two hours off: say so
    assert nearest_free_slot([], ten) == (None, False)
    assert nearest_free_slot([ten, ten + timedelta(hours=2)], ten + timedelta(hours=1))[0] == ten   # a tie goes to the earlier


def test_crore_misheard_as_road_after_a_figure():
    from app.services.voice.state import extract_slots_from_text

    for said in ("I'm looking to buy around 2 Road.", "Two cut Road.", "two roar", "2 crowd"):
        assert extract_slots_from_text(said).get("budget_max") == 2e7, said
    assert "budget_max" not in extract_slots_from_text("I live on Station Road")


def test_dates_with_abbreviated_months_and_numeric_dates_are_understood():
    from datetime import datetime, timezone

    from app.services.voice.vocabulary import parse_visit_preference

    now = datetime(2026, 11, 5, 4, 0, tzinfo=timezone.utc)
    for said, month, dom in (("30 oct", 10, 30), ("30th Oct at 11", 10, 30), ("oct 30", 10, 30), ("on 3 dec", 12, 3), ("15 sept", 9, 15),
                             ("30/10", 10, 30), ("12-12", 12, 12), ("9 Jan 4 pm", 1, 9)):
        pref = parse_visit_preference(said, now)
        assert pref.day is not None and (pref.day.month, pref.day.day) == (month, dom), said
    assert parse_visit_preference("30 oct at 11", now).at.hour == 11
    assert parse_visit_preference("Saturday at 11", now).day is not None        # the old forms still work
    assert parse_visit_preference("2 crore", now).day is None
