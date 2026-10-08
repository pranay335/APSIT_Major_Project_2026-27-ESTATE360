"""The email a lead gets the moment their site visit is fixed (or moved): when, where (with a map link),
who to ask for and how to reach them — as a proper HTML email with a plain-text twin and a calendar invite.

Sent for every booking, whoever made it: the lead picking a time, or a person fixing one. The agent
named in it comes from settings (ESTATE360_AGENT_NAME / _PHONE / _EMAIL)."""
import logging
from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import quote_plus

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.channels.schemas import Attachment, MessageChannel
from app.services.channels.service import ChannelBlockedError, ChannelSendError, send_message
from app.services.lead.service import get_lead
from app.services.visit_agent.slots import IST

log = logging.getLogger(__name__)

T_CONFIRM = "site_visit_confirmation_v1"
VISIT_MINUTES = 60


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def map_link(project: dict | None) -> str | None:
    """The project's own map link when it has a web one; otherwise a map search for its name and location."""
    if not project:
        return None
    own = (project.get("map_url") or "").strip()
    if own.lower().startswith(("http://", "https://")):
        return own
    place = ", ".join(x for x in (project.get("name"), project.get("location")) if x)
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(place)}" if place else None


async def project_for_visit(db: AsyncIOMotorDatabase, visit: dict) -> dict | None:
    """The project the visit is to: its unit's, else the first unit the deal is interested in."""
    unit_id = visit.get("unit_id")
    if not unit_id:
        deal = await db.deals.find_one({"_id": visit["deal_id"]}) if visit.get("deal_id") else None
        units = (deal or {}).get("units_of_interest") or []
        unit_id = units[0] if units else None
    if not unit_id or not ObjectId.is_valid(str(unit_id)):
        return None
    unit = await db.property_units.find_one({"_id": ObjectId(str(unit_id))})
    if not unit:
        return None
    return await db.property_projects.find_one({"_id": unit["project_id"]})


def _contact_rows() -> list[tuple[str, str, str | None]]:
    """(label, text, href) for each way to reach the agent that is configured."""
    rows = [("Your contact", settings.estate360_agent_name, None)]
    phone = settings.estate360_agent_phone.strip()
    if phone:
        rows.append(("Phone", phone, "tel:" + "".join(c for c in phone if c.isdigit() or c == "+")))
    mail = settings.estate360_agent_email.strip()
    if mail:
        rows.append(("Email", mail, f"mailto:{mail}"))
    return rows


