"""Slot extraction from speech-to-text output ('three crore', 'six core', min/max in one breath)."""
import pytest

from app.services.voice.state import extract_slots_from_text, normalize_spoken_numbers

CR, LAKH = 1e7, 1e5


@pytest.mark.parametrize("spoken, expected", [
    ("three crore", "3 crore"),
    ("eighty five lakh", "85 lakh"),
    ("twenty-five lakh", "25 lakh"),
    ("one point two crore", "1.2 crore"),
    ("one and a half crore", "1.5 crore"),
    ("six core", "6 crore"),
    ("a three BHK flat", "a 3 BHK flat"),
    ("someone is at the core of it", "someone is at the core of it"),
    ("no one came to the core team", "no 1 came to the core team"),
])
def test_normalize_spoken_numbers(spoken, expected):
    assert normalize_spoken_numbers(spoken) == expected


def test_min_and_max_in_one_sentence_are_both_captured():
    # Real Deepgram output (en-IN): "crore" is often heard as "core".
    patch = extract_slots_from_text("My minimum budget is three crore, and my maximum budget is six core.")
    assert patch["budget_min"] == 3 * CR
    assert patch["budget_max"] == 6 * CR


def test_minimum_and_maximum_in_digits_after_merged_fragments():
    patch = extract_slots_from_text("Minimum 3 crore and maximum 6 crore")
    assert (patch["budget_min"], patch["budget_max"]) == (3 * CR, 6 * CR)


def test_spoken_single_amount_is_a_ceiling():
    assert extract_slots_from_text("eighty five lakh")["budget_max"] == 85 * LAKH


def test_uncertain_spoken_amount_is_not_stored_as_a_budget():
    patch = extract_slots_from_text("Maybe my budget is around one point two crore")
    assert patch.get("uncertainty_detected") is True
    assert "budget_max" not in patch and "budget_min" not in patch


def test_word_number_configuration():
    assert extract_slots_from_text("I am looking for a three BHK flat")["configuration"] == "3BHK"


def test_from_in_a_sentence_is_not_a_minimum_cue():
    patch = extract_slots_from_text("I am from Thane and my budget is 1 crore")
    assert patch["budget_max"] == 1 * CR
    assert patch.get("budget_min") is None


def test_ceiling_only_clears_any_floor_and_floor_only_leaves_ceiling_alone():
    assert extract_slots_from_text("under 1.2 crore") == {"budget_max": 1.2 * CR, "budget_min": None}
    assert extract_slots_from_text("at least 80 lakh") == {"budget_min": 80 * LAKH}


def test_range_with_shared_unit_still_works():
    patch = extract_slots_from_text("80 to 90 lakh")
    assert (patch["budget_min"], patch["budget_max"]) == (80 * LAKH, 90 * LAKH)


@pytest.mark.parametrize("spoken, timeline", [
    ("possession within two years", "within 2 years"),
    ("I need it in 1 year", "within 1 year"),
    ("within the next 3 years", "within 3 years"),
])
def test_timeline_in_years(spoken, timeline):
    assert extract_slots_from_text(spoken)["timeline"] == timeline


def test_nothing_numeric_means_no_budget():
    assert "budget_max" not in extract_slots_from_text("Can you check the core team near the villa?")
