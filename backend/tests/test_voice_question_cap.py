"""The agent must not ask the same qualification question forever."""
from app.services.voice.state import MAX_ASKS_PER_SLOT, ConversationState, get_next_question_target

SLOTS = ("configuration", "budget", "location", "timeline")


def _ask(state: ConversationState, slot: str, times: int) -> None:
    for turn in range(times):
        state.question_ledger.record_question_asked(slot, turn)


def test_slot_below_the_cap_is_asked_again():
    state = ConversationState()
    _ask(state, "configuration", MAX_ASKS_PER_SLOT - 1)
    assert get_next_question_target(state) == "configuration"


def test_slot_at_the_cap_is_skipped_for_the_next_one():
    state = ConversationState()
    _ask(state, "configuration", MAX_ASKS_PER_SLOT)
    assert get_next_question_target(state) == "budget"


def test_no_question_target_once_every_missing_slot_hit_the_cap():
    state = ConversationState()
    for slot in SLOTS:
        _ask(state, slot, MAX_ASKS_PER_SLOT)
    assert get_next_question_target(state) is None


def test_answered_slots_are_still_never_asked():
    state = ConversationState()
    state.question_ledger.record_answer_received("configuration", 0)
    assert get_next_question_target(state) == "budget"