def build_email(*, lead_name: str, when: datetime, project: dict | None, rescheduled: bool) -> tuple[str, str, str]:
    """(subject, plain text, html). Pure — no database."""
    local = _aware(when).astimezone(IST)
    date_s = f"{local:%A}, {local.day} {local:%B %Y}"
    time_s = f"{local:%I:%M %p}".lstrip("0") + " IST"
    first = (lead_name or "there").split()[0]
    company = settings.estate360_company_name
    place = project["name"] if project else None
    where = ", ".join(x for x in (project.get("name"), project.get("location")) if x) if project else None
    link = map_link(project)
    verb = "has been rescheduled" if rescheduled else "is confirmed"
    subject = f"Your site visit {verb} — {date_s}, {time_s}"
    contacts = _contact_rows()

    text_lines = [f"Hi {first},", "", f"Your site visit{' to ' + place if place else ''} {verb}.", "",
                  f"Date:     {date_s}", f"Time:     {time_s}"]
    if where:
        text_lines.append(f"Venue:    {where}")
    if link:
        text_lines.append(f"Map:      {link}")
    text_lines.append("")
    text_lines += [f"{label}: {text}" for label, text, _ in contacts]
    text_lines += ["", "Please arrive 10 minutes early and carry a photo ID. If you need to change the time, just reply to this email or call us.",
                   "", f"Warm regards,\n{settings.estate360_agent_name}\n{company}"]
    text = "\n".join(text_lines)

    def row(label: str, value_html: str) -> str:
        return (f'<tr><td style="padding:10px 0;width:96px;font-size:13px;color:#6b7280;vertical-align:top;">{label}</td>'
                f'<td style="padding:10px 0;font-size:15px;color:#111827;font-weight:600;">{value_html}</td></tr>')

    rows = [row("Date", escape(date_s)), row("Time", escape(time_s))]
    if where:
        rows.append(row("Venue", escape(where)))
    contact_html = "".join(
        row(escape(label), f'<a href="{escape(href)}" style="color:#4f46e5;text-decoration:none;">{escape(txt)}</a>' if href else escape(txt))
        for label, txt, href in contacts
    )
    button = (f'<p style="margin:24px 0 8px;"><a href="{escape(link)}" style="display:inline-block;background:#4f46e5;color:#ffffff;'
              'text-decoration:none;font-weight:600;font-size:15px;padding:12px 22px;border-radius:8px;">View on map</a></p>') if link else ""
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#f3f4f6;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<div style="display:none;max-height:0;overflow:hidden;">{escape(date_s)} at {escape(time_s)}{(' · ' + escape(place)) if place else ''}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f6;padding:24px 12px;"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;overflow:hidden;">
<tr><td style="background:#4f46e5;padding:22px 28px;color:#ffffff;font-size:18px;font-weight:700;">{escape(company)}</td></tr>
<tr><td style="padding:28px;">
<h1 style="margin:0 0 6px;font-size:22px;color:#111827;">Your site visit {verb}</h1>
<p style="margin:0 0 20px;font-size:15px;line-height:1.55;color:#374151;">Hi {escape(first)}, we're looking forward to showing you{(' ' + escape(place)) if place else ' the property'}. Here are the details.</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb;">{''.join(rows)}</table>
{button}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:20px;border-top:1px solid #e5e7eb;">{contact_html}</table>
<p style="margin:22px 0 0;font-size:14px;line-height:1.55;color:#374151;">Please arrive 10 minutes early and carry a photo ID. If you need to change the time, just reply to this email or call us.</p>
<p style="margin:22px 0 0;font-size:14px;color:#374151;">Warm regards,<br><strong>{escape(settings.estate360_agent_name)}</strong><br>{escape(company)}</p>
<!--rera-->
</td></tr></table></td></tr></table></body></html>"""
    return subject, text, html


def build_ics(*, visit_id: str, when: datetime, project: dict | None, summary_company: str) -> Attachment:
    start = _aware(when).astimezone(timezone.utc)
    end = start + timedelta(minutes=VISIT_MINUTES)
    fmt = "%Y%m%dT%H%M%SZ"
    where = ", ".join(x for x in (project.get("name"), project.get("location")) if x) if project else ""
    link = map_link(project)
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Estate360//Site visit//EN", "METHOD:PUBLISH", "BEGIN:VEVENT",
        f"UID:{visit_id}@estate360", f"DTSTAMP:{datetime.now(timezone.utc).strftime(fmt)}",
        f"DTSTART:{start.strftime(fmt)}", f"DTEND:{end.strftime(fmt)}",
        f"SUMMARY:Site visit — {project['name'] if project else summary_company}",
    ]
    if where:
        lines.append("LOCATION:" + where.replace(",", "\\,"))
    if link:
        lines.append(f"DESCRIPTION:Map: {link}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return Attachment(filename="site-visit.ics", content_type="text/calendar", data=("\r\n".join(lines) + "\r\n").encode("utf-8"))


async def send_visit_confirmation(db: AsyncIOMotorDatabase, visit_id: str, *, rescheduled: bool = False, now: datetime | None = None) -> str:
    """Email the lead the visit details. Falls back to a short WhatsApp message when there is no
    deliverable email. Never raises: returns "email", "whatsapp" or "not_sent"."""
    now = now or datetime.now(timezone.utc)
    try:
        visit = await db.site_visits.find_one({"_id": ObjectId(visit_id)})
        lead = await get_lead(db, str(visit["lead_id"])) if visit else None
        if not visit or not lead:
            return "not_sent"
        project = await project_for_visit(db, visit)
        when = _aware(visit["scheduled_at"])
        subject, text, html = build_email(lead_name=lead["name"], when=when, project=project, rescheduled=rescheduled)
        related = {"type": "site_visit", "id": visit_id}
        project_ids = [str(project["_id"])] if project else None
        try:
            await send_message(
                db, str(lead["_id"]), MessageChannel.EMAIL, subject=subject, body=text, html=html,
                attachments=[build_ics(visit_id=visit_id, when=when, project=project, summary_company=settings.estate360_company_name)],
                related=related, project_ids=project_ids, now=now,
            )
            return "email"
        except (ChannelBlockedError, ChannelSendError):
            pass  # no email address, or no email consent — try WhatsApp
        short = text.split("\n\nPlease arrive")[0]
        await send_message(
            db, str(lead["_id"]), MessageChannel.WHATSAPP, body=short, template_id=T_CONFIRM,
            related=related, project_ids=project_ids, now=now,
        )
        return "whatsapp"
    except Exception:  # a confirmation must never undo or break the booking it follows
        log.exception("site visit confirmation for %s failed", visit_id)
        return "not_sent"
