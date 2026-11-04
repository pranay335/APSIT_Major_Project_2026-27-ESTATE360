"""Project-specific brochure selection and the matched-properties email."""
import logging
from html import escape
from pathlib import Path

from bson import ObjectId

from app.core.config import settings
from app.services.channels.email_theme import render_email
from app.services.channels.schemas import Attachment
from app.services.quotation.pdf import rs

log = logging.getLogger(__name__)
BROCHURE_DIR = Path(__file__).resolve().parents[2] / "assets" / "brochures"
# Registration numbers bind the packaged PDFs to their source projects, not fuzzy names.
BROCHURES = {
    "DEMO-RERA-001": "Grandeur_Thane_Redesigned_Brochure.pdf",
    "DEMO-RERA-002": "Park_Residences_Redesigned_Brochure.pdf",
    "DEMO-RERA-003": "Palm_Meadows_Redesigned_Brochure.pdf",
    "DEMO-RERA-004": "Sea_Breeze_Redesigned_Brochure.pdf",
    "DEMO-RERA-005": "Skyline_Towers_Redesigned_Brochure.pdf",
    "DEMO-RERA-006": "Prime_Vista_Redesigned_Brochure.pdf",
    "P51700012345": "Skyline_Residency_Redesigned_Brochure.pdf",
}


async def resolve_brochures(db, matches):
    """Resolve via actual unit/project records; never substitute an unrelated PDF."""
    attachments, project_ids, missing = [], [], []
    seen_files = set()
    for match in matches:
        unit = await db.property_units.find_one({"_id": ObjectId(match.unit_id)}) if ObjectId.is_valid(match.unit_id) else None
        project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
        if not project:
            missing.append(match.project_name)
            continue
        pid = str(project["_id"])
        if pid in project_ids:
            continue
        project_ids.append(pid)
        registration = (project.get("rera_registration_number") or "").strip().upper()
        filename = BROCHURES.get(registration)
        if filename in seen_files:
            continue
        try:
            data = (BROCHURE_DIR / filename).read_bytes() if filename else None
            if not data or not data.startswith(b"%PDF"):
                raise ValueError("No valid project brochure")
        except (OSError, ValueError):
            log.warning("Brochure unavailable for project %s", pid)
            missing.append(project["name"])
            continue
        attachments.append(Attachment(filename=filename, content_type="application/pdf", data=data))
        seen_files.add(filename)
    return attachments, project_ids, list(dict.fromkeys(missing))


async def create_selection_links(db, lead_id, deal_id, matches):
    """Create one expiring, single-use link per shortlisted unit."""
    from app.services.portal.service import create_link

    links = {}
    for match in matches:
        link = await create_link(
            db, lead_id, "property_select", ref_id=match.unit_id,
            payload={"deal_id": deal_id}, ttl_days=14,
        )
        links[match.unit_id] = link.url
    return links


def build_matches_email(name, matches, attachments, missing, selection_links=None):
    """Plain-text and email-client-friendly HTML twins; prices come from inventory."""
    company = settings.estate360_company_name
    agent = settings.estate360_agent_name
    text = [f"Hello {name},", "", "Here are the homes shortlisted from your preferences:", ""]
    rows = []
    selection_links = selection_links or {}
    for index, match in enumerate(matches, 1):
        reasons = ", ".join(match.match_reasons)
        text.extend([f"{index}. {match.project_name} ({match.project_location})",
                     f"{match.configuration} | Base price: {rs(match.base_price)}", f"Why it fits: {reasons}"])
        if selection_links.get(match.unit_id):
            text.append(f"Select this property: {selection_links[match.unit_id]}")
        text.append("")
        choose = ""
        if selection_links.get(match.unit_id):
            choose = f'<p style="margin:18px 0 0;"><a href="{escape(selection_links[match.unit_id], quote=True)}" style="display:inline-block;background:#4f46e5;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;padding:11px 18px;border-radius:8px;">Select this property</a></p>'
        rows.append(f'''<tr><td style="padding:22px 0;border-bottom:1px solid #e5e7eb;">
<p style="margin:0 0 6px;color:#4f46e5;font-size:12px;font-weight:700;">HOME {index:02d} &nbsp; / &nbsp; {escape(match.configuration)}</p>
<h2 style="margin:0 0 5px;font-size:19px;color:#111827;overflow-wrap:anywhere;">{escape(match.project_name)}</h2>
<p style="margin:0 0 14px;font-size:14px;color:#6b7280;">{escape(match.project_location)}</p>
<p style="margin:0 0 12px;font-size:20px;font-weight:700;color:#111827;">{escape(rs(match.base_price))} <span style="font-size:12px;font-weight:400;color:#6b7280;">base price</span></p>
<p style="margin:0;font-size:14px;line-height:1.6;color:#374151;"><strong>Why it fits</strong><br>{escape(reasons)}</p>
{choose}
</td></tr>''')
    note = f"Attached: {len(attachments)} project brochure{'s' if len(attachments) != 1 else ''}." if attachments else "Project brochures are not available for this shortlist yet."
    if missing and attachments:
        note += " Brochure unavailable for: " + ", ".join(missing) + "."
    text.extend([note, "", "Use the Select this property button for your preferred home. You can select another home later if your choice changes.",
                 "Brochures are project snapshots; current prices and availability will be confirmed before booking.", "", f"Warm regards,\n{agent}\n{company}"])
    body_html = f'''<p style="font-size:15px;line-height:1.6;color:#374151;">Hello {escape(name)}, explore the homes matched to your preferences below. Pick the one you like and we will prepare your quotation.</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{''.join(rows)}</table>
<p style="padding:16px;background:#eef2ff;font-size:14px;line-height:1.6;color:#3730a3;"><strong>Your project brochures</strong><br>{escape(note)}</p>
<p style="font-size:12px;line-height:1.6;color:#6b7280;">Brochures are project snapshots. Current prices and availability will be confirmed before booking.</p>'''
    html = render_email(
        step=1, subject="Your matched properties", kicker="Step 1 of 4 - Your property shortlist",
        heading="A closer look at your next home", body_html=body_html,
        preheader="Your property shortlist, prices and project brochures.",
    )
    return "\n".join(text), html
