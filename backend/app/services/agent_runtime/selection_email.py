"""The email a lead gets the moment they choose a home (step 2 of the buying journey).

Clicking "Select this property" used to end on a web page. This sends the lead a written record of
their choice and tells them what happens next, so the thread from the shortlist email carries on.
A mail problem is recorded by the channel layer and never undoes the selection.
"""
import logging
from html import escape

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.channels.email_theme import detail_rows, render_email, tracker_text
from app.services.channels.schemas import MessageChannel, OutboxStatus
from app.services.channels.service import ChannelBlockedError, ChannelSendError, send_message
from app.services.lead.service import get_lead
from app.services.quotation.pdf import rs

log = logging.getLogger(__name__)

SELECTED_SUBJECT = "You chose your home - next, your quotation"
_DELIVERED = [OutboxStatus.SENT.value, OutboxStatus.SIMULATED.value]


def build_selection_email(name: str, project: dict, unit: dict, preferred_visit: str | None = None) -> tuple[str, str]:
    """(plain text, html). Pure: prices and names come from the inventory records passed in."""
    first = (name or "there").split()[0]
    home = f"{unit.get('unit_number', 'Unit')} - {unit.get('configuration', 'Home')}"
    rows = [("Project", project.get("name", "")), ("Location", project.get("location", "")), ("Home", home)]
    if unit.get("carpet_area"):
        rows.append(("Carpet area", f"{unit['carpet_area']:g} sq ft"))
    rows.append(("Base price", rs(unit.get("base_price", 0))))
    if preferred_visit:
        rows.append(("Visit you asked for", preferred_visit))
    visit_next = (
        f"We have noted that you would like to visit on {preferred_visit}; once your quotation is out we will confirm that visit."
        if preferred_visit else "After that we will help you pick a time for a site visit."
    )
    text = "\n".join([
        f"Hi {first},", "", "Thank you for choosing your home. Here is what we have noted:", "",
        *[f"{label}: {value}" for label, value in rows], "",
        "What happens next: we prepare a quotation for this home and send it to you. A person on our team "
        f"checks it first, so you may need to wait a short while. {visit_next}",
        "You can choose a different home from your shortlist email at any time.", "", tracker_text(2),
    ])
    body_html = (
        f'<p style="font-size:15px;line-height:1.6;color:#374151;">Hi {escape(first)}, thank you for choosing your home. Here is what we have noted.</p>'
        + detail_rows(rows)
        + '<p style="margin:18px 0 0;padding:16px;background:#eef2ff;font-size:14px;line-height:1.6;color:#3730a3;">'
          '<strong>What happens next</strong><br>We prepare a quotation for this home and email it to you. '
          f'A person on our team checks it first. {escape(visit_next)}</p>'
        + '<p style="font-size:13px;line-height:1.6;color:#6b7280;">Changed your mind? Use any "Select this property" button in your shortlist email to choose a different home.</p>'
    )
    html = render_email(
        step=2, subject=SELECTED_SUBJECT, kicker="Step 2 of 5 - Your choice", heading="Your home is saved",
        body_html=body_html, preheader=f"We saved {project.get('name', 'your home')} and are preparing your quotation.",
    )
    return text, html


async def send_selection_email(db: AsyncIOMotorDatabase, lead_id: str, deal_id: str, unit_id: str, *, force: bool = False) -> str:
    """Returns sent | skipped:<why> | blocked | failed. Sent once per (deal, unit) choice."""
    lead = await get_lead(db, lead_id)
    if not lead:
        return "skipped:no_lead"
    if not lead.get("email"):
        return "skipped:no_email"
    unit = await db.property_units.find_one({"_id": ObjectId(unit_id)}) if ObjectId.is_valid(unit_id) else None
    project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
    if not unit or not project:
        return "skipped:no_unit"
    related = {"purpose": "property_selected", "deal_id": deal_id, "unit_id": unit_id}
    if not force and await db.outbox.find_one({
        "lead_id": lead["_id"], "status": {"$in": _DELIVERED}, **{f"related.{k}": v for k, v in related.items()},
    }):
        return "skipped:already_sent"
    deal = await db.deals.find_one({"_id": ObjectId(deal_id)}) if ObjectId.is_valid(deal_id or "") else None
    text, html = build_selection_email(lead.get("name", ""), project, unit, (deal or {}).get("preferred_visit_text"))
    try:
        await send_message(
            db, lead_id, MessageChannel.EMAIL, subject=SELECTED_SUBJECT, body=text, html=html,
            project_ids=[str(project["_id"])], related=related,
        )
    except ChannelBlockedError as e:
        log.warning("Selection email for lead %s was blocked: %s", lead_id, e)
        return "blocked"
    except ChannelSendError as e:
        log.error("Selection email for lead %s failed: %s", lead_id, e)
        return "failed"
    return "sent"
