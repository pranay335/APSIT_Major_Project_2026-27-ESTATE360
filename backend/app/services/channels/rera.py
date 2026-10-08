"""RERA disclosure for buyer messages (FR-GOV-004).

A message that is about a project must carry that project's RERA disclosure. Which projects a message
is about: the ones the sender names, otherwise the projects behind the units on the lead's open deal.
A message that refers to no project (e.g. a first "tell us your requirements" note) gets no footer.
"""
from html import escape

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import TERMINAL_DEAL_STAGES

MARKER = "RERA disclosure:"


async def referenced_projects(db: AsyncIOMotorDatabase, lead: dict, project_ids: list[str] | None = None) -> list[dict]:
    ids: list = [ObjectId(i) for i in project_ids or [] if ObjectId.is_valid(i)]
    if not project_ids:
        deal = await db.deals.find_one({"lead_id": lead["_id"], "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})
        unit_ids = [ObjectId(u) for u in (deal or {}).get("units_of_interest") or [] if ObjectId.is_valid(str(u))]
        if unit_ids:
            ids = list({u["project_id"] async for u in db.property_units.find({"_id": {"$in": unit_ids}}, {"project_id": 1})})
    if not ids:
        return []
    return [p async for p in db.property_projects.find({"_id": {"$in": ids}}).sort("name", 1)]


def has_number(project: dict) -> bool:
    return bool((project.get("rera_registration_number") or "").strip())


def disclosure_line(project: dict) -> str:
    number = project["rera_registration_number"].strip()
    custom = (project.get("rera_disclosure") or "").strip()
    if custom:
        return custom if number in custom else f"{custom} (RERA Reg. No. {number})"
    return f"{project['name']} is registered under RERA, Reg. No. {number}."


def with_disclosure(body: str, projects: list[dict]) -> str:
    """The body with every disclosable project's RERA line appended once."""
    lines = [disclosure_line(p) for p in projects if has_number(p)]
    if not lines or MARKER in body:
        return body
    return body.rstrip() + f"\n\n{MARKER}\n" + "\n".join(f"• {line}" for line in lines)


def html_with_disclosure(html: str, projects: list[dict]) -> str:
    """The HTML twin of `with_disclosure`: the same lines in a small footer, once."""
    lines = [disclosure_line(p) for p in projects if has_number(p)]
    if not lines or MARKER in html:
        return html
    footer = (
        '<p style="margin:16px 0 0;font-size:11px;line-height:1.5;color:#6b7280;">'
        f"<strong>{MARKER}</strong><br>" + "<br>".join(f"&bull; {escape(line)}" for line in lines) + "</p>"
    )
    marker = "<!--rera-->"
    return html.replace(marker, footer + marker, 1) if marker in html else html + footer
