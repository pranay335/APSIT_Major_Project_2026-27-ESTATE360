"""Portal purpose: the "tell us what you're looking for" form."""
from bson import ObjectId

from app.services.engagement_agent import service as agent
from app.services.knowledge.schemas import Configuration
from app.services.lead.service import get_lead
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import FieldOption, FormField, PortalForm


async def _form(db, link: dict) -> PortalForm:
    req = await db.engagement_requests.find_one({"_id": ObjectId(link["ref_id"])})
    if not req or req["status"] != "pending":
        raise ValueError("Thanks — this has already been answered.")
    lead = await get_lead(db, str(link["lead_id"]))
    return PortalForm(
        purpose="qualification_form", title="What are you looking for?",
        description="Share as much or as little as you like — we'll use it to find homes that fit.",
        lead_first_name=((lead or {}).get("name") or "there").split()[0],
        fields=[
            FormField(name="interest", label="Where are you in your search?", type="radio", options=[
                FieldOption(value="looking", label="I'm looking to buy now"),
                FieldOption(value="exploring", label="Just exploring"),
                FieldOption(value="not_interested", label="Not interested"),
            ]),
            FormField(name="configuration", label="Type of home", type="select", required=False,
                      options=[FieldOption(value=c.value, label=c.value) for c in Configuration]),
            FormField(name="budget_min", label="Budget — from (Rs.)", type="number", required=False, min=0),
            FormField(name="budget_max", label="Budget — up to (Rs.)", type="number", required=False, min=0),
            FormField(name="location", label="Preferred location", type="text", required=False),
        ],
        submit_label="Send",
    )


async def _submit(db, link: dict, answers: dict) -> str:
    try:
        return await agent.submit_details(db, link["ref_id"], answers)
    except agent.EngagementError as e:
        raise ValueError(str(e)) from e


register_purpose(Purpose(key="qualification_form", build_form=_form, handle_submit=_submit, single_use=True, ttl_days=14))
