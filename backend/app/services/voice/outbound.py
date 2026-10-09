"""Placing an AI phone call to a lead (what the inbox "Call again" button does).

Every call goes through the same governance checkpoint as any other outbound call
(DNC, calling hours, consent), is rate-limited per lead so a double click cannot dial
twice, and tells Twilio where to send both the call instructions and its final status.
"""
import logging
from datetime import datetime, timedelta, timezone

import httpx
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.lifecycle import set_lead_stage
from app.services.lead.schemas import LeadStage

log = logging.getLogger(__name__)


class CallPlacementError(Exception):
    """A call could not be placed. `status`/`code` are what the API reports."""

    status = 400
    code = "call_not_placed"


class CallNotConfiguredError(CallPlacementError):
    status, code = 503, "voice_not_configured"


class CallLeadError(CallPlacementError):
    status, code = 400, "lead_not_callable"


class CallBlockedError(CallPlacementError):
    status, code = 423, "governance_blocked"


class CallTooSoonError(CallPlacementError):
    status, code = 429, "call_too_soon"


class TwilioRejectedError(CallPlacementError):
    status, code = 502, "twilio_rejected"


def _public_url() -> str:
    # The public https address of this backend (the ngrok URL); Twilio calls it back for the call
    # instructions and the final call status.
    return settings.estate360_public_url.strip().rstrip("/")


def _require_configured() -> None:
    missing = [
        name for name, value in (
            ("ESTATE360_TELEPHONY_ACCOUNT_SID", settings.estate360_telephony_account_sid),
            ("ESTATE360_TELEPHONY_AUTH_TOKEN", settings.estate360_telephony_auth_token),
            ("ESTATE360_TWILIO_FROM_NUMBER", settings.estate360_twilio_from_number),
            ("ESTATE360_PUBLIC_URL", _public_url()),
        ) if not value
    ]
    if missing:
        raise CallNotConfiguredError("Calling is not set up: " + ", ".join(missing) + " missing.")


async def _twilio_create_call(data: dict) -> dict:
    sid = settings.estate360_telephony_account_sid
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            resp = await http.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
                auth=(sid, settings.estate360_telephony_auth_token), data=data,
            )
    except httpx.HTTPError as e:
        raise TwilioRejectedError(f"Could not reach Twilio ({type(e).__name__}).") from e
    try:
        body = resp.json()
    except ValueError:
        body = {}
    if resp.status_code >= 400:
        raise TwilioRejectedError(f"Twilio refused the call: {body.get('message') or resp.status_code}")
    return body


async def place_ai_call(
    db: AsyncIOMotorDatabase, lead_id: str, *, actor: str = "Manual", now: datetime | None = None, purpose: str | None = None
) -> dict:
    """Dials the lead and connects them to the voice agent. Returns {call_sid, to}.

    `purpose` tells the voice agent what the call is for ("property_call": present the matched properties and
    book a visit). Without one it is the general qualification call."""
    _require_configured()
    now = now or datetime.now(timezone.utc)

    lead = await db.leads.find_one({"_id": ObjectId(lead_id)}) if ObjectId.is_valid(lead_id or "") else None
    if not lead:
        raise CallLeadError("That lead no longer exists.")
    phone = lead.get("phone")
    if not phone:
        raise CallLeadError(f"{lead.get('name', 'This lead')} has no phone number.")

    last = await db.call_attempts.find_one({"lead_id": lead["_id"]}, sort=[("placed_at", -1)])
    if last:
        placed = last["placed_at"] if last["placed_at"].tzinfo else last["placed_at"].replace(tzinfo=timezone.utc)
        wait = timedelta(seconds=settings.estate360_call_again_cooldown_seconds) - (now - placed)
        if wait > timedelta(0):
            raise CallTooSoonError(f"A call to this lead was just placed. Try again in {int(wait.total_seconds()) + 1}s.")

    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.OUTBOUND_CALL, proposed_by=actor, lead_id=lead_id,
            phone=phone, channel="call", scheduled_at=now,
        ),
        consent=lead.get("consent", {}),
    )
    if decision.decision != Decision.ALLOWED:
        why = "; ".join(r.reason for r in decision.rules_checked if not r.result) or decision.decision.value
        raise CallBlockedError(f"Governance did not allow this call: {why}.")

    base = _public_url()
    extra = f"&purpose={purpose}" if purpose else ""
    created = await _twilio_create_call({
        "To": phone,
        "From": settings.estate360_twilio_from_number,
        "Url": f"{base}/api/v1/voice/twiml?lead_id={lead_id}{extra}",
        "StatusCallback": f"{base}/api/v1/voice/status?lead_id={lead_id}{extra}",
        "StatusCallbackEvent": "completed",
        "Timeout": "30",
    })
    call_sid = created.get("sid", "")
    await db.call_attempts.insert_one(
        {"lead_id": lead["_id"], "call_sid": call_sid, "to": phone, "placed_by": actor, "placed_at": now}
    )
    await mark_contact_attempted(db, lead, actor=actor, now=now)
    return {"call_sid": call_sid, "to": phone}


async def mark_contact_attempted(db: AsyncIOMotorDatabase, lead: dict, *, actor: str, now: datetime) -> bool:
    """A call has been placed, so a brand-new lead is now "Contact Attempted". Leads further along keep
    their stage. The call is already out, so a failure here must not be reported as a failed call."""
    if lead.get("customer_state", {}).get("stage") != LeadStage.NEW.value:
        return False
    try:
        await set_lead_stage(
            db, lead["_id"], LeadStage.CONTACT_ATTEMPTED, reason="AI call placed", actor=actor, now=now
        )
    except Exception:
        log.exception("Could not move lead %s to Contact Attempted after placing a call", lead["_id"])
        return False
    return True
