"""Secure portal action for choosing one of the matched homes."""
from bson import ObjectId

from app.services.deal.service import UnitSelectionError, select_unit
from app.services.lead.service import get_lead
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import Detail, PortalForm
from app.services.quotation.pdf import rs


async def _property_form(db, link: dict) -> PortalForm:
    unit = await db.property_units.find_one({"_id": ObjectId(link["ref_id"])})
    project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
    if not unit or not project:
        raise ValueError("This property is no longer available.")
    lead = await get_lead(db, str(link["lead_id"]))
    return PortalForm(
        purpose="property_select",
        title="Select this property",
        description="Confirm that this is the home you would like us to use for the next step.",
        lead_first_name=((lead or {}).get("name") or "there").split()[0],
        details=[
            Detail(label="Project", value=project["name"]),
            Detail(label="Location", value=project["location"]),
            Detail(label="Home", value=f"{unit.get('unit_number', 'Unit')} · {unit.get('configuration', 'Home')}"),
            Detail(label="Base price", value=rs(unit.get("base_price", 0)), emphasis=True),
        ],
        fields=[],
        submit_label="Confirm this property",
    )


async def _property_submit(db, link: dict, answers: dict) -> str:
    deal_id = (link.get("payload") or {}).get("deal_id")
    if not deal_id:
        raise ValueError("This property link is incomplete. Please ask us to send a new one.")
    try:
        deal = await db.deals.find_one({"_id": ObjectId(deal_id), "lead_id": link["lead_id"]})
        if not deal:
            raise ValueError("This property is no longer linked to your enquiry.")
        await select_unit(db, deal_id, link["ref_id"], actor="Buyer via property email")
    except UnitSelectionError as exc:
        raise ValueError(str(exc)) from exc
    return "Thank you! We have saved this property as your preferred home and will arrange the next step with you."


register_purpose(Purpose(
    key="property_select", build_form=_property_form, handle_submit=_property_submit,
    single_use=True, ttl_days=14,
))
