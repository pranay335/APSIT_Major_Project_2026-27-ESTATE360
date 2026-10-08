"""Deterministic hard-rule checks — SRS FR-GOV-001/002/005/007/008/012.

Per Agent_Architecture_V1.md §8: these rules are enforced deterministically,
with NO LLM in the decision path. Every function here is a pure function
(given the same inputs, always the same output) so it is trivially unit
testable and auditable — this is deliberate, not an implementation shortcut.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.services.governance.schemas import RuleCheckResult

HIGH_VALUE_DEAL_THRESHOLD_INR = 1_00_00_000  # ₹1 Crore, VD §8.11 / FR-GOV-008
IST = ZoneInfo("Asia/Kolkata")


def check_dnc(phone: str | None, dnc_registry: set[str]) -> RuleCheckResult:
    """FR-GOV-001 — DNC registry check before any call. No override path.

    `dnc_registry` is injected (mock list per Security_Compliance_V1.md §6.2
    academic-project caveat — no real DNC registry access exists for a
    student project) rather than hardcoded, so a real registry lookup can
    replace it later without changing this function's contract.
    """
    if phone is None:
        return RuleCheckResult(rule="dnc_check", result=False, reason="No phone number provided")
    if phone in dnc_registry:
        return RuleCheckResult(rule="dnc_check", result=False, reason=f"{phone} is listed on the DNC registry")
    return RuleCheckResult(rule="dnc_check", result=True, reason="Not listed on DNC registry")


def check_calling_hours(scheduled_at: datetime | None) -> RuleCheckResult:
    """FR-GOV-002 — TRAI calling hours, 09:00-21:00 IST hard rule.

    No configuration override disables this check (config only sets the
    window bounds, per app/core/config.py's comment — it is not a bypass
    switch). `scheduled_at` may be naive (assumed UTC) or any tz-aware
    value — always converted to real IST before comparison, so this is
    correct regardless of the server's own timezone.
    """
    when = scheduled_at or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    hour = when.astimezone(IST).hour
    start = settings.estate360_governance_calling_hour_start
    end = settings.estate360_governance_calling_hour_end
    if start <= hour < end:
        return RuleCheckResult(rule="calling_hours", result=True, reason=f"{hour}:00 IST is within {start}:00-{end}:00 IST")
    return RuleCheckResult(
        rule="calling_hours", result=False, reason=f"{hour}:00 IST is outside the permissible {start}:00-{end}:00 IST window"
    )


def check_consent(channel: str | None, consent: dict) -> RuleCheckResult:
    """FR-GOV-005 — per-channel consent verification. Granular: a Lead may
    consent to WhatsApp but not calls."""
    if channel is None:
        return RuleCheckResult(rule="consent_check", result=False, reason="No channel specified")
    channel_consent = consent.get(channel, {})
    if channel_consent.get("granted"):
        return RuleCheckResult(rule="consent_check", result=True, reason=f"Consent granted for {channel}")
    return RuleCheckResult(rule="consent_check", result=False, reason=f"No consent on file for {channel}")


def check_rera_disclosure(projects_missing_rera: list[str]) -> RuleCheckResult:
    """FR-GOV-004 — a buyer message about a project must carry that project's RERA disclosure.
    A project with no RERA registration number cannot be disclosed, so the message is blocked
    (the audit entry is the logged incident). Only called when the message references a project."""
    if projects_missing_rera:
        return RuleCheckResult(
            rule="rera_disclosure",
            result=False,
            reason=f"No RERA registration number on file for: {', '.join(projects_missing_rera)}",
        )
    return RuleCheckResult(rule="rera_disclosure", result=True, reason="RERA disclosure available for every referenced project")


def check_discount_threshold(discount_pct: float | None) -> RuleCheckResult:
    """FR-GOV-007 — discounts beyond threshold require manager approval.
    Note: a failed check here means ESCALATE, not BLOCK outright (see
    service.py's decision assembly) — this function only reports the fact."""
    # Configurable (ESTATE360_QUOTATION_MAX_AUTO_DISCOUNT_PCT): the same limit the quotation agent offers on its own.
    threshold = settings.estate360_quotation_max_auto_discount_pct
    if discount_pct is None or discount_pct <= 0:
        return RuleCheckResult(rule="discount_threshold", result=True, reason="No discount requested")
    if discount_pct > threshold:
        return RuleCheckResult(
            rule="discount_threshold",
            result=False,
            reason=f"{discount_pct}% exceeds the {threshold}% auto-approval threshold",
        )
    return RuleCheckResult(rule="discount_threshold", result=True, reason=f"{discount_pct}% within auto-approval threshold")


def check_high_value_deal(deal_value: float | None) -> RuleCheckResult:
    """FR-GOV-008 — deals >₹1 Cr in Negotiation require manager review."""
    if deal_value is None or deal_value <= HIGH_VALUE_DEAL_THRESHOLD_INR:
        return RuleCheckResult(rule="high_value_deal_gate", result=True, reason="Deal value within auto-approval range")
    return RuleCheckResult(
        rule="high_value_deal_gate",
        result=False,
        reason=f"Deal value ₹{deal_value:,.0f} exceeds ₹{HIGH_VALUE_DEAL_THRESHOLD_INR:,.0f} — manager review required",
    )


def check_dlt_template(template_id: str | None, dlt_registry: set[str]) -> RuleCheckResult:
    """FR-GOV-012 — WhatsApp/SMS template must be DLT-registered."""
    if template_id is None:
        return RuleCheckResult(rule="dlt_template_check", result=True, reason="No template dispatch requested")
    if template_id in dlt_registry:
        return RuleCheckResult(rule="dlt_template_check", result=True, reason=f"'{template_id}' is DLT-registered")
    return RuleCheckResult(rule="dlt_template_check", result=False, reason=f"'{template_id}' is not in the DLT-registered template list")
