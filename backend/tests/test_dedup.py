"""Unit tests for Lead de-duplication — FR-LEAD-001, Testing_Strategy_V1.md §3."""
from app.services.lead.dedup import normalize_phone


def test_normalize_phone_adds_country_code_for_10_digit_indian_number():
    assert normalize_phone("9876543210") == "+919876543210"


def test_normalize_phone_strips_formatting_characters():
    assert normalize_phone("+91 98765-43210") == "+919876543210"


def test_normalize_phone_idempotent_on_already_normalized_number():
    assert normalize_phone("+919876543210") == "+919876543210"
