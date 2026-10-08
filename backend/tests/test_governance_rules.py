"""Unit tests for Governance hard rules — Testing_Strategy_V1.md §3/§8.

Per §3: every hard rule has at least one passing AND one failing test case.
This is written test-first for this category per the stated Rulebook/
Testing Strategy priority — these tests exist before any agent code is
wired to call the Governance Service.
"""
from datetime import datetime, timezone

from app.services.governance.rules import (
    check_calling_hours,
    check_consent,
    check_discount_threshold,
    check_dlt_template,
    check_dnc,
    check_high_value_deal,
)

# --- DNC (FR-GOV-001) ---------------------------------------------------

def test_dnc_check_passes_for_unlisted_number():
    result = check_dnc("+919876543210", dnc_registry={"+919999900001"})
    assert result.result is True


def test_dnc_check_fails_for_listed_number_with_no_override():
    result = check_dnc("+919999900001", dnc_registry={"+919999900001"})
    assert result.result is False
    assert "DNC" in result.reason


def test_dnc_check_fails_when_phone_missing():
    result = check_dnc(None, dnc_registry=set())
    assert result.result is False


# --- Calling hours (FR-GOV-002) -----------------------------------------
# The rule compares against real IST (UTC+5:30), not raw UTC — every input
# here is a UTC instant chosen so its IST-converted hour lands where the
# test name says.

def test_calling_hours_passes_within_window():
    when = datetime(2026, 9, 3, 14, 0, tzinfo=timezone.utc)  # 19:30 IST, within 9-21
    result = check_calling_hours(when)
    assert result.result is True


def test_calling_hours_fails_before_window():
    when = datetime(2026, 9, 3, 20, 0, tzinfo=timezone.utc)  # 01:30 IST (next day), before 9
    result = check_calling_hours(when)
    assert result.result is False


def test_calling_hours_fails_after_window():
    when = datetime(2026, 9, 3, 16, 0, tzinfo=timezone.utc)  # 21:30 IST, after 21
    result = check_calling_hours(when)
    assert result.result is False


def test_calling_hours_converts_naive_datetime_as_utc():
    """A naive datetime (no tzinfo) is assumed UTC before IST conversion —
    never compared against IST using the raw hour."""
    when = datetime(2026, 9, 3, 14, 0)  # naive, would be 19:30 IST once treated as UTC
    result = check_calling_hours(when)
    assert result.result is True


# --- Consent (FR-GOV-005) -------------------------------------------------

def test_consent_check_passes_when_granted():
    consent = {"call": {"granted": True}}
    result = check_consent("call", consent)
    assert result.result is True


def test_consent_check_fails_when_not_granted():
    consent = {"call": {"granted": False}}
    result = check_consent("call", consent)
    assert result.result is False


def test_consent_check_fails_when_channel_missing_entirely():
    result = check_consent("whatsapp", consent={"call": {"granted": True}})
    assert result.result is False


def test_consent_is_granular_per_channel():
    """Buyer consented to WhatsApp but not calls — VD §14.4 granular consent."""
    consent = {"call": {"granted": False}, "whatsapp": {"granted": True}}
    assert check_consent("call", consent).result is False
    assert check_consent("whatsapp", consent).result is True


# --- Discount threshold (FR-GOV-007) -------------------------------------

def test_discount_threshold_passes_within_limit():
    result = check_discount_threshold(3.0)
    assert result.result is True


def test_discount_threshold_fails_above_limit():
    result = check_discount_threshold(10.0)
    assert result.result is False


def test_discount_threshold_passes_when_no_discount_requested():
    result = check_discount_threshold(None)
    assert result.result is True


def test_discount_threshold_follows_the_configured_limit(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "estate360_quotation_max_auto_discount_pct", 2.0)
    assert check_discount_threshold(3.0).result is False  # fine at 5%, too much at a stricter 2%
    assert "2.0% auto-approval threshold" in check_discount_threshold(3.0).reason

    monkeypatch.setattr(settings, "estate360_quotation_max_auto_discount_pct", 12.0)
    assert check_discount_threshold(10.0).result is True  # was refused at the old hardcoded 5%
    assert check_discount_threshold(12.5).result is False


def test_the_default_limit_is_still_five_percent():
    from app.core.config import Settings

    assert Settings.model_fields["estate360_quotation_max_auto_discount_pct"].default == 5.0


# --- High-value deal gate (FR-GOV-008) -----------------------------------

def test_high_value_gate_passes_under_threshold():
    result = check_high_value_deal(50_00_000)  # ₹50L
    assert result.result is True


def test_high_value_gate_fails_over_one_crore():
    result = check_high_value_deal(1_50_00_000)  # ₹1.5Cr
    assert result.result is False


# --- DLT template validation (FR-GOV-012) --------------------------------

def test_dlt_template_passes_for_registered_template():
    result = check_dlt_template("lead_ack_v1", dlt_registry={"lead_ack_v1"})
    assert result.result is True


def test_dlt_template_fails_for_unregistered_template():
    result = check_dlt_template("random_unapproved_template", dlt_registry={"lead_ack_v1"})
    assert result.result is False
