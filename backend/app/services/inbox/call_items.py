"""Inbox items raised from live phone calls.

Two things on a call need a person: the caller asked for one, or the call broke down
(speech/LLM failure) and the caller got no proper conversation. Both are a callback task.
"""
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.inbox.schemas import DecisionOption, EscalationOut
from app.services.inbox.service import raise_escalation, register_resolver

CALL_HUMAN_REQUESTED = "call_human_requested"
CALL_FAILED = "call_failed"

_OPTIONS = [
    DecisionOption(key="called_back", label="I've called them back", style="primary"),
    DecisionOption(key="not_needed", label="No call needed", style="secondary"),
]


async def _caller(db: AsyncIOMotorDatabase, lead_id: str | None, phone: str | None) -> tuple[str | None, str]:
    """(valid lead id or None, a name to show). Falls back to the phone number, then 'A caller'."""
    valid = lead_id if lead_id and ObjectId.is_valid(lead_id) else None
    if valid:
        lead = await db.leads.find_one({"_id": ObjectId(valid)}, {"name": 1})
        if lead and lead.get("name"):
            return valid, lead["name"]
    return valid, phone or "A caller"


async def raise_human_requested(
    db: AsyncIOMotorDatabase,
    *,
    call_ref: str,
    lead_id: str | None,
    phone: str | None,
    reason: str,
    priority: str,
    last_words: str | None,
) -> tuple[EscalationOut, bool]:
    lead_id, who = await _caller(db, lead_id, phone)
    said = f' Their last words: "{last_words.strip()}".' if last_words and last_words.strip() else ""
    return await raise_escalation(
        db,
        type=CALL_HUMAN_REQUESTED,
        title=f"{who} asked to speak to a person",
        reason=(
            f"During a live call the caller asked for a human (reason: {reason.replace('_', ' ')}, "
            f"priority: {priority}).{said} Call them back."
        ),
        options=_OPTIONS,
        dedupe_key=f"{CALL_HUMAN_REQUESTED}:{call_ref}",
        lead_id=lead_id, ref_type="call", ref_id=call_ref,
    )


async def raise_call_failed(
    db: AsyncIOMotorDatabase,
    *,
    call_ref: str,
    lead_id: str | None,
    phone: str | None,
    detail: str,
) -> tuple[EscalationOut, bool]:
    lead_id, who = await _caller(db, lead_id, phone)
    return await raise_escalation(
        db,
        type=CALL_FAILED,
        title=f"The call with {who} broke down",
        reason=(
            "The voice assistant hit an error mid-call, so the caller did not get a proper conversation"
            f" ({detail or 'unknown error'}). Call them back."
        ),
        options=_OPTIONS,
        dedupe_key=f"{CALL_FAILED}:{call_ref}",
        lead_id=lead_id, ref_type="call", ref_id=call_ref,
    )


async def _callback_resolver(db, esc: dict, decision: str, actor: str) -> str:
    return f"Marked as called back by {actor}." if decision == "called_back" else "Closed; no call needed."


register_resolver(CALL_HUMAN_REQUESTED, _callback_resolver)
register_resolver(CALL_FAILED, _callback_resolver)
