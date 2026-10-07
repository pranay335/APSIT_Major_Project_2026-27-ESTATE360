"""The one chase cadence every waiting-for-the-lead loop shares.

Visit invitations, "which flat?" questions, sent quotations, booking forms and the
early-stage details request all behave the same way: nudge, wait this long, nudge
again, and after this many attempts hand over (to a person, or to Nurturing).
(The Nurturing follow-up agent has its own, longer cadence — see followup/policy.py.)
"""
RESEND_AFTER_DAYS = 2
MAX_ATTEMPTS = 3
