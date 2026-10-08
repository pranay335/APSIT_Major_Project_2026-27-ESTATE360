"""Mock DNC and DLT registries for development/demo.

Per Security_Compliance_V1.md §6.2 and Testing_Strategy_V1.md §10: no real
DNC registry or TRAI DLT account is available to a student project. These
are explicitly fictional and must never be mistaken for live regulatory
integration. Replace with real registry lookups only if formal access is
obtained (see PRD_V1.md Open Questions Q-2/Q-3).
"""

# Clearly-fictional test numbers, normalized E.164 form.
MOCK_DNC_REGISTRY: set[str] = {
    "+919999900001",
    "+919999900002",
}

# Pre-approved template IDs standing in for a real TRAI DLT registration.
MOCK_DLT_TEMPLATE_REGISTRY: set[str] = {
    "site_visit_confirmation_v1",
    "payment_reminder_t7_v1",
    "payment_reminder_t3_v1",
    "payment_reminder_t0_v1",
    "payment_overdue_notice_v1",
    "lead_ack_v1",
    "nurture_followup_v1",
    "site_visit_invite_v1",
    "site_visit_reminder_v1",
    "visit_feedback_request_v1",
    "quotation_sent_v1",
    "quotation_update_v1",
    "booking_form_v1",
    "booking_confirmation_v1",
    "details_request_v1",
}
