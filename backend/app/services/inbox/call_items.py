"""Inbox items raised from phone calls.

Two things on a call need a person: the caller asked for one, or the call broke down
(speech/LLM failure, or the phone network never connected it). Both are a callback task,
and when the lead is known the person can have the AI agent ring them again with one click.
"""
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.inbox.schemas import DecisionOption, EscalationOut
from app.services.inbox.service import raise_escalation, register_resolver
from app.services.voice.outbound import CallLeadError, place_ai_call

CALL_HUMAN_REQUESTED = "call_human_requested"
CALL_FAILED = "call_failed"


def _options(can_call_again: bool) -> list[DecisionOption]:
    options = [DecisionOption(key="call_again", label="Call again", style="primary")] if can_call_again else []
    return options + [
        DecisionOption(key="called_back", label="I've called them back", style="secondary"),
        DecisionOption(key="not_needed", label="No call needed", style="secondary"),
    ]


async def _caller(
    db: AsyncIOMotorDatabase, lead_id: str | None, phone: str | None
) -> tuple[str | None, str, bool]:
    """(valid lead id or None, name to show, whether the lead exists so it can be called again)."""
    valid = lead_id if lead_id and ObjectId.is_valid(lead_id) else None
    if valid:
        lead = await db.leads.find_one({"_id": ObjectId(valid)}, {"name": 1})
        if lead:
            return valid, lead.get("name") or phone or "A caller", True
    return valid, phone or "A caller", False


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
    lead_id, who, can_call = await _caller(db, lead_id, phone)
    said = f' Their last words: "{last_words.strip()}".' if last_words and last_words.strip() else ""
    return await raise_escalation(
        db,
        type=CALL_HUMAN_REQUESTED,
        title=f"{who} asked to speak to a person",
        reason=(
            f"During a live call the caller asked for a human (reason: {reason.replace('_', ' ')}, "
            f"priority: {priority}).{said} Call them back."
        ),
        options=_options(can_call),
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
    what: str = "broke down",
    cause: str | None = None,
) -> tuple[EscalationOut, bool]:
    """`what` completes the title ("The call with X <what>"); `cause` replaces the default
    explanation; `detail` is the raw error shown to the person."""
    lead_id, who, can_call = await _caller(db, lead_id, phone)
    cause = cause or "The voice assistant hit an error mid-call, so the caller did not get a proper conversation"
    return await raise_escalation(
        db,
        type=CALL_FAILED,
        title=f"The call with {who} {what}",
        reason=f"{cause} ({detail or 'unknown error'}). Call them back.",
        options=_options(can_call),
        dedupe_key=f"{CALL_FAILED}:{call_ref}",
        lead_id=lead_id, ref_type="call", ref_id=call_ref,
    )


async def _callback_resolver(db, esc: dict, decision: str, actor: str) -> str:
    if decision == "call_again":
        if not esc.get("lead_id"):
            raise CallLeadError("This item has no lead to call.")
        placed = await place_ai_call(db, str(esc["lead_id"]), actor=actor)
        return f"Calling the lead again (call {placed['call_sid']})."
    return f"Marked as called back by {actor}." if decision == "called_back" else "Closed; no call needed."


register_resolver(CALL_HUMAN_REQUESTED, _callback_resolver)
register_resolver(CALL_FAILED, _callback_resolver)
