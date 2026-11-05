"""The email a lead gets once they are Qualified.

Every way a lead becomes Qualified (AI chat, phone call, simulated agent, a person confirming it by
hand) calls `send_qualified_email`, so the lead always hears back:
  * inventory fits   -> "Your Matched Properties" with the list
  * nothing fits yet -> a short thank-you; the properties email follows when inventory is attached

The thank-you is sent once per deal; matching emails once per distinct shortlist. A mail problem is
recorded in the outbox by the channel layer and never fails the qualification itself.
"""
import logging
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.property_email import build_matches_email, create_selection_links, resolve_brochures
from app.services.channels.schemas import MessageChannel, OutboxStatus
from app.services.channels.service import ChannelBlockedError, ChannelSendError, send_message
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.lead.service import get_lead

log = logging.getLogger(__name__)

MATCHES_SUBJECT = "Your Matched Properties - Vastu Realty"
THANKS_SUBJECT = "Thank you for speaking with us - Vastu Realty"
_DELIVERED = [OutboxStatus.SENT.value, OutboxStatus.SIMULATED.value]
SELECTION_WAIT_DAYS = 3  # how long the shortlist email (and the call) gets to be answered before the visit link goes out anyway


async def shortlist_emailed_at(db: AsyncIOMotorDatabase, lead_oid) -> datetime | None:
    """When the lead was last emailed their shortlist (a delivered or simulated send), or None."""
    sent = await db.outbox.find_one(
        {"lead_id": lead_oid, "channel": "email", "status": {"$in": _DELIVERED}, "related.purpose": "qualified_matches"},
        sort=[("created_at", -1)],
    )
    when = (sent or {}).get("created_at")
    if when is not None and when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _thanks_body(name: str) -> str:
    return (
        f"Hello {name},\n\nThank you for speaking with us. We have noted your requirements and our team is "
        "shortlisting properties that fit them. We will share the options and arrange a site visit soon.\n\n"
        "Best Regards,\nVastu Realty"
    )


async def send_qualified_email(db: AsyncIOMotorDatabase, lead_id: str, *, matches: list | None = None, force: bool = False) -> str:
    """Returns what happened: sent_matches | sent_thanks | skipped:<why> | blocked | failed. `force` is a person pressing Send/Resend."""
    lead = await get_lead(db, lead_id)
    if not lead:
        return "skipped:no_lead"
    if not lead.get("email"):
        return "skipped:no_email"
    deal = await db.deals.find_one({"lead_id": lead["_id"], "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})
    if not deal:
        return "skipped:no_deal"

    if matches is None:
        matches = await find_matching_units(db, lead)
    purpose = "qualified_matches" if matches else "qualified_thanks"
    deal_id = str(deal["_id"])
    related = {"purpose": purpose, "deal_id": deal_id}
    if matches:
        # An earlier plain-text email must not suppress the new brochure delivery.
        related.update(email_version=2, match_units=sorted({m.unit_id for m in matches}))
    already = await db.outbox.find_one({
        "lead_id": lead["_id"], "status": {"$in": _DELIVERED},
        **{f"related.{key}": value for key, value in related.items()},
    })
    if already and not force:
        return "skipped:already_sent"

    name = lead.get("name", "")
    attachments, project_ids, missing = await resolve_brochures(db, matches) if matches else ([], [], [])
    selection_links = await create_selection_links(db, lead_id, deal_id, matches) if matches else {}
    body, html = build_matches_email(name, matches, attachments, missing, selection_links) if matches else (_thanks_body(name), None)
    try:
        await send_message(
            db, lead_id, MessageChannel.EMAIL,
            subject=MATCHES_SUBJECT if matches else THANKS_SUBJECT,
            body=body, html=html, attachments=attachments, project_ids=project_ids,
            related=related,
        )
    except ChannelBlockedError as e:
        log.warning("Qualified email for lead %s was blocked: %s", lead_id, e)
        return "blocked"
    except ChannelSendError as e:
        log.error("Qualified email for lead %s failed: %s", lead_id, e)
        return "failed"
    return "sent_matches" if matches else "sent_thanks"
