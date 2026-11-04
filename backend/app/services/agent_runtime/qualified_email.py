"""The email a lead gets once they are Qualified.

Every way a lead becomes Qualified (AI chat, phone call, simulated agent, a person confirming it by
hand) calls `send_qualified_email`, so the lead always hears back:
  * inventory fits   -> "Your Matched Properties" with the list
  * nothing fits yet -> a short thank-you; the properties email follows when inventory is attached

Each of the two is sent once per deal. A mail problem (no address, no consent, provider down) is
recorded in the outbox by the channel layer and never fails the qualification itself.
"""
import logging

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.matching import find_matching_units
from app.services.channels.collateral import get_brochure_bytes
from app.services.channels.schemas import Attachment, MessageChannel, OutboxStatus
from app.services.channels.service import ChannelBlockedError, ChannelSendError, send_message
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.lead.service import get_lead

log = logging.getLogger(__name__)

MATCHES_SUBJECT = "Your Matched Properties & Brochure - Estate360"
THANKS_SUBJECT = "Thank you for speaking with Estate360"
_DELIVERED = [OutboxStatus.SENT.value, OutboxStatus.SIMULATED.value]


def _matches_body(name: str, matches: list) -> str:
    body = f"Hello {name},\n\nBased on your preferences, we found some excellent properties for you:\n\n"
    for m in matches:
        body += f"• {m.project_name} ({m.project_location})\n"
        body += f"  Configuration: {m.configuration}\n"
        body += f"  Base Price: ₹{m.base_price:,.0f}\n"
        body += f"  Why it fits: {', '.join(m.match_reasons)}\n\n"
    return body + "We have attached our official project brochure. Our site visit scheduling agent will call you shortly to help you choose your preferred home and confirm an exclusive tour time!\n\nBest Regards,\nEstate360 Luxury Residences"


def _thanks_body(name: str) -> str:
    return (
        f"Hello {name},\n\nThank you for speaking with us. We have noted your requirements and our team is "
        "shortlisting properties that fit them. We will share the options and arrange a site visit soon.\n\n"
        "Best Regards,\nEstate360 Luxury Residences"
    )


async def send_qualified_email(db: AsyncIOMotorDatabase, lead_id: str, *, matches: list | None = None) -> str:
    """Returns what happened: sent_matches | sent_thanks | skipped:<why> | blocked | failed."""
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
    already = await db.outbox.find_one(
        {"lead_id": lead["_id"], "related.purpose": purpose, "related.deal_id": deal_id, "status": {"$in": _DELIVERED}}
    )
    if already:
        return "skipped:already_sent"

    name = lead.get("name", "")
    try:
        attachments = []
        brochure_bytes = get_brochure_bytes()
        if brochure_bytes:
            attachments.append(
                Attachment(
                    filename="Estate360_Grandeur_Thane_Brochure.pdf",
                    content_type="application/pdf",
                    data=brochure_bytes,
                )
            )

        await send_message(
            db, lead_id, MessageChannel.EMAIL,
            subject=MATCHES_SUBJECT if matches else THANKS_SUBJECT,
            body=_matches_body(name, matches) if matches else _thanks_body(name),
            attachments=attachments,
            related={"purpose": purpose, "deal_id": deal_id},
        )
    except ChannelBlockedError as e:
        log.warning("Qualified email for lead %s was blocked: %s", lead_id, e)
        return "blocked"
    except ChannelSendError as e:
        log.error("Qualified email for lead %s failed: %s", lead_id, e)
        return "failed"
    return "sent_matches" if matches else "sent_thanks"
