"""Deterministic rules for the Follow-up agent — pure functions, no I/O.

Timing, channel choice and what a message may say are all decided here, in
code. The LLM only phrases the message inside these limits.
"""
import re
from datetime import datetime, timedelta

from app.services.followup.schemas import FollowUpChannel

MAX_FOLLOW_UPS = 3
NURTURE_TEMPLATE_ID = "nurture_followup_v1"  # stands in for a DLT-registered template

# Days to wait before follow-up #1, #2, #3 (counted from entering Nurturing,
# then from the previous follow-up being sent).
_BASE_DELAYS = [2, 5, 10]
_CALL_BACK_DELAYS = [1, 4, 9]          # they asked us to ring back — don't make them wait
_NOT_INTERESTED_DELAYS = [7, 14, 21]   # they declined — give them space

_CHANNEL_ORDER = [FollowUpChannel.WHATSAPP, FollowUpChannel.EMAIL, FollowUpChannel.CALL]

OPT_OUT_LINE = "Reply STOP to opt out."


def delay_days(touches_sent: int, intent: str | None) -> int:
    table = {"call_back": _CALL_BACK_DELAYS, "not_interested": _NOT_INTERESTED_DELAYS}.get(intent or "", _BASE_DELAYS)
    return table[min(touches_sent, len(table) - 1)]


def due_at(anchor: datetime, touches_sent: int, intent: str | None) -> datetime:
    return anchor + timedelta(days=delay_days(touches_sent, intent))


def choose_channel(consent: dict, preferred: str | None, *, has_email: bool = True) -> FollowUpChannel | None:
    """The preferred channel if the lead consented to it, else the first
    consented channel in a fixed order. None means we may not contact them.
    Email is only usable if we actually hold an address."""
    def granted(ch: FollowUpChannel) -> bool:
        if ch == FollowUpChannel.EMAIL and not has_email:
            return False
        c = consent.get(ch.value)
        return isinstance(c, dict) and bool(c.get("granted"))

    if preferred:
        try:
            pref = FollowUpChannel(preferred)
        except ValueError:
            pref = None
        if pref and granted(pref):
            return pref
    return next((ch for ch in _CHANNEL_ORDER if granted(ch)), None)


# A follow-up must not quote money or promise anything — that belongs to a
# salesperson. Anything that looks like it does is rejected and replaced by
# the template.
_FORBIDDEN = re.compile(
    r"(₹|\brs\.?\b|\binr\b|\blakh|\bcrore|\bdiscount|\boffer|\bdeal of|%|\bguarantee|\blimited[- ]time|\bhurry|\blast chance|\bonly \d+ (units|left))",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"[\[\]{}<>]")


def message_is_acceptable(text: str | None) -> bool:
    if not text or not text.strip() or len(text) > 600:
        return False
    return not (_FORBIDDEN.search(text) or _PLACEHOLDER.search(text))


def finalize_message(channel: FollowUpChannel, message: str) -> str:
    message = message.strip()
    if channel in (FollowUpChannel.WHATSAPP, FollowUpChannel.EMAIL) and OPT_OUT_LINE.lower() not in message.lower():
        message += f"\n\n{OPT_OUT_LINE}"
    return message


def template_message(channel: FollowUpChannel, *, first_name: str, topic: str, sequence: int) -> tuple[str | None, str]:
    """Fallback wording when no LLM is available or its output is rejected."""
    about = f" about {topic}" if topic else ""
    if channel == FollowUpChannel.CALL:
        return None, (
            f"Call script for {first_name}: say you are from Vastu Realty following up{about}. "
            "Ask if their plans have changed and whether now is a good time to talk. "
            "If not, ask what time suits them for a call back. Do not quote prices."
        )
    nudge = "Just checking in" if sequence == 1 else "Following up again"
    body = (
        f"Hi {first_name}, {nudge.lower()} from Vastu Realty{about}. "
        "If you're still looking for a home, we'd be glad to help — just reply with a good time to talk."
    )
    subject = f"Still looking for a home, {first_name}?" if channel == FollowUpChannel.EMAIL else None
    return subject, body
